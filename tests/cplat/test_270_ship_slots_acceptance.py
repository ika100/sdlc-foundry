"""Spec 270 acceptance tests: ship units run in parallel slots (AC-270.1 to AC-270.4, AC-270.7, AC-270.8, AC-270.10).

The world of spec 167 (`dispatch_world`: fake `gh`, fake headless, a real clone `acme/shop-api`); `start --once` is one cycle,
`plan --json` and `status --json` are read as parsed documents. Contract: design.md, Policy, Held reasons, `cplat dispatch status`
and `plan`, Remote claims in `state.json`. Modules that spec 270 adds are imported inside the test, so each test fails on its own.
"""
import datetime as dt
import os
import re
import stat
import sys

import pytest
import waiting

from dispatch_world import SLUG, git, world  # noqa: F401  (fixture)

PLAN_FILES = "files: [f1.py]"      # the files line of the plan that `world.spec(plan="single")` writes


def set_files(world, sid, files):
    """The planned files of spec `sid` on main (the approved plan lists them; the overlap check reads them)."""
    p = world.repo / "docs" / "specs" / sid / "plan.md"
    assert PLAN_FILES in p.read_text()
    p.write_text(p.read_text().replace(PLAN_FILES, f"files: [{', '.join(files)}]"))
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", f"plan {sid}")
    git(world.repo, "push", "-q", "origin", "main")
    git(world.repo, "fetch", "-q", "origin")


def specs(world, *rows):
    """`rows`: (number, files or None for no plan). Returns the spec ids."""
    out = []
    for number, files in rows:
        sid = world.spec(number, "feature", plan="single" if files else None)
        if files:
            set_files(world, sid, files)
        out.append(sid)
    return out


def cand(doc, number):
    [c] = [c for c in doc["candidates"] if f"{number:03d}" in c["item"]]
    return c


def status_slots(world):
    r = world.run("status", "--json")
    assert r.rc == 0, r
    return r.json()["slots"]


def started(world):
    return [c["unit"] for c in world.calls()]


# ---------------- AC-270.1: up to ship_slots ship units at once ----------------

def test_a_cycle_starts_ship_slots_ship_units_each_in_its_own_worktree_and_holds_the_next_ac_270_1(world):  # AC-270.1
    world.policy(sources=["specs"], slots=3, ship_slots=2)
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]), (9, ["src/c.py"]))
    world.behave(mode="wait")
    r = world.run("start", "--once")
    assert r.rc == 0, r
    assert started(world) == ["spec-007.1", "spec-008.1"]
    cwds = {c["unit"]: c["cwd"] for c in world.calls()}
    assert cwds["spec-007.1"] != cwds["spec-008.1"]
    assert git(cwds["spec-007.1"], "rev-parse", "--abbrev-ref", "HEAD") != git(cwds["spec-008.1"], "rev-parse", "--abbrev-ref", "HEAD")
    assert all(world.alive(c["pid"]) for c in world.calls())                  # both build at the same time
    third = cand(world.plan(), 9)
    assert third["verdict"] == "held" and third["reason"] == "ship-busy"
    assert "spec-007.1" in third["detail"] and "spec-008.1" in third["detail"]
    assert world.run("start", "--once").rc == 0 and len(world.calls()) == 2   # the next cycle starts nothing more while 2 run


def test_status_shows_ship_units_k_of_n_and_the_json_object_ac_270_1(world):  # AC-270.1
    world.policy(sources=["specs"], slots=3, ship_slots=2)
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    world.behave(mode="wait")
    idle = world.run("status").out
    assert "ship units: 0 of 2" in idle.splitlines()
    assert world.run("start", "--once").rc == 0
    status = world.run("status")
    assert "ship units: 2 of 2" in status.out.splitlines()
    ship = status_slots(world)["ship"]
    assert ship["total"] == 2 and ship["running"] == 2 and ship["claims"] == 0 and ship["cap"] == 2
    assert ship["cap_reason"] is None and ship["configured"] is True
    assert world.plan()["slots"]["ship"] == ship


def test_ship_slots_above_slots_is_refused_ac_270_1(world):  # AC-270.1
    world.policy(sources=["specs"], slots=2, ship_slots=3)
    r = world.run("plan")
    assert r.rc != 0
    assert "ship_slots: 3 is not allowed (allowed: an integer 1..2)" in r.out + r.err


