"""Spec 254 acceptance tests: `spec_land_bg`, the module that owns the background land of a spec PR (design.md, Contract): its start
and record (AC-254.2), the state it derives from GitHub, the pid and the log (AC-254.7), the stop and the pre-merge check (AC-254.8)
and the `cplat next` items (AC-254.7).

Seams: `spec_land_bg.spawn`, `.alive`, `.pr_state` and `.kill` (see support254.Bg); the cache directory sits under tmp_path.
"""
import json
import re

import pytest

import core
import headless
import spec
from support237 import mod
from support254 import BRANCH, PID, SPEC_ID, URL, Bg, git, isolate, started, write_log
from test_spec import make


@pytest.fixture()
def root(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(spec, "repo_shape", lambda r: None)
    for var, value in (("GIT_AUTHOR_NAME", "T"), ("GIT_AUTHOR_EMAIL", "t@example.test"),
                       ("GIT_COMMITTER_NAME", "T"), ("GIT_COMMITTER_EMAIL", "t@example.test")):
        monkeypatch.setenv(var, value)
    r = tmp_path / "shop-api"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "remote", "add", "origin", "https://github.com/acme/shop-api.git")
    make(r, status="approved")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "init")
    git(r, "checkout", "-q", "-b", BRANCH)
    return r


def record_file(root):
    return core.git_dir(root) / "cplat-spec-land" / f"{SPEC_ID}.json"


# ---------------- AC-254.2: start and the record ----------------

def test_start_runs_one_detached_background_land_of_the_spec_ac_254_2(root, monkeypatch):  # AC-254.2
    bg = Bg(monkeypatch)
    rec = started(root, bg)
    assert len(bg.spawned) == 1
    argv, cwd, log = bg.spawned[0]
    assert argv == ["cplat", "spec", "land", SPEC_ID, "--background"]
    assert cwd == root
    assert log.parent == headless.log_dir(root)
    assert re.fullmatch(rf"\d{{4}}-\d{{2}}-\d{{2}}_\d{{6}}-spec-land-{SPEC_ID}\.log", log.name)
    assert rec["pid"] == PID and rec["log"] == str(log)


def test_start_records_pr_head_hash_pid_and_log_in_the_git_dir_ac_254_2(root, monkeypatch):  # AC-254.2
    bg = Bg(monkeypatch)
    rec = started(root, bg)
    on_disk = json.loads(record_file(root).read_text())
    s = spec.read(root / "docs" / "specs" / SPEC_ID)
    for body in (rec, on_disk, bg.m.load(root, SPEC_ID)):
        assert body["spec"] == SPEC_ID and body["pr"] == 41 and body["url"] == URL and body["branch"] == BRANCH
        assert body["head"] == git(root, "rev-parse", "HEAD") and body["ac_hash"] == s.ac_hash()
        assert body["pid"] == PID and body["log"] and body["started"]
        assert "stopped" not in body


def test_a_spawn_that_fails_leaves_no_record_ac_254_2(root, monkeypatch):  # AC-254.2
    bg = Bg(monkeypatch)
    bg.fail = OSError("no cplat on PATH")
    with pytest.raises(OSError):
        started(root, bg)
    assert bg.m.load(root, SPEC_ID) is None and not record_file(root).exists()


def test_load_of_a_missing_or_unreadable_record_is_none_ac_254_2(root, monkeypatch):  # AC-254.2
    bg = Bg(monkeypatch)
    assert bg.m.load(root, SPEC_ID) is None
    record_file(root).parent.mkdir(parents=True)
    record_file(root).write_text("{not json")
    assert bg.m.load(root, SPEC_ID) is None


