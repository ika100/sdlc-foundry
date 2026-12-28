"""The evidence summary `cplat instance promote … staging prod` shows before a production promotion (spec 093, ADR-041).

It reads the run store (spec 085) for the smoke outcomes of the release's commit in dev and in staging, and the open
`smoke-failure` and `alert` issues of the service repo. It never blocks and never raises: what it cannot read becomes
`unknown (<why>)`; a read that failed becomes an `UNKNOWN:` line with one `Re-check:` line (spec 236, AC-236.5), and a
WARNING line comes only from data that was read: a release without a green staging smoke gets one first.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import core
import registry
import runlist
import runs
import runs_store
from core import PlatformError, run

RELEASE_FILES = {"CHANGELOG.md", "pyproject.toml", "uv.lock", "package.json", "pom.xml"}
LABELS = ("smoke-failure", "alert")
GREEN = {"passed", "passed-on-retry"}
SHA40 = re.compile(r"^sha-([0-9a-f]{40})$")
SHA7 = re.compile(r"^sha-([0-9a-f]{7})$")
RELEASE = re.compile(r"^v?(\d+\.\d+\.\d+)$")


def gh(args: list[str]) -> str:
    """`gh` wrapper (tests replace this)."""
    return run(["gh", *args]).stdout


def open_store(slug: str):   # tests replace this
    return runs.open_store(slug)


THIS_PR = "<this PR>"     # the PR number in a Re-check line written before the PR exists
RECHECK = f"cplat instance promote --refresh-evidence {THIS_PR}"
NOT_FOUND = re.compile(r"HTTP 404|HTTP 422|Not Found|No commit found")   # a read that worked and found nothing (spec 236)
# #1196: a run-store read that failed on the network is tried again with the backoff of every other `gh` call (core.run:
# 10 s doubling to 60 s, for up to NETWORK_RETRY_MAX_WAIT in all) before the evidence says `unknown`
TRANSIENT = re.compile(r"\btime(?:d)?[ -]?out\b|timed out", re.I)
REUSE_FOR = 30 * 60   # #1196: seconds a store read of the preview (`--dry-run`) is reused by the `--pr` run that follows it
# #1216: only a read with a green dev and a green staging smoke is kept, and a new ship or verify record of the repo drops it,
# so a cached "no record" (or red) never hides a smoke recorded after it
sleep = time.sleep    # tests replace these two
now = time.time


def today() -> date:         # tests replace this
    return dt.datetime.now(dt.timezone.utc).date()


def _reason(error: object) -> str:
    """One line for a failed read: the last line of its message, or the exception's name."""
    text = str(error).strip()
    return text.splitlines()[-1].strip() if text else type(error).__name__


def _item(what: str, reason: str) -> dict:
    return {"what": what, "reason": reason, "recheck": RECHECK}


