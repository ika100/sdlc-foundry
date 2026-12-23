"""Decide whether a build that passed its dev smoke is promoted to staging (spec 093, ADR-041).

`decide` reads the linked system repo through `gh api` (as `smoke.dev_url` does) and returns a `Decision`: promote, or skip with
the reason that `cplat ship deploy` prints as `Promotion (staging): not promoted: <reason>`. It never raises. The dispatch and the
wait for the pin PR live in `staging_deploy`.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

import envlimit
import model
import runs
import smoke
from core import PlatformError, run

SHA40 = re.compile(r"^sha-([0-9a-f]{40})$")
SHA7 = re.compile(r"^sha-([0-9a-f]{7})$")
RELEASE = re.compile(r"^\d+\.\d+\.\d+$")
WORKFLOW = ".github/workflows/pin-staging.yml"


def gh(args: list[str], *, cwd: Path | None = None, check: bool = False) -> str:
    """`gh` wrapper (tests replace this)."""
    return run(["gh", *args], cwd=cwd, check=check).stdout


@dataclass
class Decision:
    action: str                  # "promote" | "skip"
    reason: str | None
    app: str | None
    app_dir: str | None
    service: str
    tag: str
    previous: str | None
    workflow: bool

    @property
    def promote(self) -> bool:
        return self.action == "promote"


def pr_branch(svc: str, tag: str) -> str:
    return f"pin/staging-{svc}-{tag.removeprefix('sha-')[:7]}"


def run_name(svc: str, tag: str) -> str:
    return f"pin-staging {svc} {tag}"


def record_url(run_id: str | None) -> str | None:
    store = runs.configured_repo()
    if not store or not run_id:
        return None
    import runs_store  # noqa: PLC0415
    return f"{runs_store.web_url(store)}/blob/HEAD/runs/{datetime.now(timezone.utc):%Y/%m/%d}/{run_id}.json"


# ---------------- reading the system repo ----------------

def _try(args: list[str], repo: Path) -> str:
    try:
        return gh(args, cwd=repo) or ""
    except PlatformError:
        return ""


def _read(slug: str, path: str, repo: Path) -> dict | None:
    text = _try(["api", f"repos/{slug}/contents/{path}", "-H", "Accept: application/vnd.github.raw"], repo)
    try:
        data = yaml.safe_load(text) if text.strip() else None
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def _app_dirs(slug: str, repo: Path) -> list[str] | None:
    try:
        data = json.loads(_try(["api", f"repos/{slug}/contents/applications"], repo) or "null")
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [e["name"] for e in data if isinstance(e, dict) and e.get("type") == "dir" and e.get("name")]


def _list_dirs(slug: str, path: str, repo: Path) -> list[str] | None:
    try:
        data = json.loads(_try(["api", f"repos/{slug}/contents/{path}"], repo) or "null")
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [e["name"] for e in data if isinstance(e, dict) and e.get("type") == "dir" and e.get("name")]


def _read_text(slug: str, path: str, repo: Path) -> str | None:
    return _try(["api", f"repos/{slug}/contents/{path}", "-H", "Accept: application/vnd.github.raw"], repo) or None


def resolve(service_slug: str, tag: str | None, repo: Path | None = None, strict: bool = False) -> str | None:
    """The commit sha a staging tag names: sha-<40>, sha-<7> and X.Y.Z (through the release tag). With `strict`, a failed API
    read raises `verdict.Unreadable` (spec 236); a tag that names no commit is still None."""
    if not tag:
        return None
    if m := SHA40.match(tag):
        return m.group(1)
    if m := SHA7.match(tag):
        ref = m.group(1)
    elif RELEASE.match(tag):
        ref = f"v{tag}"
    else:
        return None
    args = ["api", f"repos/{service_slug}/commits/{ref}", "--jq", ".sha"]
    if strict:
        import verdict
        try:
            out = (gh(args, cwd=repo or Path.cwd(), check=True) or "").strip()
        except PlatformError as e:
            if verdict.NOT_FOUND.search(str(e)):
                return None
            raise verdict.Unreadable(f"the commit of {tag}", str(e)) from e
    else:
        out = _try(args, repo or Path.cwd()).strip()
    return out if re.fullmatch(r"[0-9a-f]{40}", out) else None


def newer(service_slug: str, build: str, staging: str, repo: Path | None = None) -> str:
    """The compare status of `build...staging`: `ahead` means staging is already past the build."""
    return _try(["api", f"repos/{service_slug}/compare/{build}...{staging}", "--jq", ".status"], repo or Path.cwd()).strip()


def has_workflow(slug: str, repo: Path | None = None) -> bool:
    text = _try(["api", f"repos/{slug}/contents/{WORKFLOW}", "-H", "Accept: application/vnd.github.raw"], repo or Path.cwd())
    return bool(text.strip())


# ---------------- the decision ----------------

def _find(repo: Path, apps: list[str], svc: str):
    """(slug, app dir, component, model, me) of the first linked system repo that lists the service, like `smoke.dev_url`."""
    me = smoke._slug(repo)
    for slug in apps:
        for a in _app_dirs(slug, repo) or []:
            m = model.load_remote(a, lambda p, slug=slug: _read(slug, p, repo))
            c = m.find_component(me, svc)
            if c is not None:
                return slug, f"applications/{a}", c, m, me
    return None


def decide(repo: Path, st: dict, apps: list[str], svc: str, dev: smoke.SmokeResult) -> Decision:
    tag = str(st.get("deployed") or "")

    def skip(reason, **kw) -> Decision:
        base = {"app": None, "app_dir": None, "previous": None, "workflow": False}
        return Decision("skip", reason, service=svc, tag=tag, **{**base, **kw})

    if dev.outcome in {"red", "timed-out"}:
        return skip("dev smoke red")
    if dev.outcome == "not-run":
        return skip(f"dev smoke not run: {dev.reason}")
    try:
        found = _find(repo, apps or [], svc)
        if found is None:
            return skip(f"{svc} is not in the linked system repo")
        slug, app_dir, comp, m, me = found
        name = comp.name
        where = {"app": slug, "app_dir": app_dir}
        if m.staging_promotion(comp) != "after-dev-smoke":
            return skip(f"automatic promotion to staging is off for {name}", **where)
        if (inst := m.instance(name, "staging")) is None:
            return skip(f"{name} is not in staging yet: the first promotion is manual: /instance:promote {name} --to staging", **where)
        previous = inst.tag
        where["previous"] = previous
        build = SHA40.match(tag).group(1) if SHA40.match(tag) else None
        have = resolve(me, previous, repo)
        if build and have:
            if have == build:
                return skip(f"staging already runs {tag}: nothing pinned", **where)
            if newer(me, build, have, repo) == "ahead":
                return skip(f"staging already runs a newer build of {name} ({have[:7]}): nothing pinned", **where)
        limits, unreadable = envlimit.remote_limits(
            lambda p: _list_dirs(slug, p, repo), lambda p: _read_text(slug, p, repo), "staging")
        if limits or unreadable:
            return skip(envlimit.skip_reason(limits, unreadable), **where)
        if not has_workflow(slug, repo):
            return skip(f"the system repo {app_dir.split('/', 1)[1]} has no pin-staging workflow (update it with /platform:update)", **where)
        return Decision("promote", None, slug, app_dir, name, tag, previous, True)
    except (PlatformError, OSError, ValueError) as e:
        return skip(f"{svc} is not in the linked system repo" if not isinstance(e, ValueError) else f"promote: {e}")
