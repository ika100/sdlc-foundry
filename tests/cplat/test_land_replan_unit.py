"""Spec 266 (task t2): the land re-plan library (scripts/cplat/land_replan.py) and its seams in replan.py, on the land world of spec 171.

The ship state is written directly (the land's own step is task t3), so these tests need only `replan-land`, `replan-commit`
and `replan-abort`.
"""
import pytest

import land_replan
import replan
import ship
from land171_world import PR_URL, git, make_world
from support_266 import (SPEC_DIR, FEATURE_F, MAIN_F, architect, build, clean_checkout, committed_tasks, conflict_in_f,
                         conflict_in_unowned, feature_commit, planned, state, tasks)
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def pending_state(world, paths: list[str], count: int = 0) -> None:
    """What `ship land` records when a conflict goes back to the build (task t3 writes the same)."""
    st = state(world)
    st["land_replan"] = {"count": count, "state": "pending", "pr": PR_URL, "paths": paths}
    st["phase"] = "build"
    ship.save_state(world.repo, st)


def started(world, capsys, paths=("f.txt",)):
    pending_state(world, list(paths))
    rc, out, err = build(world, capsys, "replan-land")
    return rc, out, err


# ---------------- the task of a path (A9) ----------------

def test_a_path_a_task_lists_names_that_task(world, capsys):
    conflict_in_f(world)
    rc, out, err = started(world, capsys)
    assert rc == 0, out + err
    assert "REOPENED t1: f.txt" in out and "REOPENED t2" not in out


def test_a_path_no_task_lists_takes_the_task_of_the_newest_commit(world, capsys):
    planned(world)
    feature_commit(world, {"extra.txt": "base\n"}, "merge(t1): an extra file")
    world.other_commit({"extra.txt": "main\n"})
    feature_commit(world, {"extra.txt": "feature\n"}, "chore: touch the extra file for t2 only")   # one task id in the message
    rc, out, err = started(world, capsys, ("extra.txt",))
    assert rc == 0, out + err
    assert "REOPENED t2: extra.txt" in out


def test_a_path_whose_newest_commit_names_no_task_is_a_blocker(world, capsys):
    conflict_in_unowned(world)
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = started(world, capsys, ("extra.txt",))
    assert rc == 0, out + err
    assert "UNASSIGNED extra.txt" in out
    assert git(world.repo, "rev-parse", "HEAD") == head
    assert state(world)["land_replan"]["unassigned"] == ["extra.txt"]
    clean_checkout(world)


def test_a_message_that_names_two_tasks_names_none(world, capsys):
    planned(world)
    feature_commit(world, {"extra.txt": "base\n"}, "feat: extra, t1 and t2 together")
    world.other_commit({"extra.txt": "main\n"})
    feature_commit(world, {"extra.txt": "feature\n"}, "feat: extra, t1 and t2 together again")
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = started(world, capsys, ("extra.txt",))
    assert rc == 0, out + err
    assert "UNASSIGNED extra.txt" in out
    assert git(world.repo, "rev-parse", "HEAD") == head


# ---------------- the `done` edit ----------------

def test_done_is_removed_from_a_flow_mapping_line_and_nothing_else_changes():
    text = "---\ntasks:\n  - {id: t1, title: a, done: true}\n  - {id: t2, files: [x], done: true, covers: [AC-1.1]}\n---\nbody\n"
    one = land_replan._clear_done_in_text(text, "t1")
    two = land_replan._clear_done_in_text(one, "t2")
    assert one == text.replace("{id: t1, title: a, done: true}", "{id: t1, title: a}")
    assert two == one.replace("done: true, covers", "covers")


def test_done_is_removed_from_a_block_mapping_and_a_missing_task_is_not_edited():
    text = "---\ntasks:\n  - id: t1\n    title: a\n    done: true\n  - id: t2\n    done: true\n---\nbody\n"
    assert land_replan._clear_done_in_text(text, "t1") == text.replace("    title: a\n    done: true\n", "    title: a\n")
    assert land_replan._clear_done_in_text(text, "t9") is None


# ---------------- the check ----------------