@pytest.mark.parametrize("value", [0, True, "two"], ids=["zero", "bool", "string"])
def test_ship_slots_must_be_an_integer_from_1_to_slots_ac_270_1(world, value):  # AC-270.1
    world.policy(sources=["specs"], slots=4, ship_slots=value)
    r = world.run("plan")
    assert r.rc != 0 and "ship_slots" in r.out + r.err and "is not allowed" in r.out + r.err


# ---------------- AC-270.2: without ship_slots, one ship unit as before (guard) ----------------

def test_without_ship_slots_one_ship_unit_runs_and_ship_busy_names_it_ac_270_2(world):  # AC-270.2
    world.policy(sources=["specs"], slots=3)
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1"]
    second = cand(world.plan(), 8)
    assert second["verdict"] == "held" and second["reason"] == "ship-busy" and second["detail"] == "spec-007.1"
    assert world.run("start", "--once").rc == 0 and started(world) == ["spec-007.1"]


def test_without_ship_slots_status_has_no_ship_units_line_ac_270_2(world):  # AC-270.2
    world.policy(sources=["specs"], slots=3)
    specs(world, (7, ["src/a.py"]))
    assert not [ln for ln in world.run("status").out.splitlines() if ln.startswith("ship units:")]


def test_status_slots_ship_object_without_ship_slots_is_one_unit_ac_270_1(world):  # AC-270.1
    world.policy(sources=["specs"], slots=3)
    specs(world, (7, ["src/a.py"]))
    slots = status_slots(world)
    assert "ship" in slots
    ship = slots["ship"]
    assert ship["total"] == 1 and ship["configured"] is False


# ---------------- AC-270.4: overlapping plan files wait ----------------

def test_a_spec_whose_plan_files_overlap_a_running_unit_is_held_overlaps_ac_270_4(world):  # AC-270.4
    world.policy(sources=["specs"], slots=4, ship_slots=3)
    specs(world, (7, ["src/shared.py", "src/a.py"]), (8, ["src/shared.py", "src/b.py"]), (9, ["src/c.py"]))
    world.behave(mode="wait")
    before = cand(world.plan(), 8)                                           # `plan` judges it the same way as a cycle
    assert before["verdict"] == "held" and before["reason"] == "overlaps"
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1", "spec-009.1"]                    # the held spec does not block a later one
    held = cand(world.plan(), 8)
    assert held["verdict"] == "held" and held["reason"] == "overlaps"
    assert held["detail"] == "spec-007.1: src/shared.py"
    assert "held: overlaps (spec-007.1: src/shared.py)" in world.run("plan").out


def test_the_overlap_detail_names_at_most_three_sorted_paths_ac_270_4(world):  # AC-270.4
    world.policy(sources=["specs"], slots=3, ship_slots=2)
    both = ["src/e.py", "src/d.py", "src/c.py", "src/b.py", "src/a.py"]
    specs(world, (7, both), (8, both))
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    assert cand(world.plan(), 8)["detail"] == "spec-007.1: src/a.py, src/b.py, src/c.py"


def test_a_directory_entry_overlaps_the_files_below_it_ac_270_4(world):  # AC-270.4
    world.policy(sources=["specs"], slots=3, ship_slots=2)
    specs(world, (7, ["docs/guide/"]), (8, ["docs/guide/intro.md"]))
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    second = cand(world.plan(), 8)
    assert second["reason"] == "overlaps" and second["detail"] == "spec-007.1: docs/guide/intro.md"


def test_a_spec_without_a_plan_is_not_held_for_overlap_ac_270_4(world):  # AC-270.4
    world.policy(sources=["specs"], slots=3, ship_slots=2)
    specs(world, (7, ["src/a.py"]), (8, None))
    world.behave(mode="wait")
    before = cand(world.plan(), 8)
    assert before.get("reason") != "overlaps"
    assert world.run("start", "--once").rc == 0
    assert started(world)[0] == "spec-007.1" and len(started(world)) == 2     # it starts (its plan is written and checked then)


