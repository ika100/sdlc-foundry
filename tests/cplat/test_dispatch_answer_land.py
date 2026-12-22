"""Spec 266 unit tests (t5): `dispatch_answer` sends a land-conflict stop back to the build, live or archived, and leaves other stops alone."""
import json

import dispatch_answer as da
import land_replan
from dispatch_world import git, world  # noqa: F401  (fixture)
from support_266 import stopped_spec

CONFLICT = "escalated: PR #9 conflicts with main in f.txt: rebase is a human decision"
LINE = "answered: spec 007; it goes on from build (re-plan after a land conflict)"


def live(world):
    return world.worktree("spec-007") and da.ds.unit_git_dir(world.worktree("spec-007")) / "cplat-ship.json"


def test_a_live_land_stop_goes_back_to_build_with_the_count_at_zero(world):
    stopped_spec(world, reason=CONFLICT, phase="land")
    r = world.run("answer", "spec-7", "--answer", "go")
    assert r.rc == 0 and LINE in r.lines, r
    st = json.loads(live(world).read_text())
    assert st["phase"] == "build" and st["land_replan"]["count"] == 0 and st["escalated"]


def test_an_archived_land_stop_is_revived_and_goes_back_to_build(world):
    stopped_spec(world, reason=CONFLICT, phase="land")
    f = live(world)
    f.rename(f.with_name("cplat-ship-007-price-alerts-20261201T000000.json"))
    r = world.run("answer", "spec-7", "--answer", "go")
    assert r.rc == 0 and LINE in r.lines, r
    st = json.loads(f.read_text())
    assert st["phase"] == "build" and st["land_replan"]["state"] == "pending"


def test_a_non_land_stop_keeps_its_phase_line(world):
    stopped_spec(world, reason="escalated: which currency?", phase="land")
    r = world.run("answer", "spec-7", "--answer", "EUR")
    assert "answered: spec 007; it goes on from land" in r.lines, r
    assert json.loads(live(world).read_text())["phase"] == "land"


def test_the_stop_state_wrapper_still_returns_the_document(world):
    stopped_spec(world, reason=CONFLICT, phase="land")
    wt = world.worktree("spec-007")
    path, doc = da._stop_found(wt)
    assert path.name == "cplat-ship.json" and da._stop_state(wt) == doc
    assert land_replan.reopen_stop(doc)["phase"] == "build"
