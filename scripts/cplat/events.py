"""The local event list (spec 282): one append-only file per machine, `<state root>/events/events.jsonl`.

Line 1 is a header with the list id, every further line one event. Writers serialise on `events.lock` (`fcntl.flock`), number an
event as the last line's `seq` + 1 and append one complete line with one `os.write`; they prune at most once an hour. Readers take no
lock and read whole lines only. `emit` never raises: a write that fails is one `note: event not written: <cause>` line on stderr.

Imports only the standard library, `core` and `dispatch_state`: `runs` imports this module and must not be imported back.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import sys
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import dispatch_state

SCHEMA = 1
KEEP_DAYS = 30
POLL = 2.0                                   # seconds between two looks of a follow (AC-282.1: within 5 s); seam
PRUNE_EVERY = timedelta(hours=1)
KINDS = ("run-ended", "drained", "pr-merged", "release-finished", "benchmark-finished")
OUTCOMES = {
    "run-ended": ("done", "escalated", "failed", "abandoned",
                  "ready-to-land", "unfinished", "usage-limit", "lost"),
    "drained": ("done",),
    "pr-merged": ("merged",),
    "release-finished": ("done", "failed"),
    "benchmark-finished": ("done", "failed"),
}
_POSITION = re.compile(r"^([0-9a-f]{32}):(\d+)$")
_STAMP = "%Y-%m-%dT%H:%M:%SZ"
_ORDER = ("schema", "kind", "position", "list", "seq", "at", "repo", "ref", "run_kind", "outcome")


def utcnow() -> datetime:                    # seam
    return datetime.now(timezone.utc)


def _stamp(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime(_STAMP)


def _parse_stamp(text: object) -> datetime | None:
    try:
        return datetime.strptime(str(text), _STAMP).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def path() -> Path:
    return dispatch_state.state_root() / "events" / "events.jsonl"


def _lock_path() -> Path:
    return path().parent / "events.lock"


def parse_position(text: str) -> tuple[str, int]:
    m = _POSITION.match(text or "")
    if not m:
        raise ValueError(f"malformed position {text}")
    return m.group(1), int(m.group(2))


def position(list_id: str, seq: int) -> str:
    return f"{list_id}:{seq}"


# ---------------- reading ----------------

def _header_of(line: bytes) -> dict | None:
    try:
        head = json.loads(line)
    except ValueError:
        return None
    if (isinstance(head, dict) and isinstance(head.get("list"), str) and re.fullmatch(r"[0-9a-f]{32}", head["list"])
            and isinstance(head.get("pruned_through"), int) and not isinstance(head["pruned_through"], bool)):
        return head
    return None


def _complete_lines(data: bytes) -> list[bytes]:
    """The lines that have their newline; a trailing partial line is not there yet."""
    end = data.rfind(b"\n")
    return data[:end].split(b"\n") if end >= 0 else []


def _read() -> tuple[dict, list[dict], int] | None:
    """(header, events, inode) of the file as it is, or None when it is missing or its header does not parse."""
    try:
        with open(path(), "rb") as fh:
            inode = os.fstat(fh.fileno()).st_ino
            data = fh.read()
    except FileNotFoundError:
        return None
    lines = _complete_lines(data)
    head = _header_of(lines[0]) if lines else None
    if head is None:
        return None
    found: list[dict] = []
    for raw in lines[1:]:
        try:
            ev = json.loads(raw)
        except ValueError:
            continue
        if isinstance(ev, dict) and isinstance(ev.get("seq"), int):
            found.append(ev)
    return head, found, inode


def snapshot() -> tuple[str, int, int, int]:
    """(list_id, newest, pruned_through, inode); creates the list when it is missing or broken (may raise OSError)."""
    got = _read()
    if got is None:
        with _locked():
            _open_list()
        got = _read()
        if got is None:
            raise OSError("the event list cannot be read")
    head, found, inode = got
    newest = max([head["pruned_through"], *(e["seq"] for e in found)])
    return head["list"], newest, head["pruned_through"], inode


def iter_after(seq: int) -> list[dict]:
    """Every retained event with a number above `seq`, in number order, each with its `position`."""
    got = _read()
    if got is None:
        return []
    head, found, _ = got
    out = []
    for ev in sorted(found, key=lambda e: e["seq"]):
        if ev["seq"] > seq:
            full = {**ev, "position": position(head["list"], ev["seq"])}
            out.append({k: full.get(k) for k in _ORDER})
    return out


def start(after: str | None, follow: bool) -> tuple[dict, int]:
    """Steps 2-3 of the `cplat events` flow: the first control line (`start` or `gap`) and the number to read after.

    Raises ValueError for a malformed `after`, OSError when the list cannot be opened."""
    want = parse_position(after) if after is not None else None
    list_id, newest, pruned, _ = snapshot()
    if want is None:
        base = newest if follow else pruned
        return {"schema": SCHEMA, "kind": "start", "position": position(list_id, base)}, base
    wl, ws = want
    reason = "replaced" if wl != list_id or ws > newest else "expired" if ws < pruned else None
    if reason:
        return {"schema": SCHEMA, "kind": "gap", "position": position(list_id, pruned), "reason": reason}, pruned
    return {"schema": SCHEMA, "kind": "start", "position": position(list_id, ws)}, ws


# ---------------- writing ----------------

@contextlib.contextmanager
def _locked() -> Iterator[None]:
    _lock_path().parent.mkdir(parents=True, exist_ok=True)
    with open(_lock_path(), "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _header(pruned_through: int = 0, pruned_at: str | None = None, list_id: str | None = None, created: str | None = None) -> dict:
    return {"schema": SCHEMA, "list": list_id or uuid.uuid4().hex, "created": created or _stamp(utcnow()),
            "pruned_through": pruned_through, "pruned_at": pruned_at}


def _open_list() -> None:
    """Under the lock: a missing list gets a header, a list whose header does not parse is moved aside and replaced."""
    p = path()
    if p.exists():
        try:
            first = p.read_bytes().split(b"\n", 1)
        except OSError:
            first = [b""]
        if len(first) == 2 and _header_of(first[0]) is not None:
            return
        os.replace(p, p.with_name(f"{p.name}.broken-{utcnow().strftime('%Y%m%dT%H%M%SZ')}"))
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, (json.dumps(_header()) + "\n").encode())
    finally:
        os.close(fd)


def _last_seq(fd_path: Path, fallback: int) -> int:
    """The `seq` of the last complete event line, reading the tail backwards; `fallback` when no event is retained."""
    with open(fd_path, "rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        chunk = 8192
        while True:
            start_at = max(0, size - chunk)
            fh.seek(start_at)
            lines = _complete_lines(fh.read(size - start_at))
            usable = lines[1:]               # the first line is the header, or cut by the chunk border
            for raw in reversed(usable):
                try:
                    ev = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(ev, dict) and isinstance(ev.get("seq"), int):
                    return ev["seq"]
            if start_at == 0:
                return fallback
            chunk *= 4


def _trim_partial(fd: int) -> None:
    """A writer that died mid-line left no newline: cut the file back to its last complete line."""
    size = os.fstat(fd).st_size
    if size == 0:
        return
    data = os.pread(fd, size, 0)
    if not data.endswith(b"\n"):
        os.ftruncate(fd, data.rfind(b"\n") + 1)


def _maybe_prune() -> None:
    got = _read()
    if got is None:
        return
    head, found, _ = got
    now = utcnow()
    last = _parse_stamp(head.get("pruned_at"))
    if last is not None and now - last < PRUNE_EVERY:
        return
    cutoff = now - timedelta(days=KEEP_DAYS)
    dropped = head["pruned_through"]
    for ev in found:
        at = _parse_stamp(ev.get("at"))
        if at is not None and at < cutoff:
            dropped = max(dropped, ev["seq"])
    keep = [e for e in found if e["seq"] > dropped]
    head = {**head, "pruned_through": dropped, "pruned_at": _stamp(now)}
    tmp = path().with_name(f"events.jsonl.tmp-{os.getpid()}")
    try:
        tmp.write_text("".join(json.dumps(x) + "\n" for x in [head, *keep]))
        os.replace(tmp, path())
    finally:
        tmp.unlink(missing_ok=True)


def emit(kind: str, *, repo: str | None, ref: str | None, outcome: str, run_kind: str | None = None) -> int | None:
    """Write one event; the number written, or None after one note on stderr. Never raises, never prints on stdout."""
    try:
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind}")
        if outcome not in OUTCOMES[kind]:
            raise ValueError(f"unknown outcome {outcome} for {kind}")
        with _locked():
            _open_list()
            got = _read()
            if got is None:
                raise OSError("the event list cannot be read")
            head = got[0]
            fd = os.open(path(), os.O_RDWR | os.O_APPEND)
            try:
                _trim_partial(fd)
                seq = _last_seq(path(), head["pruned_through"]) + 1
                event = {"schema": SCHEMA, "kind": kind, "list": head["list"], "seq": seq, "at": _stamp(utcnow()),
                         "repo": repo, "ref": None if ref is None else str(ref), "run_kind": run_kind, "outcome": outcome}
                os.write(fd, (json.dumps(event) + "\n").encode())
            finally:
                os.close(fd)
            try:
                _maybe_prune()
            except Exception:                # a failed prune is not a failed write
                pass
        return seq
    except Exception as e:
        text = (str(e).splitlines() or [""])[0]
        print(f"note: event not written: {type(e).__name__}: {text}", file=sys.stderr)
        return None


def merged(repo_dir: Path, pr: str) -> None:
    """`pr-merged` for a pull request (URL or number) of `repo_dir`; never raises."""
    try:
        text = str(pr)
        m = re.search(r"/pull/(\d+)", text) or re.search(r"(\d+)", text)
        if not m:
            raise ValueError(f"no pull request number in {text}")
        if "/pull/" in text:
            import merge_lock
            slug = merge_lock.slug_of(repo_dir, text)
        else:
            slug = dispatch_state.slug_of(repo_dir)
        emit("pr-merged", repo=slug, ref=m.group(1), outcome="merged")
    except Exception as e:
        text = (str(e).splitlines() or [""])[0]
        print(f"note: event not written: {type(e).__name__}: {text}", file=sys.stderr)
