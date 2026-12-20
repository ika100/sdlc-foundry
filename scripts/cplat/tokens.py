"""`cplat tokens check`: the repo that holds a platform token checks it daily (spec 235).

One authenticated request per secret against a repo the token must reach; a rejected token or one that expires within
14 days gets one open `platform-token` issue in the holding repo (edited in place, closed when the token is renewed).
Also the read side `doctor` and `cplat next` use: `holder()`, `open_issues()`, `parse_issue()`, `waiting_items()`.

Seams tests replace: `probe()`, `tracker()`, `now()`. The token value never reaches stdout, an issue or a comment.
"""
from __future__ import annotations

import argparse
import datetime
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import autoissue
from autoissue import TrackerError

LABEL = "platform-token"
WARN_DAYS = 14
TIMEOUT_S = 20.0
_TITLE_PREFIX = "[auto] "
_SLUG = re.compile(r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


def now() -> datetime.datetime:
    """UTC; tests replace this."""
    return datetime.datetime.now(datetime.timezone.utc)


def tracker() -> autoissue.GhTracker:
    """The issue writer: the workflow's own token (`GH_TOKEN`); tests replace this."""
    return autoissue.GhTracker()


# ---------------- registry ----------------

def _slug(text: str) -> str | None:
    m = _SLUG.search(text.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def _gitops_app(repo_dir: Path, holder: str) -> tuple[str | None, str]:
    import ship
    apps = ship.deploy_targets(repo_dir)
    slug = _slug(apps[0]) if apps else None
    if not slug and ship.gitops_apps(repo_dir):
        return None, "the repo is a library: nothing to deploy"      # spec 248
    return slug, "" if slug else ".platform-app.yml names no system repo"


def _first_component_repo(repo_dir: Path, holder: str) -> tuple[str | None, str]:
    import model
    root = repo_dir / "applications"
    for d in sorted(p for p in root.glob("*") if p.is_dir()) if root.is_dir() else []:
        try:
            m = model.load_dir(d)
        except Exception:  # noqa: BLE001  (an unreadable app is skipped; the next one may do)
            continue
        for c in m.components:
            slug = _slug(c.repo or "")
            if slug:
                return slug, ""
    return None, "no component of applications/*/system.yaml names a repo"


def _first_system(repo_dir: Path, holder: str) -> tuple[str | None, str]:
    import yaml
    try:
        doc = yaml.safe_load((repo_dir / "cluster.yaml").read_text()) or {}
        systems = doc.get("systems") or {}
        for name in sorted(systems):
            entry = systems[name]
            slug = _slug(str(entry.get("repo") or "")) if isinstance(entry, dict) else None
            if slug:
                return slug, ""
    except (OSError, yaml.YAMLError, AttributeError):
        pass
    return None, "cluster.yaml names no system repo"


def _holder_itself(repo_dir: Path, holder: str) -> tuple[str | None, str]:
    return holder, ""


@dataclass(frozen=True)
class Secret:
    needs: str                                   # `{holder}` and `{platform}` are replaced
    target: Callable[[Path, str], tuple[str | None, str]]
    workflow: str = "tokens.yml"


SECRETS: dict[str, Secret] = {
    "GITOPS_TOKEN": Secret("create a fine-grained token with Contents read and write on the system repo", _gitops_app),
    "SERVICE_REPOS_READ_TOKEN": Secret("create a fine-grained token with Contents: read on every component repo in system.yaml",
                                       _first_component_repo),
    "ALERTS_TOKEN": Secret("create a fine-grained token with Issues: read and write on every component repo in system.yaml",
                           _first_component_repo),
    "SYSTEMS_TOKEN": Secret("create a fine-grained token with Contents: read on every system repo in cluster.yaml", _first_system),
    "RETRO_GH_TOKEN": Secret("create a fine-grained token with Issues: read and write on {platform} and Contents: read and write on {holder}",
                             _holder_itself, "cplat-tokens.yml"),
}


_CANON: dict[str, str] = {k: k for k in SECRETS}


def canon(name: object) -> str:
    """The allowlisted spelling of a secret NAME (never a value); a name outside the list reads as a generic token."""
    return _CANON.get(str(name), "a platform token")


def needs(secret: str, holder: str) -> str:
    return SECRETS[secret].needs.replace("{platform}", autoissue.default_repo()).replace("{holder}", holder)


def fix(secret: str, holder: str) -> str:
    return f"{needs(secret, holder)}, then: gh secret set {secret} -R {holder}"


def rejected_line(secret: str, holder: str) -> str:
    name = canon(secret)
    return f"{name} was rejected by GitHub (expired or invalid): renew it with gh secret set {name} -R {holder}"


def is_rejection(text: str) -> bool:
    return "HTTP 401" in text or "Bad credentials" in text


# ---------------- probe ----------------

@dataclass(frozen=True)
class Probe:
    status: int | None
    expires: datetime.date | None = None
    rate_limited: bool = False
    error: str = ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # noqa: D102  (the token stays on the API host)
        return None


def _expiry(value: str | None) -> datetime.date | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        if text.endswith("UTC"):
            when = datetime.datetime.strptime(text[:-3].strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc)
        else:
            when = datetime.datetime.strptime(text, "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return None
    return when.astimezone(datetime.timezone.utc).date()


def probe(token: str, target: str, timeout: float = 10.0) -> Probe:
    """GET /repos/<target> with the token; never raises. Tests replace this."""
    base = (os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    req = urllib.request.Request(f"{base}/repos/{target}", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    body = ""
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            status, headers = r.status, r.headers
    except urllib.error.HTTPError as e:
        status, headers = e.code, e.headers
        try:
            body = e.read(2048).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            body = ""
    except Exception as e:  # noqa: BLE001  (a network error is an unknown answer, never a crash)
        return Probe(None, None, False, type(e).__name__)
    limited = status in (403, 429) and (headers.get("x-ratelimit-remaining") == "0" or headers.get("retry-after") is not None
                                        or "rate limit" in body.lower())
    return Probe(status, _expiry(headers.get("GitHub-Authentication-Token-Expiration")), limited)


# ---------------- classification ----------------

@dataclass(frozen=True)
class Verdict:
    kind: str                                    # rejected | expiring | accepted | unknown
    key: str = ""                                # rejected:<status> | expiring:<date>
    days_left: int | None = None


def classify(p: Probe, today: datetime.date) -> Verdict:
    days = (p.expires - today).days if p.expires else None
    if p.status == 401 or (p.status == 403 and not p.rate_limited):
        return Verdict("rejected", f"rejected:{p.status}", days)
    if p.expires is not None and days is not None and days <= WARN_DAYS:
        return Verdict("expiring", f"expiring:{p.expires.isoformat()}", days)
    if p.status is not None and 200 <= p.status < 300:
        return Verdict("accepted", "", days)
    return Verdict("unknown", "", days)


# ---------------- the issue ----------------

def _title(secret: str, v: Verdict) -> str:
    if v.kind == "expiring":
        return f"{_TITLE_PREFIX}{secret} expires on {v.key.split(':', 1)[1]}"
    return f"{_TITLE_PREFIX}{secret} was rejected by GitHub (HTTP {v.key.split(':', 1)[1]})"


def render_body(secret: str, holder: str, target: str, v: Verdict, seen: datetime.datetime) -> str:
    sig = autoissue.raw_signature("token", holder, secret)
    wf = SECRETS[secret].workflow
    if v.kind == "expiring":
        head = "GitHub will stop accepting a platform token of this repo soon."
        state = ["- state: expiring", f"- expires: {v.key.split(':', 1)[1]} ({v.days_left} days left)"]
    else:
        head = "GitHub rejected a platform token of this repo."
        state = ["- state: rejected", f"- rejected: HTTP {v.key.split(':', 1)[1]}, seen {seen.astimezone(datetime.timezone.utc):%Y-%m-%dT%H:%M:%SZ}"]
    return "\n".join([
        head, "",
        f"- secret: {secret}", f"- repo: {holder}", *state, f"- checked against: {target}", f"- needs: {needs(secret, holder)}", "",
        "## Renew it", "",
        "1. Create the new token (https://github.com/settings/personal-access-tokens/new) with the permissions above.",
        f"2. Store it: `gh secret set {secret} -R {holder}`",
        f"3. Check it now: `gh workflow run {wf} -R {holder}` (the check closes this issue once the new token is accepted).", "",
        "_Filed by the daily token check (spec 235). It names the secret, never its value._", "",
        f"Signature: {sig}"])


def _with_signature(issues: list[autoissue.Issue], sig: str) -> list[autoissue.Issue]:
    found = [i for i in issues if any(ln.strip() == f"Signature: {sig}" for ln in i.body.splitlines())]
    return sorted(found, key=lambda i: (i.created_at, i.number))


def _key(fields: dict[str, str]) -> str:
    if fields.get("state") == "rejected":
        return f"rejected:{fields.get('status', '')}"
    return f"expiring:{fields.get('expires', '')}"


def _fields(body: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for ln in body.splitlines():
        m = re.match(r"^- (secret|repo|state): (\S.*)$", ln)
        if m:
            out[m.group(1)] = m.group(2).strip()
            continue
        m = re.match(r"^- expires: (\d{4}-\d{2}-\d{2})", ln)
        if m:
            out["expires"] = m.group(1)
        m = re.match(r"^- rejected: HTTP (\d+), seen (\S+)", ln)
        if m:
            out["status"], out["seen"] = m.group(1), m.group(2)
    return out


def reconcile(tr, holder: str, secret: str, target: str, v: Verdict, seen: datetime.datetime) -> list[str]:
    """The issue lines of one secret; raises TrackerError when a write fails. `unknown` touches nothing."""
    if v.kind == "unknown":
        return []
    sig = autoissue.raw_signature("token", holder, secret)
    existing = _with_signature(tr.open_issues(holder, [LABEL], TIMEOUT_S), sig)
    if v.kind == "accepted":
        lines = []
        for issue in existing:
            done = "has no expiry" if v.days_left is None else f"is valid until {(seen.date() + datetime.timedelta(days=v.days_left)).isoformat()}"
            tr.comment(holder, issue.number, f"Renewed: {secret} {done}", TIMEOUT_S)
            tr.close(holder, issue.number, TIMEOUT_S)
            lines.append(f"{secret}: renewed; closed {issue.url}")
        return lines
    title, body = _title(secret, v), render_body(secret, holder, target, v, seen)
    if not existing:
        return [f"issue: {tr.create(holder, title, body, [LABEL], TIMEOUT_S)} new"]
    keep, *dups = existing
    for dup in dups:
        tr.comment(holder, dup.number, f"Duplicate of #{keep.number}.", TIMEOUT_S)
        tr.close(holder, dup.number, TIMEOUT_S)
    if keep.title == title and keep.body == body:
        return [f"issue: {keep.url} unchanged"]
    changed = _key(_fields(keep.body)) != v.key
    tr.edit(holder, keep.number, title, body, TIMEOUT_S)
    if changed:
        tr.comment(holder, keep.number, f"State changed: {title.removeprefix(_TITLE_PREFIX)}", TIMEOUT_S)
    return [f"issue: {keep.url} updated"]


# ---------------- the GitHub App (spec 242) ----------------

_APP_FAILURES = ("repo not selected", "App uninstalled", "key rejected", "permission missing", "key missing")


def _app_title(target: str, reason: str) -> str:
    return f"{_TITLE_PREFIX}GitHub App cannot reach {target} ({reason})"


def _setup_slug(repo_dir: Path, holder: str) -> str:
    import ship
    try:
        apps = ship.gitops_apps(repo_dir)
    except Exception:  # noqa: BLE001  (no readable registry: the holder itself is the setup repo)
        apps = []
    return (_slug(apps[0]) if apps else None) or holder


def render_app_body(holder: str, target: str, purpose: str, reason: str, setup: str) -> str:
    import ghapp
    sig = autoissue.raw_signature("token", holder, "github-app:" + target)
    owner = holder.split("/", 1)[0]
    return "\n".join([
        "The GitHub App of this repo cannot mint a token for a repo it needs.", "",
        f"- app: {ghapp.app_name(owner)}", f"- repo: {holder}", "- state: app", f"- target: {target}",
        f"- purpose: {purpose} (replaces {ghapp.PURPOSES[purpose].replaces})", f"- reason: {reason}", "",
        "## Fix it", "",
        f"1. See the cause: `cplat platform doctor` in {holder}",
        f"2. Fix it: `cplat platform app setup` in {setup}",
        f"3. Check it now: `gh workflow run tokens.yml -R {holder}` (the check closes this issue once the App reaches {target}).", "",
        "_Filed by the daily token check (spec 242). It names no token or key value._", "",
        f"Signature: {sig}"])


def _app_reason(body: str) -> str:
    return next((m.group(1).strip() for ln in body.splitlines() if (m := re.match(r"^- reason: (\S.*)$", ln))), "")


def reconcile_app(tr, holder: str, target: str, purpose: str, reason: str | None, setup: str) -> list[str]:
    """The issue lines of one App target; `reason` None closes the issue. Raises TrackerError when a write fails."""
    sig = autoissue.raw_signature("token", holder, "github-app:" + target)
    existing = _with_signature(tr.open_issues(holder, [LABEL], TIMEOUT_S), sig)
    if reason is None:
        lines = []
        for issue in existing:
            tr.comment(holder, issue.number, f"Reached: the GitHub App mints a token for {target} again.", TIMEOUT_S)
            tr.close(holder, issue.number, TIMEOUT_S)
            lines.append(f"GitHub App {target}: reached again; closed {issue.url}")
        return lines
    title, body = _app_title(target, reason), render_app_body(holder, target, purpose, reason, setup)
    if not existing:
        return [f"issue: {tr.create(holder, title, body, [LABEL], TIMEOUT_S)} new"]
    keep, *dups = existing
    for dup in dups:
        tr.comment(holder, dup.number, f"Duplicate of #{keep.number}.", TIMEOUT_S)
        tr.close(holder, dup.number, TIMEOUT_S)
    if keep.title == title and keep.body == body:
        return [f"issue: {keep.url} unchanged"]
    changed = _app_reason(keep.body) != reason
    tr.edit(holder, keep.number, title, body, TIMEOUT_S)
    if changed:
        tr.comment(holder, keep.number, f"State changed: {title.removeprefix(_TITLE_PREFIX)}", TIMEOUT_S)
    return [f"issue: {keep.url} updated"]


def check_app(repo_dir: Path, holder: str, tr=None) -> tuple[int, list[str]]:
    """One mint and one probe per purpose of the repo; the App's issue per target follows the answer."""
    import ghapp
    lines: list[str] = []
    failed = False
    app_id, pem = os.environ.get("PLATFORM_APP_ID", "").strip(), os.environ.get("PLATFORM_APP_PRIVATE_KEY", "")
    setup = _setup_slug(repo_dir, holder)
    for purpose in ghapp.purposes_for(repo_dir):
        repos = ghapp.repos_for(purpose, repo_dir)
        target = repos[0]
        reason: str | None = None
        try:
            token = ghapp.mint(app_id, pem, repos, ghapp.PURPOSES[purpose].permissions, holder=holder)
        except ghapp.AppError as e:
            if e.reason not in _APP_FAILURES:
                lines.append(f"::warning::GitHub App: {e.reason} for {target}; no issue changed")
                continue
            reason = e.reason
        else:
            p = probe(token.value, target, timeout=10.0)
            if p.status in (401, 403) and not p.rate_limited:
                reason = "permission missing"
            elif p.status is None or not 200 <= p.status < 300:
                what = "rate limit" if p.rate_limited else f"GitHub answered HTTP {p.status}" if p.status is not None else "network error"
                lines.append(f"::warning::GitHub App: {what} for {target}; no issue changed")
                continue
        if reason is None:
            lines.append(f"GitHub App: reaches {target} ({purpose})")
        else:
            failed = True
            lines.append(f"::error::GitHub App cannot reach {target} ({reason})")
        try:
            tr = tr or tracker()
            lines += reconcile_app(tr, holder, target, purpose, reason, setup)
        except TrackerError as e:
            failed = True
            lines.append(f"::error::GitHub App {target}: the issue could not be written: {e}")
    return (1 if failed else 0), lines


@dataclass(frozen=True)
class AppIssue:
    number: int
    url: str
    holder: str
    target: str
    purpose: str
    reason: str


def open_app_issues(slug: str) -> list[AppIssue]:
    """The open `platform-token` issues of `slug` that are App issues; TrackerError when the list cannot be read."""
    code, out, err = autoissue.gh(["issue", "list", "-R", slug, "--label", LABEL, "--state", "open", "--limit", "100",
                                   "--json", "number,title,url,body,createdAt"], timeout=20.0)
    autoissue._check(code, err)
    found = []
    for item in autoissue._items(out):
        f: dict[str, str] = {}
        for ln in str(item.get("body") or "").splitlines():
            m = re.match(r"^- (repo|state|target|purpose|reason): (\S.*)$", ln)
            if m:
                f[m.group(1)] = m.group(2).strip()
        if f.get("state") == "app" and "target" in f:
            found.append(AppIssue(int(item.get("number") or 0), str(item.get("url") or ""), f.get("repo", ""), f["target"],
                                  f.get("purpose", "").split(" (", 1)[0], f.get("reason", "")))
    return found


# ---------------- cplat tokens check ----------------

def _origin_slug(repo_dir: Path) -> str | None:
    import core
    try:
        url = core.run(["git", "remote", "get-url", "origin"], cwd=repo_dir, check=False).stdout.strip()
    except Exception:  # noqa: BLE001
        return None
    found = core.parse_remote(url)             # any GitHub host (#1358)
    return found[1] if found else None


def check(secrets: list[str], repo_dir: Path, holder: str) -> tuple[int, list[str]]:
    lines: list[str] = []
    failed = False
    moment = now()
    tr = None
    for given in secrets:
        secret = canon(given)
        value = os.environ.get(given, "").strip()
        if not value:
            lines.append(f"::notice::{secret} is not set in {holder}; skipped (cplat platform doctor reports missing secrets)")
            continue
        target, why = SECRETS[secret].target(repo_dir, holder)
        if not target:
            lines.append(f"::notice::{secret}: no repo to check it against ({why}); skipped")
            continue
        p = probe(value, target, timeout=10.0)
        v = classify(p, moment.date())
        if v.kind == "unknown":
            what = "rate limit" if p.rate_limited else f"HTTP {p.status}" if p.status is not None else "network error"
            lines.append(f"::warning::{secret}: GitHub answered {what} for {target}; no issue changed")
            continue
        if v.kind == "accepted":
            lines.append(f"{secret}: accepted by GitHub, no expiry" if p.expires is None
                         else f"{secret}: accepted by GitHub, valid until {p.expires.isoformat()} ({v.days_left} days left)")
        elif v.kind == "expiring":
            lines.append(f"::warning::{secret} expires on {v.key.split(':', 1)[1]} ({v.days_left} days left)")
        else:
            failed = True
            lines.append(f"::error::{rejected_line(secret, holder)}")
        try:
            tr = tr or tracker()
            lines += reconcile(tr, holder, secret, target, v, moment)
        except TrackerError as e:
            failed = True
            lines.append(f"::error::{secret}: the token issue could not be written: {e}")
    if os.environ.get("PLATFORM_APP_ID", "").strip() and os.environ.get("PLATFORM_APP_PRIVATE_KEY", "").strip():
        code, more = check_app(repo_dir, holder, tr)
        failed = failed or code == 1
        lines += more
    return (1 if failed else 0), lines


def _host(repo_dir: Path) -> str:
    from urllib.parse import urlparse
    server = os.environ.get("GITHUB_SERVER_URL", "").strip()
    if server:
        return (urlparse(server).hostname or "github.com").lower()
    import doctor
    found = doctor.origin_of(repo_dir)
    return found[0] if found else "github.com"


def _delivery_lines(scope: str, repo_dir: Path, holder: str) -> list[str]:
    """The spec 243 delivery lines; none without a `DELIVERED_*` variable (a laptop run, an old workflow)."""
    import delivery
    if not any(k.startswith(delivery.PREFIX) for k in os.environ):
        return []
    return delivery.report(scope, repo_dir, _host(repo_dir), holder, os.environ)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="cplat tokens", description="platform tokens warn before they expire (spec 235)")
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("check", help="probe the secrets this repo holds and file, update or close their issues")
    q.add_argument("--secret", action="append", required=True, metavar="NAME", dest="names")
    q.add_argument("--repo-dir", default=".")
    q.add_argument("--repo", help="the holding repo OWNER/NAME (default: $GITHUB_REPOSITORY, then origin)")
    q.add_argument("--delivery", choices=("repo", "run-store"), default="repo",
                   help="which needed names to report as delivered or not (spec 243)")
    ns = p.parse_args(argv)
    unknown = [n for n in ns.names if n not in SECRETS]
    if unknown:
        print(f"unknown secret {unknown[0]}; allowed: {', '.join(SECRETS)}", file=sys.stderr)
        return 2
    repo_dir = Path(ns.repo_dir)
    holder = ns.repo or os.environ.get("GITHUB_REPOSITORY", "").strip() or _origin_slug(repo_dir)
    if not holder:
        print("the holding repo is unknown: pass --repo OWNER/NAME", file=sys.stderr)
        return 2
    code, lines = check(ns.names, repo_dir, holder)
    import secret_needs
    idle = secret_needs.idle_system(repo_dir)
    if idle:                                  # spec 248: said once, before the other lines
        print(f"nothing to deploy: {idle} needs no deploy token")
    for ln in _delivery_lines(ns.delivery, repo_dir, holder):
        print(ln)
    for ln in lines:
        print(ln)
    return code


# ---------------- reading token issues (doctor, next) ----------------

@dataclass(frozen=True)
class TokenIssue:
    number: int
    url: str
    secret: str
    holder: str
    state: str                                   # expiring | rejected
    expires: datetime.date | None
    status: int | None
    seen: str
    created_at: str


def holder(repo_dir: Path) -> tuple[str | None, str]:
    """(the repo whose token issues to read, the workflow that rechecks): the run store for the platform repo."""
    import dispatch_platform
    import runs
    if dispatch_platform.is_platform(repo_dir):
        return runs.configured_repo(), "cplat-tokens.yml"
    return _origin_slug(Path(repo_dir)), "tokens.yml"


def parse_issue(number: int, url: str, title: str, body: str, created_at: str) -> TokenIssue | None:
    f = _fields(body)
    if "secret" not in f or f.get("state") not in ("expiring", "rejected"):
        return None
    try:
        expires = datetime.date.fromisoformat(f["expires"]) if "expires" in f else None
    except ValueError:
        expires = None
    return TokenIssue(number, url, f["secret"], f.get("repo", ""), f["state"], expires,
                      int(f["status"]) if "status" in f else None, f.get("seen", ""), created_at)


def open_issues(slug: str) -> list[TokenIssue]:
    """The open `platform-token` issues of `slug`; TrackerError when the list cannot be read."""
    code, out, err = autoissue.gh(["issue", "list", "-R", slug, "--label", LABEL, "--state", "open", "--limit", "100",
                                   "--json", "number,title,url,body,createdAt"], timeout=20.0)
    autoissue._check(code, err)
    found = []
    for item in autoissue._items(out):
        issue = parse_issue(int(item.get("number") or 0), str(item.get("url") or ""), str(item.get("title") or ""),
                            str(item.get("body") or ""), str(item.get("createdAt") or ""))
        if issue is not None:
            found.append(issue)
    return found


def reason(i: TokenIssue) -> str:
    if i.state == "rejected":
        return f"{canon(i.secret)} was rejected by GitHub (HTTP {i.status})"
    return f"{canon(i.secret)} expires on {i.expires.isoformat() if i.expires else '?'}"


def waiting_items(slug: str, workflow: str) -> list[dict]:
    """`cplat next` items, one per open token issue of `slug`; raises TrackerError like `open_issues`."""
    return [{"id": f"token:{slug}:{i.secret}", "kind": "token", "stage": "Issue", "group": "stopped",
             "object": {"type": "issue", "repo": slug, "issue": i.number, "url": i.url, "secret": canon(i.secret), "state": i.state,
                        "expires": i.expires.isoformat() if i.expires else None, "status": i.status, "workflow": workflow},
             "since": i.created_at, "reason": reason(i), "command": f"gh secret set {canon(i.secret)} -R {slug}", "cwd_repo": slug,
             "consequence": None, "way_back": None} for i in open_issues(slug)]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