@dataclass
class Evidence:
    service: str
    version: str
    commit: str | None = None
    evidence_commit: str | None = None
    note: str | None = None
    staging_tag: str | None = None
    staging_commit: str | None = None
    dev: dict = field(default_factory=dict)
    staging: dict = field(default_factory=dict)
    issues: list[dict] = field(default_factory=list)
    issues_error: str | None = None
    warning: str | None = None
    staging_digest: str | None = None
    shared_digest: str | None = None     # spec 106: staging and prod run this one image
    accepted: list[dict] = field(default_factory=list)   # spec 232: the reviewed vulnerabilities .trivyignore.yaml accepts
    accepted_error: str | None = None
    accepted_problems: list[str] = field(default_factory=list)   # entries the scans no longer accept (expired, no reason)
    unknown: list[dict] = field(default_factory=list)    # spec 236: reads that failed, {"what", "reason", "recheck"}

    def lines(self, pr: str | None = None) -> list[str]:
        """The evidence block; the UNKNOWN items and their one Re-check line come first (`pr`: the PR number or URL once known)."""
        short = lambda s: (s or "unknown")[:7]   # noqa: E731
        out = []
        if self.unknown:
            number = (m.group(1) if (m := re.search(r"/pull/(\d+)", pr or "")) else pr) or THIS_PR
            out += [f"UNKNOWN: {u['what']}: {u['reason']}" for u in self.unknown]
            out.append("Re-check: " + self.unknown[0]["recheck"].replace(THIS_PR, str(number)))
        if self.warning:
            out.append(f"WARNING: {self.version} of {self.service} has no green staging smoke: {self.warning}")
        out.append(f"evidence for {self.service} {self.version} (commit {short(self.commit)}):")
        if self.note:
            out.append(f"- evidence commit: {short(self.evidence_commit)} ({self.note})")
        if self.staging_commit:
            out.append(f"- staging runs: commit {short(self.staging_commit)} ({self.staging_tag})")
        else:
            out.append(f"- staging runs: {self.staging_tag}" if self.staging_tag and self.staging_tag != "latest"
                       else "- staging runs: no pinned build")
        for env, rec in (("dev", self.dev), ("staging", self.staging)):
            out.append(f"- smoke ({env}): " + ", ".join(p for p in (rec.get("text"), rec.get("at_text"), rec.get("link")) if p))
            if env == "dev" and rec.get("digest"):
                out.append(f"- digest checked in dev: {rec['digest']}")
                if self.staging_digest and self.staging_digest != rec["digest"]:
                    out.append(f"- WARNING: digest differs from what staging runs ({self.staging_digest})")
        if self.shared_digest:
            out.append(f"- image digest: {self.shared_digest} (same in staging and prod)")
        if self.accepted:
            out.append("- accepted vulnerabilities (.trivyignore.yaml, reviewed, not blocking): " + "; ".join(
                f"{a['id']} (until {a['expired_at']}: {a['statement']})" for a in self.accepted))
        out += [f"- WARNING: accepted vulnerability no longer valid: {p}" for p in self.accepted_problems]
        if self.issues_error is not None:
            out.append(f"- open issues: unknown ({self.issues_error})")
        elif self.issues:
            out.append(f"- open issues ({', '.join(LABELS)}): {len(self.issues)}: " + ", ".join(i["url"] for i in self.issues))
        else:
            out.append(f"- open issues ({', '.join(LABELS)}): none")
        return out

    def data(self) -> dict:
        return {"service": self.service, "version": self.version, "commit": self.commit, "evidence_commit": self.evidence_commit,
                "note": self.note, "staging_tag": self.staging_tag, "staging_commit": self.staging_commit, "dev": self.dev,
                "staging": self.staging, "issues": self.issues, "issues_error": self.issues_error, "warning": self.warning,
                "staging_digest": self.staging_digest, "shared_digest": self.shared_digest, "accepted": self.accepted,
                "accepted_error": self.accepted_error, "accepted_problems": self.accepted_problems,
                "unknown": self.unknown}


def _api(repo: str, ref: str) -> dict:
    data = json.loads(gh(["api", f"repos/{repo}/commits/{ref}"]) or "null")
    if not isinstance(data, dict):
        raise ValueError("unreadable commit")
    return data


def _release_commit(repo: str, version: str, unknown: list[dict] | None = None) -> tuple[str | None, str | None, str | None]:
    """(commit, evidence commit, note): a release-PR merge commit is looked up by its first parent. A tag that is not there
    gives (None, None, None); a read that failed also adds an item to `unknown` (spec 236)."""
    ref = version if version.startswith("v") else f"v{version}"
    try:
        c = _api(repo, ref)
    except (PlatformError, ValueError) as e:
        if unknown is not None and not NOT_FOUND.search(str(e)):
            unknown.append(_item(f"the release commit of {ref} in {repo}", _reason(e)))
        return None, None, None
    sha = c.get("sha")
    parents = [p.get("sha") for p in c.get("parents") or [] if isinstance(p, dict)]
    files = [f.get("filename") for f in c.get("files") or [] if isinstance(f, dict)]
    if len(parents) == 2 and files and all(f in RELEASE_FILES for f in files):
        return sha, parents[0], "the release commit only changes " + ", ".join(sorted(files))
    return sha, sha, None