def test_the_overlap_hold_ends_when_the_overlapping_unit_ends_ac_270_4(world):  # AC-270.4
    world.policy(sources=["specs"], slots=4, ship_slots=3)
    specs(world, (7, ["src/shared.py"]), (8, ["src/shared.py"]))
    world.behave(mode="wait")
    world.behave("spec-007.1", then="escalate")
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1"]
    world.release("spec-007.1")
    world.wait_ended("spec-007.1")
    assert world.run("start", "--once").rc == 0
    assert "spec-008.1" in started(world)


# ---------------- AC-270.7: budget ----------------

COST = {"mode": "cost", "usd_per_day": 10, "per_unit": {"cost": 6}}


def test_a_ship_unit_starts_only_if_the_daily_limit_minus_the_running_estimates_covers_it_ac_270_7(world):  # AC-270.7
    world.policy(sources=["specs"], slots=3, ship_slots=2, budget=COST)
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1"]                                  # 10 - 6 reserved < 6: the second would break the limit
    second = cand(world.plan(), 8)
    assert second["verdict"] == "held" and second["reason"] == "budget"
    assert "daily budget" in second["detail"]


def test_a_roomy_daily_limit_starts_both_ship_units_ac_270_7(world):  # AC-270.7
    world.policy(sources=["specs"], slots=3, ship_slots=2, budget={**COST, "usd_per_day": 20})
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1", "spec-008.1"]


def test_in_mode_plan_at_the_stop_level_no_new_unit_starts_and_running_units_finish_ac_270_7(world):  # AC-270.7
    from support_210 import fresh
    world.policy(sources=["specs"], slots=3, ship_slots=3, budget={"mode": "plan"})
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    world.behave(mode="wait")
    fresh(world, five=10.0, week=30.0)
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1", "spec-008.1"]
    running = {c["unit"]: c["pid"] for c in world.calls()}
    specs(world, (9, ["src/c.py"]))
    fresh(world, five=85.0, week=30.0)                                           # the 5-hour window reached the stop level (0.80)
    before = set(started(world))
    assert world.run("start", "--once").rc == 0
    assert set(started(world)) == before                                         # no new unit
    assert all(world.alive(pid) for pid in running.values())                     # no running unit is stopped
    world.release("all")
    for unit in running:
        world.wait_ended(unit)
        assert world.result_of(unit)["outcome"] == "done"                        # each finished its phase
    assert world.run("start", "--once").rc == 0
    assert set(started(world)) == before                                         # still held at the stop level


# ---------------- AC-270.8: pace ----------------

def _burning_week(world, burn):
    """The fixture readings of a week half over, 40 % used, `burn` percent points per hour over the last 3 hours."""
    from support_210 import H, M, put_readings, reading, window
    at, first = world.now - 4 * M, world.now - 4 * M - 3 * H
    resets7, resets5 = world.now + 3.5 * 24 * H, world.now + 3 * H
    seven = window(reading(at, 40.0, resets7), [reading(first, 40.0 - 3 * burn, resets7), reading(at, 40.0, resets7)])
    put_readings(world, five=window(reading(at, 10.0, resets5)), seven=seven)


def test_under_pace_pressure_a_cycle_starts_fewer_ship_units_ac_270_8(world):  # AC-270.8
    world.policy(sources=["specs"], slots=3, ship_slots=3, budget={"mode": "plan"})
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]), (9, ["src/c.py"]))
    world.behave(mode="wait")
    _burning_week(world, 3.0)                                                    # projected far over the week target
    ship = world.plan()["slots"]["ship"]
    assert ship["cap"] == 1 and ship["cap_reason"] == "pace" and ship["total"] == 3
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1"]                                      # one unit, not three
    held = cand(world.plan(), 8)
    assert held["verdict"] == "held" and held["reason"] == "ship-busy"
    assert "ship units: 1 of 3 (pace)" in world.run("status").out.splitlines()
    assert all(world.alive(c["pid"]) for c in world.calls())                     # pacing never stops a running unit


def test_under_the_week_target_the_cycle_starts_all_ship_units_ac_270_8(world):  # AC-270.8
    world.policy(sources=["specs"], slots=3, ship_slots=3, budget={"mode": "plan"})
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]), (9, ["src/c.py"]))
    world.behave(mode="wait")
    _burning_week(world, 0.1)
    ship = world.plan()["slots"]["ship"]
    assert ship["cap"] == 3 and ship["cap_reason"] is None
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1", "spec-008.1", "spec-009.1"]
    assert "ship units: 3 of 3" in world.run("status").out.splitlines()

