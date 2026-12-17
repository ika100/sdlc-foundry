"""Spec 254 acceptance tests: `cplat spec land <id> --detach|--background` and the `set-status` / `approve` hooks (design.md, Contract):
the publish in the foreground and the detached wait (AC-254.2), a detached land that never touches the checkout (AC-254.4), a foreground
land beside a record (AC-254.7), the stop on a changed spec (AC-254.8), the fallback (AC-254.12) and the spec step's length (AC-254.11).

Seams: `spec_pr.gh` / `spec_pr.git` and `pr.wait` as in test_spec_pr (the World there), `spec_land_bg` as in support254.Bg.
"""
import re

import pytest

import land_merge
import pr as prmod
import spec
from support254 import PID, SPEC_ID, URL, Bg, git, isolate, started
from test_spec import make
from test_spec_pr import MARKER, PR_URL, World, run

EXISTING = {"number": 41, "url": PR_URL, "body": MARKER, "isDraft": True}
CHECKOUT_VERBS = ("switch", "pull", "merge", "checkout", "reset", "push", "branch")


@pytest.fixture()
def w(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    for var, value in (("GIT_AUTHOR_NAME", "T"), ("GIT_AUTHOR_EMAIL", "t@example.test"),
                       ("GIT_COMMITTER_NAME", "T"), ("GIT_COMMITTER_EMAIL", "t@example.test")):
        monkeypatch.setenv(var, value)
    monkeypatch.delenv("CPLAT_SPEC_LAND_OVERLAP", raising=False)
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)
    make(tmp_path, status="approved")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "init")
    git(tmp_path, "checkout", "-q", "-b", f"feature/{SPEC_ID}")
    return World(tmp_path, monkeypatch, existing=EXISTING)


# ---------------- AC-254.2, AC-254.11: --detach ----------------

def test_detach_publishes_approves_marks_ready_and_does_not_wait_ac_254_2(w, monkeypatch, capsys):  # AC-254.2
    bg = Bg(monkeypatch)
    assert run(w, "land", SPEC_ID, "--detach") == 0
    assert w.calls("pr", "review", "--approve") and w.calls("pr", "ready")
    assert w.waits == []                                   # nothing in the foreground waits on CI
    [(argv, cwd, log)] = bg.spawned
    assert argv == ["cplat", "spec", "land", SPEC_ID, "--background"] and cwd == w.root
    out = capsys.readouterr().out
    assert f"spec PR {PR_URL}: landing in the background (pid {PID}, log {log})" in out.splitlines()


def test_detach_returns_after_the_publish_with_no_second_question_ac_254_11(w, monkeypatch, capsys):  # AC-254.11
    Bg(monkeypatch)
    assert run(w, "land", SPEC_ID, "--detach") == 0
    out = capsys.readouterr().out
    assert w.waits == [] and "ship it" not in out.lower() and "plan, build and land" not in out.lower()


def test_detach_writes_the_record_of_the_land_ac_254_2(w, monkeypatch):  # AC-254.2
    bg = Bg(monkeypatch)
    run(w, "land", SPEC_ID, "--detach")
    rec = bg.m.load(w.root, SPEC_ID)
    assert rec and rec["pid"] == PID and rec["url"] == PR_URL and rec["pr"] == 41 and rec["spec"] == SPEC_ID


def test_detach_of_a_spec_that_is_not_approved_exits_1_and_starts_nothing_ac_254_2(tmp_path, monkeypatch, capsys):  # AC-254.2
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)
    make(tmp_path, status="draft")
    w = World(tmp_path, monkeypatch)
    bg = Bg(monkeypatch)
    assert run(w, "land", SPEC_ID, "--detach") == 1
    assert "approved" in capsys.readouterr().err and bg.spawned == [] and w.waits == []


def test_detach_that_cannot_spawn_says_so_and_leaves_no_record_ac_254_2(w, monkeypatch, capsys):  # AC-254.2
    bg = Bg(monkeypatch)
    bg.fail = OSError("no cplat")
    assert run(w, "land", SPEC_ID, "--detach") == 1
    err = capsys.readouterr().err
    assert f"ERROR: cannot start the background land of {SPEC_ID}: no cplat" in err
    assert f"cplat spec land {SPEC_ID}" in err and bg.m.load(w.root, SPEC_ID) is None


# ---------------- AC-254.12: the fallback ----------------

def test_overlap_off_lands_in_the_foreground_with_catch_up_and_no_record_ac_254_12(w, monkeypatch, capsys):  # AC-254.12
    bg = Bg(monkeypatch)
    monkeypatch.setenv("CPLAT_SPEC_LAND_OVERLAP", "0")
    assert run(w, "land", SPEC_ID, "--detach") == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "overlap off (CPLAT_SPEC_LAND_OVERLAP=0): landing in the foreground"
    [(args, kw)] = w.waits
    assert kw.get("mode", land_merge.CATCH_UP) is land_merge.CATCH_UP
    assert bg.spawned == [] and bg.m.load(w.root, SPEC_ID) is None
    assert not any("landing in the background" in ln for ln in out)


# ---------------- AC-254.4: --background never touches the checkout ----------------

