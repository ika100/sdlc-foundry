"""Unit tests of `spec_land_join` (spec 254) with scripted `spec_land_bg` and git: no repository, no GitHub, no waiting."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import land_merge
import ship
import spec_land_bg as bg
import spec_land_join as j

ROOT = Path("/nowhere")
SPEC = "007-price-alerts"
URL = "https://github.com/acme/shop/pull/41"
REC = {"spec": SPEC, "url": URL, "branch": f"feature/{SPEC}", "head": "abcdef1234", "log": "/tmp/x.log"}


class World:
    def __init__(self, monkeypatch, statuses, *, remote=(1,), blobs=("b1", "b1"), dirty=""):
        self.statuses = list(statuses)
        self.remote = list(remote)          # exit codes of ls-remote, the last one repeats
        self.blobs = list(blobs)
        self.dirty = dirty
        self.merged: list[tuple] = []
        self.cleared = False
        self.sleeps: list[float] = []
        monkeypatch.setattr(bg, "load", lambda root, sid: dict(REC))
        monkeypatch.setattr(bg, "status", self.status)
        monkeypatch.setattr(bg, "clear", lambda root, sid: setattr(self, "cleared", True))
        monkeypatch.setattr(ship, "run", self.run)
        monkeypatch.setattr(land_merge, "merge_base_into", self.merge)

    def status(self, root, sid):
        s = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        return {"state": s[0], "reason": s[1] if len(s) > 1 else None, "url": URL}

    def run(self, cmd, cwd=None, check=True, **kw):
        out, code = "", 0
        if cmd[1] == "ls-remote":
            code = self.remote.pop(0) if len(self.remote) > 1 else self.remote[0]
        elif cmd[1] == "rev-parse":
            out = self.blobs.pop(0)
        elif cmd[1] == "status":
            out = self.dirty
        return subprocess.CompletedProcess(cmd, code, out, "")

    def merge(self, repo, base, run, *, label, keep_ours=()):
        self.merged.append((base, label, keep_ours))
        return ["merged"]

    def join(self, **kw):
        return j.join(ROOT, SPEC, timeout=kw.pop("timeout", 1), poll=0.5, cleanup_wait=kw.pop("cleanup_wait", 0),
                      sleep=self.sleeps.append)


def test_join_waits_while_landing_then_merges(monkeypatch):
    w = World(monkeypatch, [("landing",), ("landing",), ("merged",)])
    lines = w.join(timeout=10)
    assert lines[0] == f"waiting for spec PR {URL} to land (log /tmp/x.log)" and w.sleeps == [0.5, 0.5]
    assert w.merged


def test_not_merged_stops_without_merge_and_keeps_the_record(monkeypatch):
    w = World(monkeypatch, [("not-merged", "RED: 1 of 3")])
    with pytest.raises(j.NotLanded) as e:
        w.join()
    assert e.value.reason == f"spec PR {URL} did not land: RED: 1 of 3"
    assert not w.merged and not w.cleared


def test_a_kept_remote_branch_stops(monkeypatch):
    w = World(monkeypatch, [("merged",)], remote=(0,))
    with pytest.raises(j.BranchKept) as e:
        w.join(cleanup_wait=0)
    assert e.value.reason == f"spec PR {URL} merged, but origin still has feature/{SPEC} after 60 s" and not w.merged


def test_a_differing_spec_blob_stops(monkeypatch):
    w = World(monkeypatch, [("merged",)], blobs=("b2", "b1"))
    with pytest.raises(j.SpecDiffers) as e:
        w.join()
    assert e.value.reason == f"spec {SPEC} on origin/main differs from the approved spec abcdef1" and not w.merged


def test_success_merges_keeping_the_spec_folder_and_deletes_the_record(monkeypatch):
    w = World(monkeypatch, [("merged",)])
    lines = w.join()
    assert w.merged == [("origin/main", f"feature/{SPEC}", (f"docs/specs/{SPEC}/",))] and w.cleared
    assert lines == [f"spec PR {URL} landed; merged origin/main into feature/{SPEC}", "merged"]


def test_uncommitted_changes_stop(monkeypatch):
    w = World(monkeypatch, [("merged",)], dirty=" M a.py")
    with pytest.raises(j.Stopped, match="uncommitted changes"):
        w.join()
    assert not w.merged


def test_an_unresolvable_conflict_is_a_stop(monkeypatch):
    w = World(monkeypatch, [("merged",)])

    def boom(*a, **k):
        raise land_merge.Unresolvable("conflict in f.txt")
    monkeypatch.setattr(land_merge, "merge_base_into", boom)
    with pytest.raises(j.Stopped) as e:
        w.join()
    assert e.value.reason == "conflict in f.txt" and not w.cleared


def test_guard_raises_on_a_changed_spec(monkeypatch):
    reason = bg.CHANGED.format(id=SPEC)
    monkeypatch.setattr(bg, "load", lambda root, sid: {**REC, "stopped": {"reason": reason}})
    with pytest.raises(j.SpecChanged) as e:
        j.guard(ROOT, SPEC)
    assert e.value.reason == reason


def test_guard_is_silent_without_a_stop(monkeypatch):
    monkeypatch.setattr(bg, "load", lambda root, sid: dict(REC))
    assert j.guard(ROOT, SPEC) is None
