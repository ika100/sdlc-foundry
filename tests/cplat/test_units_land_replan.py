"""Spec 266 t4: units after a land re-plan (design.md "Units").

A done task unit reopens when the committed plan no longer has `done: true` for its task; `verification` reopens when the
committed spec is no longer `done` with a passing verification.md; the `land` unit session that went back to build may stop.
Real git repo fixtures as in test_units_131.py.
"""
import json
import re

import pytest

import ship
import spec
import units
from units131_support import BRANCH, SPEC_ID, git, make_repo

SPEC_MD = f"docs/specs/{SPEC_ID}/spec.md"
PLAN_MD = f"docs/specs/{SPEC_ID}/plan.md"


@pytest.fixture(autouse=True)
def one_task_per_unit(monkeypatch):
    monkeypatch.setenv("CPLAT_PARALLEL_TASKS", "1")


@pytest.fixture()
def repo(tmp_path):
    r = make_repo(tmp_path)
    git(r, "checkout", "-qb", BRANCH)
    return r


def status_of(data, unit):
    return next(u for u in data["units"] if u["id"] == unit)["status"]


def finish_all(repo):
    """Every task done and the spec verified (status done, verification.md pass), committed."""
    for t in ("t1", "t2", "t3"):
        spec.task_done(spec.find(repo, "7"), t)
    (repo / "docs" / "specs" / SPEC_ID / "verification.md").write_text("# Verification\n\n**Result:** pass\n")
    text = (repo / SPEC_MD).read_text().replace("status: approved", "status: done")
    (repo / SPEC_MD).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "feat: all done")


def reopen_t2_and_building(repo):
    """What the land re-plan commits: `done` off t2 in plan.md and the spec back to `building`."""
    text = (repo / PLAN_MD).read_text()
    plan = "".join(re.sub(r",\s*done: true", "", ln) if "id: t2," in ln else ln for ln in text.splitlines(keepends=True))
    assert plan != text
    (repo / PLAN_MD).write_text(plan)
    (repo / SPEC_MD).write_text((repo / SPEC_MD).read_text().replace("status: done", "status: building"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: re-plan after a land conflict")


def test_a_done_task_unit_reopens_when_the_committed_plan_no_longer_marks_it_done(repo):
    finish_all(repo)
    data = units.prepare(repo, "build", SPEC_ID)
    assert status_of(data, "task:t2") == "done"
    assert status_of(data, "verification") == "done"
    reopen_t2_and_building(repo)
    data = units.prepare(repo, "build", SPEC_ID)
    assert status_of(data, "task:t2") == "open"
    assert status_of(data, "task:t1") == "done"


def test_verification_reopens_when_the_committed_status_is_building(repo):
    finish_all(repo)
    assert status_of(units.prepare(repo, "build", SPEC_ID), "verification") == "done"
    (repo / SPEC_MD).write_text((repo / SPEC_MD).read_text().replace("status: done", "status: building"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: building again")
    data = units.prepare(repo, "build", SPEC_ID)
    assert status_of(data, "verification") == "open"
    assert status_of(data, "task:t3") == "done"


def ship_state(repo, **extra):
    ship.state_path(repo).write_text(json.dumps({"spec": SPEC_ID, "phase": "build", **extra}))


def test_the_land_unit_may_stop_in_phase_build_with_a_land_replan(repo):
    units.prepare(repo, "ship", SPEC_ID)
    ship_state(repo, land_replan={"count": 0})
    assert units.gate(repo, "land", {"session_id": "S"}) is None


def test_without_a_land_replan_the_land_unit_is_held_as_before(repo):
    units.prepare(repo, "ship", SPEC_ID)
    ship_state(repo)
    assert units.gate(repo, "land", {"session_id": "S"})["decision"] == "block"