def test_the_check_accepts_a_re_plan_that_only_changes_the_files_of_the_reopened_task(world, capsys):
    conflict_in_f(world)
    started(world, capsys)
    architect(world)
    assert replan.check_amended(world.repo, "007-price-alerts") == []


def test_the_check_refuses_a_reopened_task_that_is_done_again(world, capsys):
    conflict_in_f(world)
    started(world, capsys)
    git(world.repo, "checkout", "-q", "--", SPEC_DIR)
    assert replan.check_amended(world.repo, "007-price-alerts") == ["task t1: done must stay removed"]


# ---------------- commit and abort ----------------

def test_a_new_conflict_in_the_merge_resets_the_branch(world, capsys):
    planned(world)
    feature_commit(world, {"f.txt": FEATURE_F, "g.txt": "feature g\n"}, "merge(t1): f and g")
    world.other_commit({"f.txt": MAIN_F})
    pending_state(world, ["f.txt"])
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    world.other_commit({"g.txt": "main g\n"})                 # main moves on a new conflict after `replan-land` looked
    git(world.repo, "fetch", "-q", "origin")
    st = state(world)
    st["land_replan"]["base"] = git(world.repo, "rev-parse", "origin/main")
    ship.save_state(world.repo, st)
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 4, out + err
    assert git(world.repo, "rev-parse", "HEAD") == head
    clean_checkout(world)
    assert committed_tasks(world.repo)["t1"]["done"] is True and tasks(world.repo)["t1"]["done"] is True
    assert replan.pending(world.repo, "007-price-alerts") == {}
    assert state(world)["land_replan"]["state"] == "stopped"


def test_the_land_re_plan_does_not_count_toward_the_builds_cap(world, capsys):
    conflict_in_f(world)
    started(world, capsys)
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    [entry] = replan.history(world.repo, "007-price-alerts")
    assert entry["kind"] == "land" and entry["tasks"][0]["with"] == "main" and entry["tasks"][0]["base"]
    assert replan.decide(world.repo, "007-price-alerts", "t1") == ("aside", [])
    rc, out, err = build(world, capsys, "schedule")
    assert rc == 0 and "re-plans: 0 of 3" in out


def test_the_stop_and_the_reopening_are_decided_from_the_state():
    stopped = {"phase": "land", "escalated": "x", "pr": PR_URL, "land_replan": {"state": "stopped", "paths": ["a.py"]}}
    assert land_replan.is_land_stop(stopped, None)
    assert land_replan.is_land_stop({"phase": "land", "escalated": f"{PR_URL} conflicts with main in a.py"}, None)
    assert land_replan.is_land_stop({"phase": "land", "escalated": "red"}, "CONFLICTING")
    assert not land_replan.is_land_stop({"phase": "land", "escalated": "red"}, "MERGEABLE")
    assert not land_replan.is_land_stop({"phase": "build", "land_replan": {"state": "stopped"}}, "CONFLICTING")
    reopened = land_replan.reopen_stop(stopped)
    assert reopened["phase"] == "build" and reopened["land_replan"] == {"count": 0, "state": "pending", "pr": PR_URL,
                                                                        "paths": ["a.py"]}
    assert stopped["phase"] == "land"


# ---------------- a path main renamed (#1651) ----------------

def test_a_path_main_renamed_is_looked_up_under_its_old_name(world, capsys):
    planned(world)
    feature_commit(world, {"f.txt": FEATURE_F}, "chore: edit")           # no task id: only the plan's `files` can own it
    git(world.other, "pull", "-q", "--ff-only", "origin", "main")
    (world.other / "moved").mkdir()
    git(world.other, "mv", "f.txt", "moved/f.txt")
    (world.other / "moved/f.txt").write_text(MAIN_F)
    git(world.other, "add", "-A")
    git(world.other, "commit", "-qm", "main renames f.txt and edits it")
    git(world.other, "push", "-q", "origin", "main")
    rc, out, err = started(world, capsys, ("moved/f.txt",))
    assert rc == 0, out + err
    assert "REOPENED t1: moved/f.txt" in out