def _pace(burn_points_per_hour):
    """A real `Pace` (spec 210): the week half over, 40 % used, `burn` percent points per hour over the last 3 hours."""
    import dispatch_pace as dpace
    from dispatch_policy import PLAN_DEFAULTS, Policy
    now = dt.datetime(2026, 11, 18, 12, 0, 0)
    t = now.timestamp()
    resets7, resets5 = t + 3.5 * 86400, t + 3 * 3600
    last_at, first_at = t - 240, t - 240 - 3 * 3600
    seven = {"last": {"at": last_at, "used": 40, "resets_at": resets7},
             "history": [{"at": first_at, "used": 40 - 3 * burn_points_per_hour, "resets_at": resets7},
                         {"at": last_at, "used": 40, "resets_at": resets7}]}
    five = {"last": {"at": last_at, "used": 10, "resets_at": resets5}, "history": [{"at": last_at, "used": 10, "resets_at": resets5}]}
    policy = Policy(values={"budget": {"mode": "plan", "plan": dict(PLAN_DEFAULTS)}})
    return dpace.pace(policy, now, readings={"five_hour": five, "seven_day": seven}, tape=lambda a, b: 0, limit={"until": 0}), now


def test_the_pace_exposes_the_weekly_burn_in_points_per_hour_ac_270_8(world):  # AC-270.8
    pace, _ = _pace(3.0)
    assert getattr(pace, "week_burn", None) == pytest.approx(3.0, rel=0.02)


def test_a_projection_over_the_week_target_lowers_the_ship_cap_to_one_ac_270_8(world):  # AC-270.8
    import dispatch_slots
    pace, now = _pace(3.0)
    assert dispatch_slots.pace_cap(pace, 3, 2, now) == (1, "pace")


def test_a_projection_under_the_week_target_keeps_the_cap_ac_270_8(world):  # AC-270.8
    import dispatch_slots
    pace, now = _pace(0.1)
    assert dispatch_slots.pace_cap(pace, 3, 1, now) == (3, None)


def test_status_names_the_pace_reason_in_the_ship_units_line_ac_270_8(world):  # AC-270.8
    import dispatch_view
    world.policy(sources=["specs"], slots=4, ship_slots=3)
    r = world.run("status", "--json")
    assert r.rc == 0, r
    doc = r.json()
    assert "ship" in doc["slots"]
    doc["slots"]["ship"].update({"total": 3, "running": 1, "cap": 1, "cap_reason": "pace"})
    assert "ship units: 1 of 3 (pace)" in dispatch_view.render_status(doc).splitlines()


# ---------------- AC-270.10: remote claims ----------------

CLAIMED_PLAN = ("---\nspec_id: 260-claimed\nshape: platform\ntasks:\n"
                "  - {id: t1, title: x, files: [src/shared.py], covers: [AC-260.1], parallel_safe: true, depends_on: []}\n---\n")


def remote_claim(world, files=("src/shared.py",), lease="2026-11-10T18:00:00", reported=None):
    """A ship item a remote slot claimed (spec 265): its branch with the plan on origin, its record in the claim store."""
    sid, branch = "260-claimed", "feature/260-claimed"
    git(world.repo, "switch", "-q", "-c", branch)
    d = world.repo / "docs" / "specs" / sid
    d.mkdir(parents=True)
    (d / "plan.md").write_text(CLAIMED_PLAN.replace("src/shared.py", ", ".join(files)))
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", "claimed plan")
    git(world.repo, "push", "-q", "-u", "origin", branch)
    git(world.repo, "switch", "-q", "main")
    git(world.repo, "fetch", "-q", "origin")
    import dispatch_claims
    status = "escalated" if reported else dispatch_claims.BUILDING             # a report ends the claim (spec 265)
    dispatch_claims.update(SLUG, "c-1", lambda r: r.update(
        item="spec-260", key="spec-260", kind="ship", branch=branch, spec=sid, status=status, slot=1, unit="spec-260.1",
        claimed_at="2026-11-10T10:00:00", lease_expires_at=lease, reported_at=reported))


