"""The taint store, the decision of the PreToolUse hook and `cplat taint status|clear|hook`.

A session that read secret material is tainted (one record per session id); a tainted session cannot publish outside the
machine, and only a person clears the taint. Stdlib only, Python 3.9: the launcher runs the hook as `python3 -I`.

  cplat taint status [--repo-dir DIR]                 the tainted sessions
  cplat taint clear <session-id> | --all [--repo-dir DIR]   clear them (a person, outside the agent)
  cplat taint hook                                     the PreToolUse hook (JSON on stdin)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # `python3 -I` has no script dir on the path

import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from datetime import datetime  # noqa: E402
from typing import Any, Optional  # noqa: E402

GUARD_MESSAGE = "refused: only a person can clear a taint, outside the agent"
UNREADABLE = "unreadable taint record"
FAILED = "taint check failed"
_SESSION = re.compile(r"[A-Za-z0-9_-]{1,128}")
_TIME = "%Y-%m-%dT%H:%M:%S"
_PUBLISHING_TOOLS = ("Bash", "WebFetch", "WebSearch")


@dataclass(frozen=True)
class Decision:
    allow: bool
    message: Optional[str]
    tainted_after: bool
    taint: Any            # taintrules.Taint | None: the taint this call added
    publish: Optional[str]   # the refused rule label (publish refusals only)


def clock() -> datetime:
    return datetime.now()


def _text(moment: datetime) -> str:
    return moment.strftime(_TIME)


def _valid(session_id: Any) -> bool:
    return isinstance(session_id, str) and _SESSION.fullmatch(session_id) is not None


def _state_home() -> Path:
    base = os.environ.get("XDG_STATE_HOME")
    return Path(base) if base else Path.home() / ".local" / "state"


def store_dir(cwd: Path) -> Path:
    """`<git common dir>/cplat-taint` of the repo around `cwd` (all worktrees share it), else the XDG state directory."""
    here = Path(cwd).absolute()
    for d in (here, *here.parents):
        marker = d / ".git"
        try:
            if marker.is_dir():
                return marker / "cplat-taint"
            if marker.is_file():
                return _common_dir(d, marker) / "cplat-taint"
        except OSError:
            break
    return _state_home() / "sdlc-foundry" / "cplat-taint"


def _common_dir(root: Path, marker: Path) -> Path:
    lines = marker.read_text().strip().splitlines()
    first = lines[0] if lines else ""
    if not first.startswith("gitdir:"):
        raise OSError("not a gitdir file")
    gitdir = (root / first[len("gitdir:"):].strip())
    common = gitdir / "commondir"
    if common.is_file():
        return (gitdir / common.read_text().strip()).resolve()
    return gitdir


# ---------------- records ----------------

def _read(store: Path, session_id: str) -> tuple[str, list[dict]]:
    """("missing" | "ok" | "unreadable", taints)."""
    if not _valid(session_id):
        return "unreadable", []
    path = store / f"{session_id}.json"
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return "missing", []
    except (OSError, ValueError):
        return "unreadable", []
    entries = data.get("taints") if isinstance(data, dict) else None
    if (not isinstance(entries, list)
            or not all(isinstance(e, dict) and isinstance(e.get("pattern"), str) and isinstance(e.get("at"), str) for e in entries)):
        return "unreadable", []
    return "ok", entries


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, path)


def _mtime(store: Path, session_id: str, now: datetime) -> str:
    try:
        return _text(datetime.fromtimestamp((store / f"{session_id}.json").stat().st_mtime))
    except (OSError, ValueError):
        return _text(now)


def clear_command(session_id: str, store: Optional[Path]) -> str:
    """The clear command as a person pastes it into any terminal: the launcher's full path (`cplat` is on the PATH only inside
    a Claude session) and `--repo-dir`, because the record is stored per repo (#1921)."""
    launcher = os.environ.get("CPLAT_LAUNCHER") or "cplat"
    command = f"{shlex.quote(launcher)} taint clear {session_id}"
    if store is not None and store.parent.name == ".git":
        command += f" --repo-dir {shlex.quote(str(store.parent.parent))}"
    return command


def _publish_message(pattern: str, moment: str, session_id: str, store: Optional[Path] = None) -> str:
    return (f"refused: this session read secret material ({pattern}, {moment}); publishing outside this machine is blocked. "
            f"A person clears it with: {clear_command(session_id, store)}")


def decide(event: dict, store: Path, now: datetime) -> Decision:
    """guard, then taint, then publish, against the record of the event's session."""
    import taintrules   # lazily: an import or self-check failure reaches the hook's fail-closed path

    tool = str(event.get("tool_name") or "")
    tool_input = event.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    sid = event.get("session_id")
    sid = sid if isinstance(sid, str) else ""
    if taintrules.guards(tool, tool_input):
        return Decision(False, GUARD_MESSAGE, False, None, None)
    state, entries = _read(store, sid)
    found = taintrules.taints(tool, tool_input)
    # The hook sees a call before the permission rules decide, so it may never run: only the event after the call (`confirm`)
    # marks the session for it, unless this hook refuses it for publishing too (the session is marked then, AC-285.4).
    deferred = event.get("hook_event_name") == "PreToolUse"
    label = taintrules.publishes(tool, tool_input) if (state == "unreadable" or entries or found is not None) else None
    if found is not None and state != "unreadable" and (label is not None or not deferred):
        entries = [*entries, {"at": _text(now), "kind": found.kind, "tool": tool, "pattern": found.pattern}]
        _write(store / f"{sid}.json", {"session_id": sid, "taints": entries})
        state = "ok"
    tainted = state == "unreadable" or bool(entries)
    if label is None or not tainted:
        return Decision(True, None, tainted, found, None)
    if state == "unreadable":
        pattern, moment = UNREADABLE, _mtime(store, sid, now)
    else:
        pattern, moment = entries[0]["pattern"], entries[0]["at"]
    if _valid(sid):
        _write(store / f"{sid}.refused.json", {"session_id": sid, "at": _text(now), "command": label, "pattern": pattern})
    return Decision(False, _publish_message(pattern, moment, sid, store), True, found, label)


def confirm(event: dict, store: Path, now: datetime) -> None:
    """PostToolUse, or PostToolUseFailure for a call that ran and failed (its output is read too): the call marks the session."""
    import taintrules

    tool = str(event.get("tool_name") or "")
    tool_input = event.get("tool_input")
    sid = event.get("session_id")
    if not isinstance(tool_input, dict) or not isinstance(sid, str) or not _valid(sid):
        return
    found = taintrules.taints(tool, tool_input)
    if found is None:
        return
    state, entries = _read(store, sid)
    if state == "unreadable":
        return
    entries = [*entries, {"at": _text(now), "kind": found.kind, "tool": tool, "pattern": found.pattern}]
    _write(store / f"{sid}.json", {"session_id": sid, "taints": entries})


def refusal(repo: Path, session_id: str) -> Optional[dict]:
    """{"at", "command", "pattern"} of the last publish refusal of the session, or None."""
    if not _valid(session_id):
        return None
    try:
        data = json.loads((store_dir(repo) / f"{session_id}.refused.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return {"at": data.get("at"), "command": data.get("command"), "pattern": data.get("pattern")}


# ---------------- the hook ----------------

def _deny(message: str, stop: bool) -> None:
    out: dict[str, Any] = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                   "permissionDecisionReason": message}}
    if stop:
        out["continue"] = False
        out["stopReason"] = message
    sys.stdout.write(json.dumps(out) + "\n")


def _hook_failed(event: Any) -> None:
    """An exception inside the hook: deny only a call that can publish, in a session that has a record."""
    if not isinstance(event, dict):
        return
    tool = str(event.get("tool_name") or "")
    if not (tool in _PUBLISHING_TOOLS or tool.startswith("mcp__")):
        return
    sid = event.get("session_id")
    if _valid(sid):
        try:
            if not (store_dir(Path(str(event.get("cwd") or "."))) / f"{sid}.json").exists():
                return
        except OSError:
            return
    now = clock()
    try:
        store = store_dir(Path(str(event.get("cwd") or ".")))
    except OSError:
        store = None
    _deny(_publish_message(FAILED, _text(now), str(sid), store), os.environ.get("CPLAT_HEADLESS") == "1")


def _hook() -> int:
    event: Any = None
    try:
        event = json.loads(sys.stdin.read())
        store = store_dir(Path(str(event.get("cwd") or ".")))
        if event.get("hook_event_name") in ("PostToolUse", "PostToolUseFailure"):
            confirm(event, store, clock())
            return 0
        decision = decide(event, store, clock())
        if not decision.allow:
            _deny(decision.message or "", decision.publish is not None and os.environ.get("CPLAT_HEADLESS") == "1")
    except Exception:   # noqa: BLE001 - the hook decides on every call; any failure must reach the fail-closed path
        try:
            _hook_failed(event)
        except Exception:   # noqa: BLE001
            pass
    return 0


# ---------------- status and clear ----------------

def _sessions(store: Path) -> list[str]:
    if not store.is_dir():
        return []
    return sorted(p.name[:-5] for p in store.glob("*.json") if not p.name.endswith(".refused.json"))


def _status(store: Path) -> int:
    rows = []
    now = clock()
    for sid in _sessions(store):
        state, entries = _read(store, sid)
        if state == "unreadable" or (state == "ok" and entries):
            if state == "unreadable":
                rows.append((_mtime(store, sid, now), sid, UNREADABLE))
            else:
                rows.append((entries[0]["at"], sid, entries[0]["pattern"]))
    if not rows:
        print("no tainted session")
        return 0
    for moment, sid, pattern in sorted(rows):
        print(f"{sid}  {pattern}  {moment}")
    return 0


def _clear(store: Path, ids: list[str]) -> int:
    count = 0
    for sid in ids:
        if not _valid(sid):
            continue
        removed = False
        for name in (f"{sid}.json", f"{sid}.refused.json"):
            try:
                (store / name).unlink()
                removed = True
            except OSError:
                pass
        count += removed
    print(f"cleared taint of {count} session(s)")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["hook"]:
        return _hook()
    import argparse

    ap = argparse.ArgumentParser(prog="cplat taint", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("status", help="the tainted sessions of the repo")
    p.add_argument("--repo-dir", default=".")
    p = sub.add_parser("clear", help="clear one session or all (a person only)")
    p.add_argument("session", nargs="?")
    p.add_argument("--all", action="store_true")
    p.add_argument("--repo-dir", default=".")
    sub.add_parser("hook", help="the PreToolUse hook")
    args = ap.parse_args(argv)
    if args.cmd == "hook":
        return _hook()
    store = store_dir(Path(args.repo_dir))
    if args.cmd == "status":
        return _status(store)
    if os.environ.get("CLAUDECODE") == "1":
        print(GUARD_MESSAGE, file=sys.stderr)
        return 2
    if args.all == (args.session is not None):
        ap.error("give a session id or --all")
    return _clear(store, _sessions(store) if args.all else [args.session])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
