"""`cplat system release` — release every component of a system with unreleased changes in one call (spec 237, ADR-082).

Run in the gitops-app repo (`--repo DIR`, default `.`). It prints one line per component of the system (`release <c>: <previous> ->
<version> on <commit>` or `skip <c>: <reason>`), then starts one detached driver (`release --loop`, hidden, `sysrelease_driver`) and
prints `driver:` and `next:`. The state `<git dir>/cplat-system-release.json` is written by this start call only; the progress file
`<git dir>/cplat-system-release-driver.json` only by the driver. Neither is committed. `spawn` and `alive` are the seams tests replace,
and the lookups of the clone (`promote.component_clone`) and the target (`comprelease.target`) are resolved at call time.
A component whose previous follow-up PR is still open (`sysrelease_waiter.open_follow_up`) is skipped with `follow-up PR <url> of
<version> is not merged yet` (spec 252).

  cplat system release [--system NAME]            start the driver (or print the live one again)
  cplat system release wait [--timeout T]         a line per driver step, then one result (DONE, STOPPED, WAIT, TIMEOUT)
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import appship_driver
import appship_proc
import comprelease
import core
import detached
import gitops as gitopsmod
import model
import promote
import shapecmd
import ship
from core import PlatformError

STATE_FILE = "cplat-system-release.json"
PROGRESS_FILE = "cplat-system-release-driver.json"
LOCK_FILE = "cplat-system-release.lock"
NOT_GITOPS = "cplat system release runs in a gitops-app repo; release this component with /component:release"
NEXT_LINE = "next: cplat system release wait"
NO_NEXT = ("nothing new since", "is already released as")


def now_iso() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---------------- the seams ----------------

def spawn(gitops: Path) -> dict:
    """Start `system release --loop` detached from this process; returns the `driver` entry of the state. Raises OSError."""
    import headless
    log = headless.log_dir(Path(gitops)) / f"{dt.datetime.now():%Y-%m-%d_%H%M%S}-system-release-driver.log"
    env = {k: v for k, v in os.environ.items() if k not in appship_driver.SCRUBBED}
    cmd = [*detached.cplat_cmd(), "system", "release", "--loop", "--repo", str(gitops)]
    with open(log, "ab") as out:
        p = subprocess.Popen(detached.refuse_ephemeral(cmd), cwd=gitops, env=env, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=subprocess.STDOUT, start_new_session=True)
    return {"pid": p.pid, "log": str(log), "started": now_iso()}


def alive(pid: int | None) -> bool:
    return appship_proc.alive(pid, marker="release")


def target(clone: Path) -> dict:
    """The release decision of one clone (`comprelease.target`, resolved at call time)."""
    return comprelease.target(clone)


# ---------------- state and progress files ----------------

def git_dir(gitops: Path) -> Path:
    d = core.git_dir(gitops)
    if d is None:
        raise PlatformError(f"{gitops} is not a git repo")
    return d


def state_path(gitops: Path) -> Path:
    return git_dir(gitops) / STATE_FILE


def progress_path(gitops: Path) -> Path:
    return git_dir(gitops) / PROGRESS_FILE


def load_state(gitops: Path) -> dict | None:
    try:
        data = json.loads(state_path(gitops).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_state(gitops: Path, st: dict) -> None:
    f = state_path(gitops)
    tmp = f.with_name(f.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(st, indent=2) + "\n")
    os.replace(tmp, f)


def progress(gitops: Path, st: dict | None = None) -> dict | None:
    """The driver's progress file. A file whose pid or sid is not the state's driver pid is ignored (#1165)."""
    try:
        data = json.loads(progress_path(gitops).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    st = st if st is not None else load_state(gitops)
    if st and st.get("driver") and not appship_driver.written_by(data, st["driver"]):
        return None
    return data


@contextmanager
def _locked(gitops: Path) -> Iterator[None]:
    with open(git_dir(gitops) / LOCK_FILE, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


# ---------------- start ----------------

def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else "no output"


def _plan(gitops: Path, comp: object) -> tuple[str, dict | None]:
    """One component: (its output line, its state entry or None when it is skipped)."""
    name, repo = comp.name, comp.repo  # type: ignore[attr-defined]
    if comp.external:  # type: ignore[attr-defined]
        return f"skip {name}: external component, not released here", None
    if not repo:
        return f"skip {name}: no repo in system.yaml", None
    try:
        clone = Path(promote.component_clone(gitops, repo))
    except (PlatformError, OSError) as e:
        return f"skip {name}: cannot clone {repo}: {_last_line(str(e))}", None
    found = ship.service_slug(clone)
    if found != repo:
        return f"skip {name}: {clone} is {found}, not {repo}", None
    import sysrelease_waiter
    open_pr = sysrelease_waiter.open_follow_up(repo)
    if open_pr:
        return f"skip {name}: follow-up PR {open_pr.get('url')} of {open_pr.get('version')} is not merged yet", None
    t = target(clone)
    if not t.get("ok"):
        reason = str(t.get("reason") or "refused")
        if not any(s in reason for s in NO_NEXT) and t.get("next"):
            reason = f"{reason}; next: {t['next']}"
        return f"skip {name}: {reason}", None
    entry = {"name": name, "repo": repo, "clone": str(clone), "commit": t["commit"], "version": t["version"],
             "previous": t.get("previous"), "shape": t.get("shape"), "subjects": list(t.get("subjects") or []),
             "version_file": t.get("version_file")}
    return f"release {name}: {t.get('previous') or 'none'} -> {t['version']} on {t['commit']}", entry


def start(gitops: Path, system: str | None = None) -> tuple[int, list[str]]:
    """The start call: (exit code, output lines)."""
    gitops = Path(gitops)
    if shapecmd.route(gitops)["shape"] != "gitops-app":
        return 1, [NOT_GITOPS]
    with _locked(gitops):
        st = load_state(gitops)
        drv = (st or {}).get("driver")
        if drv and alive(drv.get("pid")):
            return 0, [f"driver: pid {drv['pid']}, log {drv['log']}", NEXT_LINE]
        app = gitopsmod.find_app(gitops, system)
        m = model.load_dir(app)
        lines: list[str] = []
        entries: list[dict] = []
        skipped: list[dict] = []
        for comp in m.components:
            line, entry = _plan(gitops, comp)
            lines.append(line)
            if entry:
                entries.append(entry)
            else:
                skipped.append({"name": comp.name, "reason": line.split(": ", 1)[1]})
        new = {"system": m.system, "started": now_iso(), "driver": None, "components": entries, "skipped": skipped}
        progress_path(gitops).unlink(missing_ok=True)
        if not entries:
            save_state(gitops, new)
            return 0, [*lines, "nothing to release"]
        try:
            rec = spawn(gitops)
        except OSError as e:
            raise PlatformError(f"cannot start the release driver: {e}") from e
        new["driver"] = rec
        save_state(gitops, new)
        return 0, [*lines, f"driver: pid {rec['pid']}, log {rec['log']}", NEXT_LINE]


# ---------------- CLI ----------------

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat system release", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", choices=["wait"], default=None)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--system", default=None)
    ap.add_argument("--timeout", type=float, default=540.0)
    ap.add_argument("--interval", type=float, default=5.0, help=argparse.SUPPRESS)
    ap.add_argument("--loop", action="store_true", help=argparse.SUPPRESS)
    ns = ap.parse_args(argv)
    gitops = Path(ns.repo).resolve()
    if ns.loop:
        import sysrelease_driver
        return sysrelease_driver.loop(gitops)
    if ns.cmd == "wait":
        import sysrelease_wait
        return sysrelease_wait.main_wait(gitops, ns.timeout, ns.interval)
    code, lines = start(gitops, ns.system)
    print("\n".join(lines))
    return code