def background(w, monkeypatch, result=(True, ["merged https://x (squash)"])):
    seen = {}

    def fake_wait(*a, **k):
        seen["args"], seen["kw"] = a, k
        return result
    monkeypatch.setattr(prmod, "wait", fake_wait)
    return seen


def test_background_waits_and_merges_in_remote_mode_with_a_pre_merge_check_ac_254_4(w, monkeypatch, capsys):  # AC-254.4
    bg = Bg(monkeypatch)
    started(w.root, bg)
    seen = background(w, monkeypatch)
    assert run(w, "land", SPEC_ID, "--background") == 0
    assert 41 in seen["args"] or "41" in seen["args"]
    assert True in seen["args"] and seen["kw"]["mode"] is land_merge.REMOTE and callable(seen["kw"]["before_merge"])
    assert "merged https://x (squash)" in capsys.readouterr().out


def test_background_runs_no_git_command_that_moves_the_checkout_ac_254_4(w, monkeypatch):  # AC-254.4
    bg = Bg(monkeypatch)
    started(w.root, bg)
    background(w, monkeypatch)
    before = len(w.git_calls)
    run(w, "land", SPEC_ID, "--background")
    verbs = {c[0] for c in w.git_calls[before:]}
    assert not verbs & set(CHECKOUT_VERBS), w.git_calls[before:]


def test_background_that_did_not_merge_exits_1_with_the_result_line_last_ac_254_7(w, monkeypatch, capsys):  # AC-254.7
    bg = Bg(monkeypatch)
    started(w.root, bg)
    background(w, monkeypatch, (False, ["RED: 1 of 3 check(s) failed on x"]))
    assert run(w, "land", SPEC_ID, "--background") == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == "RED: 1 of 3 check(s) failed on x"


def test_the_pre_merge_check_of_the_background_land_is_the_changed_check_ac_254_8(w, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(w.root, bg)
    seen = background(w, monkeypatch)
    run(w, "land", SPEC_ID, "--background")
    assert seen["kw"]["before_merge"]() == (True, [])
    spec.set_status(spec.read(w.root / "docs" / "specs" / SPEC_ID), "draft", "amend: x")
    ok, lines = seen["kw"]["before_merge"]()
    assert ok is False and lines == [f"STOPPED: spec {SPEC_ID} changed while landing: approve it again"]


# ---------------- AC-254.7: a foreground land beside a record ----------------

def test_a_foreground_land_beside_a_record_uses_remote_mode_ac_254_7(w, monkeypatch, capsys):  # AC-254.7
    bg = Bg(monkeypatch)
    started(w.root, bg)
    bg.live.clear()
    assert run(w, "land", SPEC_ID) == 0
    [(args, kw)] = w.waits
    assert kw["mode"] is land_merge.REMOTE
    assert bg.m.load(w.root, SPEC_ID)["pid"] is None
    assert not any(c[:2] == ["push", "--force"] or "--force" in c or "-f" in c for c in w.git_calls)


def test_a_foreground_land_without_a_record_or_ship_run_is_the_catch_up_land_ac_254_13(w, monkeypatch):  # AC-254.13  (guard: Approve only)
    Bg(monkeypatch)
    assert run(w, "land", SPEC_ID) == 0
    [(args, kw)] = w.waits
    assert kw.get("mode", land_merge.CATCH_UP) is land_merge.CATCH_UP and "before_merge" not in kw


# ---------------- AC-254.8: set-status and approve ----------------

@pytest.mark.parametrize("status", ["draft", "superseded"])
def test_set_status_away_from_approved_stops_the_background_land_ac_254_8(w, monkeypatch, capsys, status):  # AC-254.8
    bg = Bg(monkeypatch)
    started(w.root, bg)
    assert run(w, "set-status", SPEC_ID, status, "--reason", "amend: x") == 0
    assert bg.killed == [PID]
    assert bg.m.status(w.root, SPEC_ID)["state"] == "changed"
    assert f"stopped the background land of spec PR {URL}" in capsys.readouterr().out.splitlines()


def test_set_status_building_keeps_the_land_going_ac_254_8(w, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(w.root, bg)
    assert run(w, "set-status", SPEC_ID, "building") == 0
    assert bg.killed == [] and bg.m.status(w.root, SPEC_ID)["state"] == "landing"


def test_set_status_without_a_record_changes_nothing_else_ac_254_8(w, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    assert run(w, "set-status", SPEC_ID, "draft", "--reason", "amend: x") == 0
    assert bg.killed == [] and bg.m.load(w.root, SPEC_ID) is None


def test_approve_deletes_a_stale_record_ac_254_8(w, monkeypatch):  # AC-254.8
    bg = Bg(monkeypatch)
    started(w.root, bg)
    run(w, "set-status", SPEC_ID, "draft", "--reason", "amend: x")
    assert bg.m.load(w.root, SPEC_ID)["stopped"]
    assert run(w, "approve", SPEC_ID) == 0
    assert bg.m.load(w.root, SPEC_ID) is None
    assert re.search(r"approved", spec.read(w.root / "docs" / "specs" / SPEC_ID).status)
