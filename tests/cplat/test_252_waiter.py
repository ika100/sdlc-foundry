"""Spec 252 acceptance tests: `sysrelease_waiter`, the module that owns a follow-up PR's detached `cplat pr wait --merge`
(design.md, Contract): its start and record (AC-252.1), the state it derives from GitHub, the pid and the log (AC-252.3), the guard
(AC-252.5) and the `cplat next` items (AC-252.4).

Seams: `sysrelease_waiter.spawn`, `.pr_state` and `.alive` (see support252.Waiter); the state and cache directories sit under tmp_path.
"""
import json
import re
from pathlib import Path

import pytest

import dispatch_state
import headless
from support237 import World, mod
from support252 import PID, URL, Waiter, isolate


@pytest.fixture()
def w(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    return World(tmp_path)


def worktree(w) -> Path:
    return w.clones["shop-api"] / ".git" / "cplat-system-release" / "v0.4.0"


def started(w, wt, name="shop-api", url=URL):
    return wt.m.start(w.gitops, w.entry(name), url, worktree(w))


def write_log(tmp_path, text, name="waiter.log") -> str:
    p = tmp_path / name
    p.write_text(text)
    return str(p)


# ---------------- AC-252.1: start and the record ----------------

def test_start_runs_one_detached_pr_wait_merge_in_the_followups_worktree_ac_252_1(w, monkeypatch):  # AC-252.1
    wt = Waiter(monkeypatch)
    rec = started(w, wt)
    assert len(wt.spawned) == 1
    argv, cwd, log = wt.spawned[0]
    assert argv == ["cplat", "pr", "wait", URL, "--merge", "-R", "acme/shop-api"]
    assert cwd == worktree(w)
    assert log.parent == headless.log_dir(w.gitops)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{6}-follow-up-shop-api-v0\.4\.0\.log", log.name)
    assert rec["pid"] == PID and rec["log"] == str(log)


def test_start_records_the_pr_the_pid_and_the_log_per_component_repo_ac_252_1(w, monkeypatch):  # AC-252.1
    wt = Waiter(monkeypatch)
    rec = started(w, wt)
    path = wt.m.record_path("acme/shop-api")
    assert path == dispatch_state.state_root() / "release-follow-up" / "acme__shop-api.json"
    on_disk = json.loads(path.read_text())
    for body in (rec, on_disk, wt.m.load("acme/shop-api")):
        assert body["repo"] == "acme/shop-api" and body["component"] == "shop-api" and body["version"] == "v0.4.0"
        assert body["url"] == URL and body["pid"] == PID and body["log"] == str(wt.spawned[0][2])
        assert body["worktree"] == str(worktree(w)) and body["gitops"] == "acme/shop-gitops" and body["started"]


def test_the_next_start_of_a_component_replaces_its_record_ac_252_1(w, monkeypatch):  # AC-252.1
    wt = Waiter(monkeypatch)
    started(w, wt)
    wt.m.start(w.gitops, w.entry("shop-api", version="v0.5.0"), URL.replace("6", "7"), worktree(w))
    rec = wt.m.load("acme/shop-api")
    assert rec["version"] == "v0.5.0" and rec["url"].endswith("/pull/7")


def test_a_spawn_that_fails_propagates_and_leaves_no_record_ac_252_1(w, monkeypatch):  # AC-252.1
    wt = Waiter(monkeypatch)
    wt.fail = OSError("no such launcher")
    with pytest.raises(OSError):
        started(w, wt)
    assert wt.m.load("acme/shop-api") is None


def test_load_is_none_for_a_missing_or_unreadable_record_ac_252_1(w, monkeypatch):  # AC-252.1
    m = mod("sysrelease_waiter")
    assert m.load("acme/never-released") is None
    p = m.record_path("acme/broken")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{not json")
    assert m.load("acme/broken") is None


# ---------------- AC-252.3: the state is read from GitHub, the pid and the log ----------------

def test_merged_on_github_is_merged_even_while_the_waiter_lives_ac_252_3(w, monkeypatch):  # AC-252.3
    wt = Waiter(monkeypatch)
    wt.states[URL] = "merged"
    wt.live.add(PID)
    assert wt.m.status(URL, PID, None)["state"] == "merged"
    assert wt.asked == [URL]                      # exactly one lookup per call


def test_an_open_pr_with_a_live_waiter_is_merging_ac_252_3(w, monkeypatch):  # AC-252.3
    wt = Waiter(monkeypatch)
    wt.live.add(PID)
    assert wt.m.status(URL, PID, None)["state"] == "merging"
    assert wt.asked == [URL]


def test_an_unreadable_pr_with_a_live_waiter_is_still_merging_ac_252_3(w, monkeypatch):  # AC-252.3
    wt = Waiter(monkeypatch, default_state=None)
    wt.live.add(PID)
    assert wt.m.status(URL, PID, None)["state"] == "merging"


@pytest.mark.parametrize("github", ["open", "closed"])
def test_a_dead_waiter_without_a_merge_is_not_merged_with_its_last_result_ac_252_3(w, monkeypatch, tmp_path, github):  # AC-252.3
    wt = Waiter(monkeypatch, default_state=github)
    log = write_log(tmp_path, "waiting for checks\nRED: ci failed on lint\nsome trailing note\n")
    st = wt.m.status(URL, PID, log)
    assert st == {"state": "not-merged", "reason": "RED: ci failed on lint"}


def test_a_dead_waiter_whose_pr_cannot_be_read_is_unknown_ac_252_3(w, monkeypatch):  # AC-252.3
    wt = Waiter(monkeypatch, default_state=None)
    assert wt.m.status(URL, PID, None)["state"] == "unknown"


def test_a_missing_pid_counts_as_a_dead_waiter_ac_252_3(w, monkeypatch):  # AC-252.3
    wt = Waiter(monkeypatch)
    assert wt.m.status(URL, None, None)["state"] == "not-merged"


def test_the_last_result_is_the_last_status_line_else_the_last_line_else_a_fixed_text_ac_252_3(w, tmp_path):  # AC-252.3
    m = mod("sysrelease_waiter")
    assert m.last_result(write_log(tmp_path, "x\nNOT RUN: no checks\nERROR: boom\nplain tail\n\n")) == "ERROR: boom"
    assert m.last_result(write_log(tmp_path, "first\nthe last non-empty line\n\n", "b.log")) == "the last non-empty line"
    assert m.last_result(write_log(tmp_path, "\n\n", "c.log")) == m.NO_RESULT
    assert m.last_result(str(tmp_path / "missing.log")) == m.NO_RESULT
    assert m.last_result(None) == m.NO_RESULT
    assert len(m.last_result(write_log(tmp_path, "ERROR: " + "x" * 500, "d.log"))) <= 200


# ---------------- AC-252.5: the open-follow-up guard ----------------

def test_open_follow_up_is_the_record_while_the_pr_is_open_ac_252_5(w, monkeypatch):  # AC-252.5
    wt = Waiter(monkeypatch)
    started(w, wt)
    rec = wt.m.open_follow_up("acme/shop-api")
    assert rec and rec["url"] == URL and rec["version"] == "v0.4.0"


@pytest.mark.parametrize("github", ["merged", "closed"])
def test_open_follow_up_is_none_once_the_pr_is_merged_or_closed_ac_252_5(w, monkeypatch, github):  # AC-252.5
    wt = Waiter(monkeypatch)
    started(w, wt)
    wt.states[URL] = github
    assert wt.m.open_follow_up("acme/shop-api") is None


def test_open_follow_up_without_a_record_is_none_ac_252_5(w, monkeypatch):  # AC-252.5
    wt = Waiter(monkeypatch)
    assert wt.m.open_follow_up("acme/shop-api") is None


def test_open_follow_up_trusts_a_live_waiter_when_github_cannot_be_read_ac_252_5(w, monkeypatch):  # AC-252.5
    wt = Waiter(monkeypatch)
    rec = started(w, wt)
    wt.default_state = None
    assert wt.m.open_follow_up("acme/shop-api") is None
    wt.live.add(rec["pid"])
    assert wt.m.open_follow_up("acme/shop-api")


# ---------------- AC-252.4: the cplat next items ----------------

def test_next_items_names_a_follow_up_that_ended_without_a_merge_ac_252_4(w, monkeypatch, tmp_path):  # AC-252.4
    wt = Waiter(monkeypatch)
    rec = started(w, wt)
    Path(rec["log"]).parent.mkdir(parents=True, exist_ok=True)
    Path(rec["log"]).write_text("RED: check lint failed\n")
    items = wt.m.next_items("acme/shop-api")
    assert len(items) == 1
    item = items[0]
    assert item["id"] == "follow-up:acme/shop-api:v0.4.0"
    assert item["kind"] == "follow-up" and item["group"] == "stopped" and item["stage"] == "Release"
    assert item["what"] == f"release follow-up {URL}" and item["reason"] == "not merged: RED: check lint failed"
    assert item["command"] == f"cplat pr wait {URL} --merge -R acme/shop-api"
    assert item["cwd_repo"] == "acme/shop-api"
    assert item["object"]["url"] == URL and item["object"]["version"] == "v0.4.0"


def test_next_items_is_the_same_from_the_gitops_repo_and_the_component_repo_ac_252_4(w, monkeypatch):  # AC-252.4
    wt = Waiter(monkeypatch)
    started(w, wt)
    started(w, wt, name="shop-worker", url=URL.replace("shop-api", "shop-worker"))
    assert [i["id"] for i in wt.m.next_items("acme/shop-api")] == ["follow-up:acme/shop-api:v0.4.0"]
    assert sorted(i["id"] for i in wt.m.next_items("acme/shop-gitops")) == [
        "follow-up:acme/shop-api:v0.4.0", "follow-up:acme/shop-worker:v0.4.0"]
    assert wt.m.next_items("acme/elsewhere") == []


@pytest.mark.parametrize("github,alive", [("merged", False), ("merged", True), ("open", True), (None, False)])
def test_next_items_shows_nothing_for_a_merged_merging_or_unknown_follow_up_ac_252_4(w, monkeypatch, github, alive):  # AC-252.4
    wt = Waiter(monkeypatch)
    rec = started(w, wt)
    wt.default_state = github
    if alive:
        wt.live.add(rec["pid"])
    assert wt.m.next_items("acme/shop-api") == []