def _accepted(repo: str, ref: str | None) -> tuple[list[dict], list[str], str | None]:
    """Spec 232: the entries of the service repo's .trivyignore.yaml at `ref` that its image scans accept (a file without
    entries, or none at all, gives []), or the reason the file could not be read. Never raises."""
    import base64

    import accepted
    if not ref:
        return [], [], None
    try:
        raw = gh(["api", f"repos/{repo}/contents/{accepted.FILE}?ref={ref}", "--jq", ".content"])
    except PlatformError as e:
        return [], [], None if NOT_FOUND.search(str(e)) else _reason(e)
    except Exception as e:  # noqa: BLE001  (the evidence never blocks a promotion)
        return [], [], f"{type(e).__name__}: {e}"
    try:
        text = base64.b64decode("".join((raw or "").split())).decode()
    except ValueError as e:
        return [], [], f"unreadable {accepted.FILE}: {e}"
    entries, problems = accepted.parse(text, today())
    return [e.data() for e in entries], problems, None


def _staging_commit(repo: str, tag: str | None, unknown: list[dict] | None = None) -> str | None:
    if not tag:
        return None
    if m := SHA40.match(tag):
        return m.group(1)
    if m := SHA7.match(tag):
        ref = m.group(1)
    elif m := RELEASE.match(tag):
        ref = f"v{m.group(1)}"
    else:
        return None
    try:
        return _api(repo, ref).get("sha")
    except (PlatformError, ValueError) as e:
        if unknown is not None and not NOT_FOUND.search(str(e)):
            unknown.append(_item(f"the commit of staging's tag {tag} in {repo}", _reason(e)))
        return None


def _word(sec: dict) -> str:
    o = sec.get("outcome")
    if o == "passed":
        return f"passed {sec.get('passed', 0)}/{sec.get('total', 0)}"
    if o == "passed-on-retry":
        return "passed on retry"
    if o == "timed-out":
        return "red (timed out after 600s)"
    if o == "not-run":
        return f"not run: {sec.get('reason')}"
    return f"red ({len(sec.get('failing') or [])} failing)"


def _stamp(at: str | None) -> str | None:
    try:
        return dt.datetime.fromisoformat(str(at).replace("Z", "+00:00")).astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return None


def _entry(sec: dict, path: str, store: str, fallback: str | None) -> dict:
    at = sec.get("at") or fallback
    return {"outcome": sec.get("outcome"), "text": _word(sec), "at": at, "at_text": _stamp(at), "reason": sec.get("reason"),
            "base_url": sec.get("base_url"), "digest": sec.get("digest"), "path": path, "rank": "",
            "link": f"{runs_store.web_url(store)}/blob/HEAD/{path}" if path else "on this machine, not uploaded yet"}


def _transient(error: Exception) -> bool:
    """A store read that failed on the network or a timeout, so it may succeed when tried again (#1196)."""
    said = str(error)
    return bool(core.NETWORK_DOWN.search(said) or core.NETWORK_FLAKY.search(said) or TRANSIENT.search(said))


def _read_store(store: str, days: list[date], patience: float) -> list[tuple[str, str]]:
    """The run store's files of `days`; a transient failure is tried again for up to `patience` seconds (#1196)."""
    waited, backoff = 0.0, 10.0
    while True:
        try:
            return runlist.read_days(open_store(store), store, days)
        except Exception as e:  # noqa: BLE001  (the caller turns the last error into "not readable")
            if not _transient(e) or waited + backoff > patience:
                raise
            print(f"run store {store} hit a network error ({str(e).strip().splitlines()[-1] if str(e).strip() else type(e).__name__}): "
                  f"trying again in {int(backoff)} s (waited {int(waited // 60)} of {int(patience // 60)} min)",
                  file=sys.stderr, flush=True)
            sleep(backoff)
            waited += backoff
            backoff = min(backoff * 2, 60.0)


def _cache_file(svc_repo: str, shas: set[str]) -> Path:
    key = hashlib.sha1(f"{svc_repo} {' '.join(sorted(shas))}".encode()).hexdigest()[:16]
    return runs.state_dir() / "evidence" / f"{key}.json"


