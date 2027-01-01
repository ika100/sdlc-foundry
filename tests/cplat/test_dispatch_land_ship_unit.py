"""Spec 295 acceptance tests: the dispatcher's land of a local ship unit goes back to the build (AC-295.1) and the lands that keep
their stop (AC-295.7).

The world is the land world of spec 171; the unit file is a dict that `dispatch_units` reads and updates in memory, as in
test_178_landing.py. `du.land` is the code behind `cplat dispatch land <unit>`.
"""
import pytest

import dispatch_units as du
import ship
from land171_world import PR_URL, make_world
from support_266 import back_line, clean_checkout, conflict_in_f, state

SLUG = "acme/shop-api"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


class Unit:
    """The unit file of one unit, in memory."""

    def __init__(self, world, monkeypatch, kind="ship", **extra):
        self.rec = {"unit": "u1", "kind": kind, "pr": PR_URL, "worktree": str(world.repo), "status": "landing", **extra}
        monkeypatch.setattr(du.ds, "worktree_path", lambda slug, key: world.repo)
        monkeypatch.setattr(du.ds, "read_unit", lambda wt: self.rec)
        monkeypatch.setattr(du, "update_unit", lambda wt, fn: fn(self.rec))

    def land(self, world) -> int:
        return du.land(world.repo, SLUG, "u1")


# ---------------- AC-295.1 ----------------

def test_a_conflict_of_a_ship_units_land_goes_back_to_the_build(world, monkeypatch, capsys):  # AC-295.1
    conflict_in_f(world)
    unit = Unit(world, monkeypatch)
    head = world.pr_head()
    assert unit.land(world) == 3
    assert unit.rec["landed"] == "back-to-build"
    assert unit.rec["landed_summary"] == back_line("f.txt")
    st = state(world)
    assert st["phase"] == "build" and "escalated" not in st
    lr = st["land_replan"]
    assert lr["state"] == "pending" and lr["paths"] == ["f.txt"] and lr["count"] == 0 and lr["pr"] == PR_URL
    assert world.events("merged") == [] and world.pr_head() == head
    clean_checkout(world)


def test_a_second_conflict_of_the_same_run_still_stops_for_a_decision(world, monkeypatch):  # AC-295.7
    conflict_in_f(world)
    st = state(world)
    st["land_replan"] = {"count": 1}
    ship.save_state(world.repo, st)
    unit = Unit(world, monkeypatch)
    assert unit.land(world) == 1
    assert unit.rec["landed"] == "merge-failed" and "f.txt" in unit.rec["landed_summary"]
    assert state(world)["phase"] == "land" and state(world)["land_replan"] == {"count": 1}      # no second re-plan is recorded
    obs = du.observe(world.repo, SLUG, unit.rec)
    assert obs.state == "escalate" and obs.cause == "decision"
    assert world.events("merged") == []


def test_the_land_of_a_remote_claim_and_of_a_fix_unit_keeps_its_stop(world, monkeypatch):  # AC-295.7
    conflict_in_f(world)
    landed, summary, cause, evidence = du.land_pr(world.repo, SLUG, PR_URL)      # what `dispatch_remote` calls: no ship_unit
    assert landed == "merge-failed" and "f.txt" in summary and cause is None
    unit = Unit(world, monkeypatch, kind="fix")
    assert unit.land(world) == 1 and unit.rec["landed"] == "merge-failed"
    st = state(world)
    assert st["phase"] == "land" and "land_replan" not in st and "escalated" not in st
    assert du.observe(world.repo, SLUG, unit.rec).state == "escalate"


def test_a_one_session_ship_unit_is_not_re_planned(world, monkeypatch):  # AC-295.7
    conflict_in_f(world)
    st = state(world)
    st["build_path"] = "one-session"
    ship.save_state(world.repo, st)
    unit = Unit(world, monkeypatch)
    assert unit.land(world) == 1
    assert unit.rec["landed"] == "merge-failed"
    st = state(world)
    assert st["phase"] == "land" and "land_replan" not in st
    assert du.observe(world.repo, SLUG, unit.rec).state == "escalate"


def test_the_dispatcher_starts_a_back_to_build_unit_again_without_escalating_it(world, monkeypatch, capsys):  # AC-295.1
    summary = back_line("f.txt")
    unit = Unit(world, monkeypatch, landed="back-to-build", landed_summary=summary, land_pid=None, land_starts=1, starts=1)
    obs = du.observe(world.repo, SLUG, unit.rec)
    assert obs.state == "restart-build" and obs.reason == summary

    restarts = []

    def restart(repo, slug, u, policy, *, count=True):
        restarts.append(count)
        return []

    def no_escalation(*a, **kw):
        raise AssertionError("a back-to-build unit is not escalated")
    monkeypatch.setattr(du, "restart", restart)
    monkeypatch.setattr(du, "escalate", no_escalation)
    capsys.readouterr()
    step = du.advance(world.repo, SLUG, unit.rec, None)
    text = "\n".join(step.lines) + capsys.readouterr().out
    assert restarts == [False]                                        # not counted as a restart
    assert f"u1 back to build: {PR_URL} conflicts with main in f.txt; re-plan of the tasks that touch them" in text
    assert unit.rec["status"] == "running" and not unit.rec.get("landed") and not unit.rec.get("land_pid")
    assert not step.needs
