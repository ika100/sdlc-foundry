"""Spec 272 acceptance tests: an old plan-usage reading without a calibration (AC-272.11 as amended 2026-12-29, #1795).

They replace the stale-reading tests of AC-210.7 and AC-262.8, which held every start for good on a machine whose only readings
come from the dispatcher's own units.
"""
from dispatch_world import world  # noqa: F401  (fixture)
from support_210 import D, H, fresh, put_readings, reading, tape, window
from support_262 import NEW_HELD, NEW_TEXT
from support_272 import cycle, doc, issues, loop_running, queue, status


def _old(world, mp, *, used=(20.0, 20.0), resets=None, age=3 * H):
    """Plan mode, 4 slots, 3 ready fixes, one reading per window `age` old and no second one: no calibration."""
    loop_running(mp)
    world.policy(slots=4, budget={"mode": "plan"})
    issues(world, 3)
    world.behave(mode="wait")
    five, seven = resets or (world.now + 2 * H, world.now + 3 * D)
    at = world.now - age
    put_readings(world, five=window(reading(at, used[0], five)), seven=window(reading(at, used[1], seven)))
    tape(world, (world.now - 2 * H, 10_000_000))


def test_an_old_reading_lets_one_unit_run_and_the_others_wait_for_a_new_one_ac_272_11(world, monkeypatch):  # AC-272.11
    _old(world, monkeypatch)
    cycle(world)
    cycle(world)
    assert len(world.calls()) == 1                                      # never a second unit
    out = world.run("plan").out
    assert NEW_TEXT in out.splitlines() and out.count(f"held: {NEW_HELD}") == 2
    p = world.plan()["plan"]
    assert p["source"] == "unknown" and p["hold"] is None and p["first_reading"] is False
    lines = status(world)
    assert NEW_TEXT in lines
    assert [(i, w) for _, i, _, _, w in queue(lines)] == [("#2", "new reading"), ("#3", "new reading")]
    assert [w["waits_for"]["reason"] for w in doc(world)["waiting"]] == ["new-reading"] * 2


def test_a_new_reading_ends_the_single_unit_limit_ac_272_11(world, monkeypatch):  # AC-272.11
    _old(world, monkeypatch)
    cycle(world)
    assert len(world.calls()) == 1
    fresh(world, five=10.0, week=30.0)
    cycle(world)
    assert len(world.calls()) == 3                                      # paced by the reading as in AC-210.6
    assert NEW_TEXT not in status(world)


def test_an_old_reading_at_the_window_stop_starts_nothing_and_shows_the_limit_ac_272_11(world, monkeypatch):  # AC-272.11
    _old(world, monkeypatch, used=(85.0, 20.0))
    r = world.run("start", "--once")
    assert r.rc == 0 and "no starts: plan-window 85 % ≥ 80 %" in r.out, r
    assert world.calls() == [] and world.plan()["starts"]["allowed"] is False


def test_an_old_reading_counts_from_zero_once_its_window_reset_ac_272_11(world, monkeypatch):  # AC-272.11
    _old(world, monkeypatch, used=(85.0, 20.0), resets=(world.now - 1 * H, world.now + 3 * D))
    cycle(world)
    assert len(world.calls()) == 1


def test_an_old_reading_ahead_of_the_weekly_pace_starts_nothing_ac_272_11(world, monkeypatch):  # AC-272.11
    _old(world, monkeypatch, used=(20.0, 60.0))                         # 4 of 7 days gone: the pace is 52.6 %
    r = world.run("start", "--once")
    assert r.rc == 0 and "no starts: ahead of weekly pace (60 % used" in r.out, r
    assert world.calls() == []