def test_a_live_claim_counts_against_ship_slots_like_a_local_unit_ac_270_10(world):  # AC-270.10
    world.policy(sources=["specs"], slots=3, ship_slots=2)
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    remote_claim(world)
    world.behave(mode="wait")
    assert "ship units: 1 of 2" in world.run("status").out.splitlines()
    ship = status_slots(world)["ship"]
    assert ship["running"] == 1 and ship["claims"] == 1 and ship["total"] == 2
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1"]                                  # N minus the claim
    second = cand(world.plan(), 8)
    assert second["reason"] == "ship-busy" and "spec-260" in second["detail"]


def test_a_spec_overlapping_a_claimed_items_plan_files_is_held_overlaps_ac_270_10(world):  # AC-270.10
    world.policy(sources=["specs"], slots=4, ship_slots=3)
    specs(world, (7, ["src/shared.py", "src/a.py"]), (8, ["src/b.py"]))
    remote_claim(world)
    world.behave(mode="wait")
    held = cand(world.plan(), 7)
    assert held["verdict"] == "held" and held["reason"] == "overlaps" and held["detail"] == "spec-260: src/shared.py"
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-008.1"]


@pytest.mark.parametrize("lease,reported", [("2026-11-10T11:00:00", None), ("2026-11-10T18:00:00", "2026-11-10T11:30:00")],
                         ids=["lease-expired", "reported"])
def test_an_expired_or_reported_claim_counts_for_nothing_ac_270_10(world, lease, reported):  # AC-270.10
    world.policy(sources=["specs"], slots=3, ship_slots=2)
    specs(world, (7, ["src/shared.py"]), (8, ["src/b.py"]))
    remote_claim(world, lease=lease, reported=reported)
    world.behave(mode="wait")
    ship = status_slots(world)["ship"]
    assert ship["running"] == 0 and ship["claims"] == 0
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1", "spec-008.1"]                     # no slot taken, no overlap hold


# ---------------- AC-270.3: two units at once do not share temp files, logs or run state ----------------

TMP_WRAPPER = """#!/bin/sh
echo "$CPLAT_DISPATCH_UNIT|$TMPDIR|$(git config gc.auto)|$(pwd)" >> "$FAKE_DISPATCH_DIR/unit-env.log"
exec "%s" "$@"
"""


def test_two_units_at_once_run_apart_and_both_ship_ac_270_3(world, monkeypatch):  # AC-270.3
    wrapper = world.bin / "env-headless"
    wrapper.write_text(waiting.with_prelude(TMP_WRAPPER % (world.bin / "fake-headless")))
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CPLAT_DISPATCH_HEADLESS", str(wrapper))
    world.policy(sources=["specs"], slots=3, ship_slots=2)
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1", "spec-008.1"]
    rows = [ln.split("|") for ln in (world.dir / "unit-env.log").read_text().splitlines()]
    by_unit = {r[0]: r for r in rows}
    assert set(by_unit) == {"spec-007.1", "spec-008.1"}
    tmp_a, tmp_b = by_unit["spec-007.1"][1], by_unit["spec-008.1"][1]
    assert tmp_a and tmp_b and tmp_a != tmp_b and tmp_a != os.environ.get("TMPDIR")      # a temp dir of its own per unit
    assert by_unit["spec-007.1"][2] == "0" and by_unit["spec-008.1"][2] == "0"           # no automatic git gc (AC-270.6)
    assert by_unit["spec-007.1"][3] != by_unit["spec-008.1"][3]                          # a worktree of its own
    _, gd_a = world.unit_file("spec-007")
    _, gd_b = world.unit_file("spec-008")
    assert gd_a != gd_b                                                                  # run state is per worktree git dir
    unit_a, unit_b = world.unit_file("spec-007")[0], world.unit_file("spec-008")[0]
    assert unit_a != unit_b                                                              # each unit's run state names its own unit
    by_call = {c["unit"]: c for c in world.calls()}
    assert by_call["spec-007.1"]["result_file"] != by_call["spec-008.1"]["result_file"]  # results and logs are per unit
    assert by_call["spec-007.1"]["pid"] != by_call["spec-008.1"]["pid"]
    assert world.alive(by_call["spec-007.1"]["pid"]) and world.alive(by_call["spec-008.1"]["pid"])   # both ran at once
    world.release("all")
    for unit in ("spec-007.1", "spec-008.1"):
        world.wait_ended(unit)
        assert world.result_of(unit)["outcome"] == "done"
