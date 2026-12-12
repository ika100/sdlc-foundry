"""Spec 252: shared seams of the acceptance tests (not a test module).

`sysrelease_waiter` (new in spec 252) has three seams, looked up on the module at call time: `spawn`, `pr_state` and `alive`.
`Waiter` replaces all three, so that no test starts a process or calls `gh`, and `isolate` moves the user's state and cache
directories under `tmp_path`, because the record files and the waiter logs live there.
"""
from __future__ import annotations

from pathlib import Path

from support237 import mod

URL = "https://github.com/acme/shop-api/pull/6"
PID = 51234


def isolate(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


class Waiter:
    """The three seams of `sysrelease_waiter`, scripted by the test.

    `states` maps a PR url to "merged" | "open" | "closed" | None (default `default_state`); `live` is the set of pids that are alive."""

    def __init__(self, monkeypatch, default_state: str | None = "open"):
        self.m = mod("sysrelease_waiter")
        self.spawned: list[tuple[list[str], Path, Path]] = []
        self.asked: list[str] = []
        self.states: dict[str, str | None] = {}
        self.default_state = default_state
        self.live: set[int] = set()
        self.next_pid = PID
        self.fail: OSError | None = None
        monkeypatch.setattr(self.m, "spawn", self.spawn)
        monkeypatch.setattr(self.m, "pr_state", self.pr_state)
        monkeypatch.setattr(self.m, "alive", lambda pid: pid in self.live)

    def spawn(self, argv, cwd, log):
        if self.fail:
            raise self.fail
        self.spawned.append((list(argv), Path(cwd), Path(log)))
        pid = self.next_pid
        self.next_pid += 1
        return pid

    def pr_state(self, url):
        self.asked.append(url)
        return self.states.get(url, self.default_state)