def _cached(svc_repo: str, shas: set[str]) -> tuple[dict | None, dict | None] | None:
    """(dev, staging) of a successful read of these records less than REUSE_FOR ago (#1196), or None."""
    try:
        data = json.loads(_cache_file(svc_repo, shas).read_text())
        if data.get("repo") == svc_repo and 0 <= now() - float(data["at"]) < REUSE_FOR:
            return data.get("dev"), data.get("staging")
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _settled(entry: dict | None) -> bool:
    return isinstance(entry, dict) and entry.get("outcome") in GREEN


def forget(svc_repo: str | None) -> None:
    """Drop every kept read of `svc_repo`'s records: a new ship or verify record may change them (#1216). Never raises."""
    if not svc_repo:
        return
    try:
        for f in (runs.state_dir() / "evidence").glob("*.json"):
            try:
                if json.loads(f.read_text()).get("repo") == svc_repo:
                    f.unlink(missing_ok=True)
            except (OSError, ValueError, AttributeError):
                continue
    except OSError:
        pass


def _remember(svc_repo: str, shas: set[str], dev: dict | None, stg: dict | None) -> None:
    if not (_settled(dev) and _settled(stg)):     # #1216: a missing or red smoke may be followed by a green one: read again
        try:
            _cache_file(svc_repo, shas).unlink(missing_ok=True)
        except OSError:
            pass
        return
    try:
        f = _cache_file(svc_repo, shas)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"repo": svc_repo, "at": now(), "dev": dev, "staging": stg}))
    except OSError:
        pass


def _records(svc_repo: str, shas: set[str], days: int, *, patience: float = 0.0,
             reuse: bool = False) -> tuple[dict | None, dict | None, str | None]:
    """(newest dev entry, newest staging entry, why not) from the last 30 days of the run store: the smoke sections of
    ship records and of `instance verify` records (#422). Records still in this machine's buffer count too (J21-1: a
    network drop left the staging smoke unuploaded, and the prod check missed it); `why` is why the store could not be read or is not configured (an UNKNOWN item).
    #1196: a transient failure is read again for up to `patience` seconds; with `reuse`, a successful read of the same
    records in the last REUSE_FOR seconds (the preview's) is used instead of a new one, and a successful read with green dev
    and staging smokes is kept (#1216: a "no record" is never kept, and a new ship or verify record drops the kept read)."""
    store = runs.configured_repo()
    if not store:
        return None, None, "no run store configured: set CPLAT_RUNS_REPO"
    if reuse and (hit := _cached(svc_repo, shas)) is not None:
        return hit[0], hit[1], None
    why = None
    try:
        days = [today() - dt.timedelta(days=n) for n in range(days)]
        files = _read_store(store, days, patience)
    except Exception as e:  # noqa: BLE001  (an unreadable store is "no record")
        files, why = [], _reason(e)
    found = [(path, text) for path, text in files] + [(None, rec) for rec in runs._safe_buffer() if not rec.get("followup")]
    best: dict[str, dict] = {}
    for path, text in found:
        try:
            rec = json.loads(text) if isinstance(text, str) else text
            sec = rec["smoke"]
            if rec.get("kind") not in ("ship", "verify") or rec.get("repo") != svc_repo or not isinstance(sec, dict):
                continue
            if rec["kind"] == "verify":       # #422: `cplat instance verify <env>` records one environment
                pairs = [(sec.get("env"), sec)] if sec.get("env") in ("dev", "staging") else []
            else:
                pairs = [("dev", sec), ("staging", sec.get("staging"))]
            for env, s in pairs:
                if isinstance(s, dict) and s.get("image") in shas:
                    e = _entry(s, path, store, rec.get("ended_at"))
                    e["rank"] = str(sec.get("at") or rec.get("ended_at") or "")   # the record's time, dev's `at` first
                    if env not in best or e["rank"] > best[env]["rank"]:
                        best[env] = e
        except (ValueError, KeyError, TypeError):
            continue
    if why is None and shas:
        _remember(svc_repo, shas, best.get("dev"), best.get("staging"))
    return best.get("dev"), best.get("staging"), why


