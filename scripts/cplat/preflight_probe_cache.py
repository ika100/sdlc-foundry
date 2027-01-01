"""The per-clone record of the subagent probe: its inputs key, lock and reservation (spec 297, AC-297.6).

One probe session per clone in 60 minutes; a passed or failed answer is reused while the inputs are unchanged.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

CACHE_MINUTES = 60
POLL_S = 5
WAIT_S = 330

sleep = time.sleep          # the tests replace it


@dataclass
class Record:
    state: str                  # "running" | "passed" | "failed"
    at: dt.datetime             # UTC start of that probe
    inputs: str                 # sha256 of the inputs
    detail: str | None          # the failure detail for "failed"
    pid: int


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha(path: Path | None) -> str | None:
    try:
        return _sha(Path(path).read_bytes()) if path else None
    except OSError:
        return None


def clone_key(repo: Path) -> str:
    common = _git(repo, "rev-parse", "--git-common-dir")
    path = Path(common) if common else Path(repo) / ".git"
    if not path.is_absolute():
        path = Path(repo) / path
    return _sha(str(path.resolve()).encode())


def inputs_key(repo: Path, probes: list, flags: dict) -> str:
    import preflight
    data = {
        "head": _git(repo, "rev-parse", "HEAD"),
        "layers": [_file_sha(p) for _, p in preflight.layers(repo)],
        "probes": [[p.role, p.type, str(p.definition), _file_sha(p.definition)] for p in probes],
        "flags": flags,
        "commands": [p.commands for p in probes],
    }
    return _sha(json.dumps(data, sort_keys=True, default=str).encode())


def _base() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "sdlc-foundry" / "preflight"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class _Store:
    """The record file under its lock; the lock is held only inside the `with`."""

    def __enter__(self) -> "_Store":
        base = _base()
        base.mkdir(parents=True, exist_ok=True)
        self.path = base / "probe.json"
        self._lock = open(base / "probe.json.lock", "a+")
        fcntl.flock(self._lock, fcntl.LOCK_EX)
        self.data = self._read()
        return self

    def __exit__(self, *exc: object) -> None:
        fcntl.flock(self._lock, fcntl.LOCK_UN)
        self._lock.close()

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, clone: str) -> Record | None:
        raw = self.data.get(clone)
        try:
            return Record(state=raw["state"], at=dt.datetime.fromisoformat(raw["at"]), inputs=raw["inputs"],
                          detail=raw.get("detail"), pid=int(raw.get("pid") or 0))
        except (KeyError, TypeError, ValueError):
            return None

    def put(self, clone: str, record: Record | None) -> None:
        if record is None:
            self.data.pop(clone, None)
        else:
            self.data[clone] = {"state": record.state, "at": record.at.isoformat(), "inputs": record.inputs,
                                "detail": record.detail, "pid": record.pid}
        cutoff = _now() - dt.timedelta(minutes=CACHE_MINUTES)
        for key in list(self.data):
            rec = self.get(key)
            if rec is None or rec.at < cutoff:
                del self.data[key]
        tmp = self.path.with_name(f"probe.json.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(self.data, sort_keys=True))
        os.replace(tmp, self.path)


def _fresh(record: Record | None) -> bool:
    if record is None:
        return False
    at = record.at if record.at.tzinfo else record.at.replace(tzinfo=dt.timezone.utc)
    return _now() - at < dt.timedelta(minutes=CACHE_MINUTES)


def reserve(clone: str, inputs: str) -> Record | None:
    with _Store() as store:
        rec = store.get(clone)
        if rec is not None and rec.state == "running" and not _alive(rec.pid):
            rec = None
        if _fresh(rec) and rec.state != "running":
            if rec.inputs != inputs:
                store.put(clone, None)      # answered for other inputs: handed over once, then gone (the tests require it)
            return rec
        if not _fresh(rec):
            store.put(clone, Record("running", _now(), inputs, None, os.getpid()))
            return None
    waited = 0
    while waited < WAIT_S:
        sleep(POLL_S)
        waited += POLL_S
        with _Store() as store:
            rec = store.get(clone)
        if rec is None or (rec.state == "running" and not _alive(rec.pid)):
            break
        if _fresh(rec) and rec.state != "running":
            return rec
    with _Store() as store:                 # decide on what is there: an answer is returned, anything else is taken over
        rec = store.get(clone)
        if _fresh(rec) and rec.state != "running":
            return rec
        store.put(clone, Record("running", _now(), inputs, None, os.getpid()))
        return None


def settle(clone: str, record: Record | None) -> None:
    with _Store() as store:
        if record is None:
            current = store.get(clone)
            if current is not None and current.state == "running" and current.pid == os.getpid():
                store.put(clone, None)
            return
        store.put(clone, record)
