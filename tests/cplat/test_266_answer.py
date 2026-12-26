"""Spec 266 acceptance tests: the answer to a stop at landing for a conflict sends the unit back to the build (AC-266.6, AC-266.7).

The dispatcher world of spec 167: a unit that ended escalated with cause `decision` and a ship state in the phase where it stopped.
"""
import json
import re

from dispatch_world import git, world  # noqa: F401  (fixture)
from support_266 import spec_in_worktree, stopped_spec

CONFLICT_STOP = "escalated: PR #1522 conflicts with main in docs/specs/247-x/plan.md, f.txt: rebase is a human decision"
LINE = "answered: spec 007; it goes on from build (re-plan after a land conflict)"


def state_path(world) -> str:
    return git(world.worktree("spec-007"), "rev-parse", "--absolute-git-dir") + "/cplat-ship.json"


def ship_state(world) -> dict:
    with open(state_path(world)) as f:
        return json.load(f)


def write_ship_state(world, **parts) -> None:
    st = ship_state(world)
    st.update(parts)
    with open(state_path(world), "w") as f:
        json.dump(st, f)


def test_the_answer_to_a_land_conflict_stop_goes_on_from_the_build(world):  # AC-266.6
    sid = stopped_spec(world, reason=CONFLICT_STOP, phase="land")
    before = ship_state(world)
    assert before["phase"] == "land"
    r = world.run("answer", "spec-7", "--answer", "go ahead")             # the answer alone moves the unit: no state file is edited by hand
    assert r.rc == 0, r
    assert LINE in r.lines, r
    assert len([ln for ln in r.lines if ln.startswith("Undo: ")]) == 1                  # the answer is recorded as today
    text = spec_in_worktree(world, sid).read_text()
    assert re.search(r'^- Decided by the user \(\d{4}-\d\d-\d\d, stop of spec-007\.1\): .*Answer: "go ahead"$', text, re.M), text
    st = ship_state(world)
    assert st["phase"] == "build"
    assert "count" in st["land_replan"] and st["land_replan"]["count"] == 0 and st["land_replan"]["state"] == "pending"
    r = world.run("start", "--once")
    assert r.rc == 0 and [ln for ln in r.lines if ln.startswith("started spec-007.2 ")], r
    assert world.calls_of("spec-007.2")[0]["ship_phase"] == "build"


def test_a_stop_recorded_by_the_land_replan_goes_on_from_build_with_the_count_reset(world):  # AC-266.6
    stopped_spec(world, reason="escalated: which way?", phase="land")             # the reason carries no wording about a conflict
    write_ship_state(world, land_replan={"count": 1, "state": "stopped", "paths": ["f.txt"], "reason": "again"})
    r = world.run("answer", "spec-7", "--answer", "yes, re-plan again")
    assert r.rc == 0 and LINE in r.lines, r
    st = ship_state(world)
    assert st["phase"] == "build" and st["land_replan"]["count"] == 0
    assert st["land_replan"]["state"] == "pending"


def test_an_answer_to_a_stop_for_another_reason_still_resumes_from_its_phase(world):  # AC-266.7
    stopped_spec(world, reason="escalated: which currency?", phase="land")
    r = world.run("answer", "spec-7", "--answer", "EUR")
    assert r.rc == 0, r
    assert "answered: spec 007; it goes on from land" in r.lines, r
    assert ship_state(world)["phase"] == "land" and "land_replan" not in ship_state(world)


def test_a_conflict_wording_in_another_phase_does_not_send_the_unit_back(world):  # AC-266.7
    stopped_spec(world, reason=CONFLICT_STOP, phase="verify")
    r = world.run("answer", "spec-7", "--answer", "go ahead")
    assert r.rc == 0, r
    assert "answered: spec 007; it goes on from verify" in r.lines, r
    assert ship_state(world)["phase"] == "verify"