def _issues(repo: str) -> tuple[list[dict], str | None]:
    seen: dict[str, dict] = {}
    for label in LABELS:
        try:
            rows = json.loads(gh(["issue", "list", "-R", repo, "--state", "open", "--label", label,
                                  "--json", "number,title,url", "--limit", "50"]) or "[]")
        except (PlatformError, ValueError) as e:
            return [], str(e).strip().splitlines()[-1] if str(e).strip() else type(e).__name__
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and r.get("url"):
                seen.setdefault(r["url"], {"number": r.get("number"), "title": r.get("title"), "url": r["url"]})
    return list(seen.values()), None


def summary(svc: dict, version: str, staging_tag: str | None, *, days: int = 30, fresh: bool = False) -> Evidence:
    """The evidence for `svc` at release `version` (e.g. v1.4.0) with staging pinned to `staging_tag`. Never raises. The
    store read waits out a dropped network and reuses the preview's read unless `fresh` (#1196)."""
    ev = Evidence(service=str(svc.get("name")), version=version, staging_tag=staging_tag)
    try:
        repo = str(svc.get("repo"))
        ev.commit, ev.evidence_commit, ev.note = _release_commit(repo, version, ev.unknown)
        ev.staging_commit = _staging_commit(repo, staging_tag, ev.unknown)
        if ev.commit and ev.staging_commit == ev.commit:     # staging runs the tagged commit itself: that build is the evidence,
            ev.evidence_commit, ev.note = ev.commit, None    # even when it only changes the release files (journey 2026-11-05)
        shas = {s for e in (ev.evidence_commit,) if e for s in (f"sha-{e}", f"sha-{e[:7]}")}
        dev, stg, why = _records(repo, shas, days, patience=core.NETWORK_RETRY_MAX_WAIT, reuse=not fresh)
        if why:
            ev.unknown.append(_item(f"the smoke records in the run store {runs.configured_repo() or '(none)'}", why))
        absent = f"unknown ({why})" if why else "no record"
        ev.dev = dev or {"outcome": None, "text": absent}
        ev.staging = stg or {"outcome": None, "text": absent}
        if ev.dev.get("digest") and staging_tag:
            image = str(svc.get("image") or repo)
            try:
                image = registry.image_name(svc, repo)
                ev.staging_digest = registry.digest(image, staging_tag)
            except Exception as e:  # noqa: BLE001  (an unreadable digest is unknown; a tag not published only leaves the flag out)
                if "is not among the package versions" not in str(e):
                    ev.unknown.append(_item(f"the staging image digest of {image}:{staging_tag}", _reason(e)))
        ev.issues, ev.issues_error = _issues(repo)
        if ev.issues_error is not None:
            ev.unknown.append(_item(f"the open {' and '.join(LABELS)} issues of {repo}", ev.issues_error))
        ref = ev.evidence_commit or ev.commit
        ev.accepted, ev.accepted_problems, ev.accepted_error = _accepted(repo, ref)
        if ev.accepted_error is not None:
            ev.unknown.append(_item(f".trivyignore.yaml at {str(ref)[:7]} of {repo}", ev.accepted_error))
        ev.warning = _warning(ev, store_read=why is None)
    except Exception as e:  # noqa: BLE001  (the summary never blocks a promotion)
        ev.unknown.append(_item(f"the evidence of {ev.service} {version}", _reason(e)))
        ev.dev = ev.dev or {"outcome": None, "text": "unknown"}
        ev.staging = ev.staging or {"outcome": None, "text": "unknown"}
    return ev


def _warning(ev: Evidence, *, store_read: bool) -> str | None:
    """A WARNING reason from data that was read only: the commits differ (both read), the staging smoke is red, timed out or
    not run, or the store was read, the evidence commit is known and it holds no staging smoke record."""
    e, s = ev.evidence_commit, ev.staging_commit
    if e and s and not (s == e or s[:7] == e[:7]):
        return f"staging runs {s[:7]}, not {e[:7]}"
    o = ev.staging.get("outcome")
    if o in GREEN:
        return None
    if o in {"red", "timed-out"}:
        return "staging smoke red"
    if o == "not-run":
        return f"staging smoke not run: {ev.staging.get('reason')}"
    if store_read and e:     # a store that could not be read says nothing about the smoke (it is an unknown item)
        return "no staging smoke record"
    return None
