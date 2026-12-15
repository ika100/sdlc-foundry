"""Spec 254: shared seams of the acceptance tests (not a test module).

`spec_land_bg` and `spec_land_join` do not exist yet, so a test imports them through `mod(...)` inside its body: a missing module
fails that test with a message that names it. `spec_land_bg` has four seams, looked up on the module at call time: `spawn`,
`alive`, `pr_state` and `kill`. `Bg` replaces all four, so that no test starts a process or calls `gh`.
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path

import spec
from support237 import mod

SPEC_ID = "007-price-alerts"
BRANCH = f"feature/{SPEC_ID}"
URL = "https://github.com/acme/shop-api/pull/41"
PID = 51234


def isolate(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


class Bg:
    """The four seams of `spec_land_bg`, scripted by the test.

    `states` maps a PR url to "merged" | "open" | "closed" | None (default `default_state`); `live` is the set of pids that are alive."""

    def __init__(self, monkeypatch, default_state: str | None = "open"):
        self.m = mod("spec_land_bg")
        self.spawned: list[tuple[list[str], Path, Path]] = []
        self.asked: list[str] = []
        self.killed: list[int] = []
        self.states: dict[str, str | None] = {}
        self.default_state = default_state
        self.live: set[int] = set()
        self.next_pid = PID
        self.fail: OSError | None = None
        monkeypatch.setattr(self.m, "spawn", self.spawn)
        monkeypatch.setattr(self.m, "pr_state", self.pr_state)
        monkeypatch.setattr(self.m, "alive", lambda pid: pid in self.live)
        monkeypatch.setattr(self.m, "kill", self.kill)

    def spawn(self, argv, cwd, log):
        if self.fail:
            raise self.fail
        self.spawned.append((list(argv), Path(cwd), Path(log)))
        pid = self.next_pid
        self.next_pid += 1
        self.live.add(pid)
        return pid

    def pr_state(self, url):
        self.asked.append(url)
        return self.states.get(url, self.default_state)

    def kill(self, pid):
        self.killed.append(pid)
        self.live.discard(pid)


def started(root: Path, bg: Bg, spec_id: str = SPEC_ID, url: str = URL) -> dict:
    """Start the background land of `spec_id` as `cplat spec land --detach` does after its push."""
    s = spec.read(root / "docs" / "specs" / spec_id)
    return bg.m.start(root, s, {"pr": int(url.rsplit("/", 1)[1]), "url": url})


def write_log(tmp_path: Path, text: str, name: str = "land.log") -> str:
    p = tmp_path / name
    p.write_text(text)
    return str(p)


def stop_record(root: Path, spec_id: str, reason: str) -> None:
    """What a stop leaves in the record, written by hand so that a test does not depend on `stop`."""
    mod("spec_land_bg")
    path = Path(subprocess.run(["git", "rev-parse", "--git-dir"], cwd=root, capture_output=True, text=True, check=True).stdout.strip())
    path = (path if path.is_absolute() else root / path) / "cplat-spec-land" / f"{spec_id}.json"
    rec = json.loads(path.read_text())
    rec["stopped"] = {"at": dt.datetime.now().isoformat(timespec="seconds"), "reason": reason}
    path.write_text(json.dumps(rec))