def test_clear_deletes_the_record_and_a_missing_one_is_fine_ac_254_8(root, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(root, bg)
    bg.m.clear(root, SPEC_ID)
    assert bg.m.load(root, SPEC_ID) is None
    bg.m.clear(root, SPEC_ID)


@pytest.mark.parametrize("value,on", [("", True), ("1", True), (" 0 ", False), ("0", False)])
def test_the_overlap_switch_is_off_only_for_zero_ac_254_12(monkeypatch, value, on):  # AC-254.12
    m = mod("spec_land_bg")
    assert m.SWITCH == "CPLAT_SPEC_LAND_OVERLAP"
    monkeypatch.setenv(m.SWITCH, value)
    assert m.overlap_on() is on
    monkeypatch.delenv(m.SWITCH)
    assert m.overlap_on() is True


# ---------------- AC-254.7: the state from GitHub, the pid and the log ----------------

def test_status_without_a_record_is_none_ac_254_7(root, monkeypatch):  # AC-254.7
    bg = Bg(monkeypatch)
    assert bg.m.status(root, SPEC_ID)["state"] == "none" and bg.asked == []


def test_status_is_merged_when_github_says_so_even_with_a_live_process_ac_254_7(root, monkeypatch):  # AC-254.7
    bg = Bg(monkeypatch)
    started(root, bg)
    bg.states[URL] = "merged"
    st = bg.m.status(root, SPEC_ID)
    assert st["state"] == "merged" and st["url"] == URL and bg.asked == [URL]


def test_status_is_landing_while_the_process_lives_ac_254_7(root, monkeypatch):  # AC-254.7
    bg = Bg(monkeypatch)
    started(root, bg)
    assert bg.m.status(root, SPEC_ID)["state"] == "landing" and len(bg.asked) == 1


@pytest.mark.parametrize("github", ["open", "closed"])
def test_a_dead_process_without_a_merge_is_not_merged_with_the_last_result_ac_254_7(root, monkeypatch, tmp_path, github):  # AC-254.7
    bg = Bg(monkeypatch, default_state=github)
    rec = started(root, bg)
    bg.live.clear()
    log = write_log(tmp_path, "waiting for checks\nRED: 1 of 3 check(s) failed on x\nsome trailing note\n")
    path = record_file(root)
    path.write_text(json.dumps({**rec, "log": log}))
    st = bg.m.status(root, SPEC_ID)
    assert st["state"] == "not-merged" and st["reason"] == "RED: 1 of 3 check(s) failed on x" and len(bg.asked) == 1


def test_a_dead_process_and_an_unreadable_pr_is_unknown_ac_254_7(root, monkeypatch):  # AC-254.7
    bg = Bg(monkeypatch, default_state=None)
    started(root, bg)
    bg.live.clear()
    assert bg.m.status(root, SPEC_ID)["state"] == "unknown"


def test_a_stopped_record_is_changed_with_its_reason_and_asks_nothing_ac_254_8(root, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(root, bg)
    reason = f"spec {SPEC_ID} changed while landing: approve it again"
    bg.m.stop(root, SPEC_ID, reason)
    st = bg.m.status(root, SPEC_ID)
    assert st["state"] == "changed" and st["reason"] == reason and bg.asked == []


def test_the_last_result_is_the_last_status_line_else_the_last_line_else_a_fixed_text_ac_254_7(tmp_path):  # AC-254.7
    m = mod("spec_land_bg")
    assert m.last_result(write_log(tmp_path, "x\nNOT RUN: no checks\nERROR: boom\nplain tail\n\n")) == "ERROR: boom"
    assert m.last_result(write_log(tmp_path, "first\nthe last non-empty line\n\n", "b.log")) == "the last non-empty line"
    assert m.last_result(write_log(tmp_path, "\n\n", "c.log")) == m.NO_RESULT
    assert m.last_result(None) == m.NO_RESULT
    assert m.NO_RESULT == "the land process ended without a result"


# ---------------- AC-254.8: stop and the check before the merge ----------------

def test_stop_kills_a_live_process_and_records_why_ac_254_8(root, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(root, bg)
    rec = bg.m.stop(root, SPEC_ID, "because")
    assert bg.killed == [PID]
    assert rec["stopped"]["reason"] == "because" and rec["stopped"]["at"]
    assert json.loads(record_file(root).read_text())["stopped"]["reason"] == "because"


def test_stop_of_a_dead_process_kills_nothing_and_without_a_record_changes_nothing_ac_254_8(root, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    assert bg.m.stop(root, SPEC_ID, "x") is None and not record_file(root).exists()
    started(root, bg)
    bg.live.clear()
    assert bg.m.stop(root, SPEC_ID, "x")["stopped"]["reason"] == "x" and bg.killed == []


def test_unchanged_is_true_for_an_approved_or_building_spec_with_the_same_criteria_ac_254_8(root, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(root, bg)
    assert bg.m.unchanged(root, SPEC_ID) == (True, [])
    s = spec.read(root / "docs" / "specs" / SPEC_ID)
    spec.set_status(s, "building", None)
    assert bg.m.unchanged(root, SPEC_ID) == (True, [])


def test_unchanged_is_false_for_a_spec_moved_to_draft_ac_254_8(root, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(root, bg)
    spec.set_status(spec.read(root / "docs" / "specs" / SPEC_ID), "draft", "amend: x")
    ok, lines = bg.m.unchanged(root, SPEC_ID)
    assert ok is False and lines == [f"STOPPED: spec {SPEC_ID} changed while landing: approve it again"]
    assert bg.m.status(root, SPEC_ID)["state"] == "changed"


def test_unchanged_is_false_when_the_criteria_were_edited_without_set_status_ac_254_8(root, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(root, bg)
    p = root / "docs" / "specs" / SPEC_ID / "spec.md"
    p.write_text(p.read_text().replace("an email is sent", "an email and a push are sent"))
    ok, lines = bg.m.unchanged(root, SPEC_ID)
    assert ok is False and lines == [f"STOPPED: spec {SPEC_ID} changed while landing: approve it again"]


# ---------------- AC-254.7: the `cplat next` items ----------------

def test_next_items_hold_one_item_for_a_land_that_did_not_merge_ac_254_7(root, monkeypatch, tmp_path):  # AC-254.7
    bg = Bg(monkeypatch)
    rec = started(root, bg)
    bg.live.clear()
    path = record_file(root)
    path.write_text(json.dumps({**rec, "log": write_log(tmp_path, "RED: ci failed on lint\n")}))
    [item] = bg.m.next_items(root, "acme/shop-api")
    assert item["id"] == f"spec-land:acme/shop-api:{SPEC_ID}" and item["kind"] == "spec-land" and item["group"] == "stopped"
    assert item["stage"] == "Spec" and item["what"] == f"spec PR {URL}" and item["reason"] == "did not land: RED: ci failed on lint"
    assert item["command"] == f"cplat spec land {SPEC_ID}" and item["resume"] == "/component:ship 7"
    assert item["cwd_repo"] == "acme/shop-api" and item["object"]["spec"] == SPEC_ID


def test_next_items_hold_nothing_for_a_land_in_progress_or_merged_ac_254_7(root, monkeypatch):  # AC-254.7
    bg = Bg(monkeypatch)
    started(root, bg)
    assert bg.m.next_items(root, "acme/shop-api") == []
    bg.states[URL] = "merged"
    bg.live.clear()
    assert bg.m.next_items(root, "acme/shop-api") == []


def test_next_items_never_raise_on_an_unreadable_record_ac_254_7(root, monkeypatch):  # AC-254.7
    bg = Bg(monkeypatch)
    record_file(root).parent.mkdir(parents=True)
    record_file(root).write_text("{broken")
    assert bg.m.next_items(root, "acme/shop-api") == []
