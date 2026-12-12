"""The merge waiter of a system release's follow-up PR (spec 252).

`start` runs one detached `cplat pr wait <url> --merge -R <repo>` per follow-up PR and writes a record of it per component repo
under the user's state directory (`record_path`). Only `start` writes the record; the next `start` of that component replaces it.
No merged state ever comes from a record: `status` derives the state from GitHub (`pr_state`), the waiter's pid (`alive`) and its
log. The result table, the open-follow-up guard and `cplat next` read the waiter only through this module.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path

import appship_driver
import appship_proc
import core
import detached
import dispatch_state
import headless
import needs

DIR = "release-follow-up"
NO_RESULT = "the merge waiter ended without a result"
_RESULT = re.compile(r"^[A-Z][A-Z ]*:")


def record_path(slug: str) -> Path:
    return dispatch_state.state_root() / DIR / f"{dispatch_state.slug_dir(slug)}.json"


# ---------------- the seams ----------------

def spawn(argv: list[str], cwd: Path, log: Path) -> int:
    """Start `argv` (logical: `["cplat", ...]`) detached in `cwd`, output appended to `log`; returns its pid. Raises OSError."""
    env = {k: v for k, v in os.environ.items() if k not in appship_driver.SCRUBBED}
    cmd = [*detached.cplat_cmd(), *argv[1:]]
    with open(log, "ab") as out:
        p = subprocess.Popen(detached.refuse_ephemeral(cmd), cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=subprocess.STDOUT, start_new_session=True)
    return p.pid


def pr_state(url: str) -> str | None:
    """`merged`, `open` or `closed` from one `gh pr view`; None when it cannot be read."""
    try:
        proc = core.run(["gh", "pr", "view", url, "--json", "state,mergedAt"], check=False, timeout=30)
        data = json.loads(proc.stdout or "") if proc.returncode == 0 else None
    except (core.PlatformError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("state"):
        return None
    return "merged" if data.get("mergedAt") or data["state"] == "MERGED" else str(data["state"]).lower()


def alive(pid: int | None) -> bool:
    return appship_proc.alive(pid, marker="pr wait")


# ---------------- start and record ----------------

def start(gitops: Path, entry: dict, url: str, worktree: Path) -> dict:
    """Start the waiter of one follow-up PR and record it; an OSError from `spawn` propagates and leaves no record."""
    now = dt.datetime.now()
    log = headless.log_dir(Path(gitops)) / f"{now:%Y-%m-%d_%H%M%S}-follow-up-{entry['name']}-{entry['version']}.log"
    argv = ["cplat", "pr", "wait", url, "--merge", "-R", entry["repo"]]
    pid = spawn(argv, worktree, log)
    rec = {"repo": entry["repo"], "component": entry["name"], "version": entry["version"], "url": url, "pid": pid,
           "log": str(log), "worktree": str(worktree), "gitops": dispatch_state.slug_of(gitops),
           "started": now.isoformat(timespec="seconds")}
    dispatch_state.write_json(record_path(entry["repo"]), rec)
    return rec


def load(slug: str) -> dict | None:
    return dispatch_state.read_json(record_path(slug))


# ---------------- state ----------------

def last_result(log: str | None) -> str:
    """The last status line of the log (`RED: ...`), else its last non-empty line, else `NO_RESULT`; at most 200 characters."""
    try:
        lines = [ln.strip() for ln in Path(str(log)).read_text(errors="replace").splitlines()] if log else []
    except OSError:
        lines = []
    lines = [ln for ln in lines if ln]
    for ln in reversed(lines):
        if _RESULT.match(ln):
            return ln[:200]
    return lines[-1][:200] if lines else NO_RESULT


def status(url: str, pid: int | None, log: str | None) -> dict:
    """`{"state": merged | merging | not-merged | unknown, "reason": str | None}` with one `pr_state` call."""
    state = pr_state(url)
    if state == "merged":
        return {"state": "merged", "reason": None}
    if alive(pid):
        return {"state": "merging", "reason": None}
    if state in ("open", "closed"):
        return {"state": "not-merged", "reason": last_result(log)}
    return {"state": "unknown", "reason": None}


def open_follow_up(slug: str) -> dict | None:
    """The record of `slug` while its follow-up PR is still open (or unreadable with a live waiter), else None."""
    rec = load(slug)
    if not rec:
        return None
    state = pr_state(str(rec.get("url")))
    if state == "open" or (state is None and alive(rec.get("pid"))):
        return rec
    return None


def _records(slug: str) -> list[dict]:
    root = record_path(slug).parent
    out = []
    try:
        paths = sorted(root.glob("*.json"))
    except OSError:
        return out
    for p in paths:
        rec = dispatch_state.read_json(p)
        if rec and (rec.get("repo") == slug or rec.get("gitops") == slug):
            out.append(rec)
    return out


def next_items(slug: str) -> list[dict]:
    """One `follow-up` item per record of `slug` (or whose gitops repo is `slug`) whose waiter ended without a merge."""
    items = []
    for rec in _records(slug):
        try:
            url, repo, version = str(rec["url"]), str(rec["repo"]), str(rec["version"])
            st = status(url, rec.get("pid"), rec.get("log"))
            if st["state"] != "not-merged":
                continue
            items.append({
                "id": f"follow-up:{repo}:{version}", "kind": "follow-up", "stage": "Release", "group": "stopped",
                "object": needs._obj("pr", repo, component=rec.get("component"), version=version, url=url),
                "since": rec.get("started"), "what": f"release follow-up {url}", "reason": f"not merged: {st['reason']}",
                "command": f"cplat pr wait {url} --merge -R {repo}", "cwd_repo": repo, "consequence": None,
                "way_back": None})
        except (KeyError, TypeError, ValueError):
            continue
    return items
