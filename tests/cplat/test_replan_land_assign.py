"""Spec 266 (task t3): the re-plan check accepts an unassigned path added to exactly one task (AC-266.10).

The ship state holds a `land_replan` with `unassigned` and no pending entry, on the land world of spec 171.
"""
import pytest

import replan
import ship
from land171_world import PR_URL, git, make_world
from support_266 import SPEC_DIR, SPEC_ID, planned, state

NEW = "notes.txt"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    w = make_world(tmp_path, monkeypatch)
    planned(w)
    st = state(w)
    st["spec"] = SPEC_ID
    st["land_replan"] = {"count": 1, "state": "pending", "pr": PR_URL, "paths": [NEW], "unassigned": [NEW],
                         "pre": git(w.repo, "rev-parse", "HEAD")}
    st["phase"] = "build"
    ship.save_state(w.repo, st)
    return w


def edit(world, old: str, new: str) -> None:
    p = world.repo / SPEC_DIR / "plan.md"
    text = p.read_text()
    assert old in text
    p.write_text(text.replace(old, new, 1))


def test_land_pending_holds_without_a_pending_entry(world):
    assert replan.pending(world.repo, SPEC_ID) == {}
    assert replan.land_pending(world.repo, SPEC_ID) is True


def test_land_pending_is_false_for_another_spec_or_state(world):
    assert replan.land_pending(world.repo, "008-other") is False
    st = state(world)
    st["land_replan"]["state"] = "planned"
    ship.save_state(world.repo, st)
    assert replan.land_pending(world.repo, SPEC_ID) is False


def test_a_done_task_gaining_the_path_is_accepted(world):
    edit(world, "files: [f.txt]", f"files: [f.txt, {NEW}]")
    assert replan.check_amended(world.repo, SPEC_ID) == []


def test_the_path_in_no_task_is_refused(world):
    assert replan.check_amended(world.repo, SPEC_ID) == [
        f"unassigned path {NEW} must join the files of exactly one task (now: none)"]


def test_the_path_in_two_tasks_is_refused(world):
    edit(world, "files: [f.txt]", f"files: [f.txt, {NEW}]")
    edit(world, "files: [work.txt]", f"files: [work.txt, {NEW}]")
    assert replan.check_amended(world.repo, SPEC_ID) == [
        f"unassigned path {NEW} must join the files of exactly one task (now: t1, t2)"]


def test_a_done_task_gaining_another_file_is_refused(world):
    edit(world, "files: [f.txt]", f"files: [f.txt, {NEW}, other.txt]")
    errs = replan.check_amended(world.repo, SPEC_ID)
    assert "task t1 is done and changed" in errs
