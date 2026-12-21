"""Spec 262 acceptance tests: the source of the plan usage and the start without a reading (AC-262.2, AC-262.8).

Contract: design.md "`plan` / `status`". The readings are fixture files in the documented format (a point with `"origin": "headless"`
is a headless reading, a point without `origin` a status line reading); a cycle is `cplat dispatch start --once`.
"""
import pytest

from dispatch_world import Result, world  # noqa: F401  (fixture)
from support_210 import D, H, M, UNKNOWN_TEXT, issues, put_limit, put_readings, reading, tape, window
from support_262 import FIRST_HELD, FIRST_TEXT, HEADLESS, headless_point


class _Lenient(dict):
    """A key the command does not print yet reads as a value no assertion accepts, so the test fails on the missing behaviour, not on a KeyError."""

    def __missing__(self, key):
        return f"<no key {key!r}>"


def _lenient(node):
    if isinstance(node, dict):
        return _Lenient({k: _lenient(v) for k, v in node.items()})
    return [_lenient(v) for v in node] if isinstance(node, list) else node


@pytest.fixture(autouse=True)
def _lenient_json(monkeypatch):
    real = Result.json
    monkeypatch.setattr(Result, "json", lambda self: _lenient(real(self)))


def _both(w, five_at, seven_at, five_origin=None, seven_origin=None, five=10, seven=30):
    def pt(at, used, resets, origin):
        return headless_point(at, used, resets) if origin == HEADLESS else reading(at, used, resets)
    put_readings(w, five=window(pt(w.now - five_at, five, w.now + 3 * H, five_origin)),
                 seven=window(pt(w.now - seven_at, seven, w.now + 3 * D, seven_origin)))


def _plan_world(w, slots=2, n=3):
    w.policy(slots=slots, budget={"mode": "plan"})
    issues(w, n)
    w.behave(mode="wait")


# ---------------- AC-262.2: the source is named ----------------

def test_a_headless_reading_is_named_in_the_json_and_the_line_ac_262_2(world):  # AC-262.2
    _plan_world(world)
    _both(world, 4 * M, 4 * M, HEADLESS, HEADLESS)
    p = world.plan()["plan"]
    assert p["source"] == "reading" and p["origin"] == HEADLESS and p["first_reading"] is False
    for cmd in ("plan", "status"):
        assert any("reading 4 min old (headless run)" in ln for ln in world.run(cmd).out.splitlines() if ln.startswith("plan usage:"))
    assert world.run("status", "--json").json()["plan"]["origin"] == HEADLESS


def test_a_status_line_reading_is_named_in_the_json_and_the_line_ac_262_2(world):  # AC-262.2
    _plan_world(world)
    _both(world, 4 * M, 4 * M)
    p = world.plan()["plan"]
    assert p["source"] == "reading" and p["origin"] == "statusline"
    assert any("reading 4 min old (status line)" in ln for ln in world.run("plan").out.splitlines())
    assert world.run("status", "--json").json()["plan"]["origin"] == "statusline"


def test_given_readings_of_both_origins_the_newest_one_is_used_ac_262_2(world):  # AC-262.2
    _plan_world(world)
    _both(world, 20 * M, 2 * M, None, HEADLESS)                         # the newest point is the headless one
    assert world.plan()["plan"]["origin"] == HEADLESS
    assert "(headless run)" in world.run("plan").out
    _both(world, 2 * M, 20 * M, None, HEADLESS)                         # now the status line one is newer
    assert world.plan()["plan"]["origin"] == "statusline"
    assert "(status line)" in world.run("plan").out


def test_a_headless_reading_older_than_30_minutes_is_estimated_as_in_ac_210_7_ac_262_2(world):  # AC-262.2
    world.policy(slots=2, budget={"mode": "plan"})
    t10, t11 = world.now - 2 * H, world.now - 1 * H
    five_resets, seven_resets = world.now + 2 * H, world.now + 3 * D + 12 * H
    put_readings(
        world,
        five=window(headless_point(t11, 12, five_resets), [headless_point(t10, 10, five_resets), headless_point(t11, 12, five_resets)]),
        seven=window(headless_point(t11, 42, seven_resets), [headless_point(t10, 40, seven_resets), headless_point(t11, 42, seven_resets)]))
    tape(world, (t10 + 30 * M, 20_000_000), (t11 + 30 * M, 15_000_000))
    p = world.plan()["plan"]
    assert p["source"] == "estimate" and p["origin"] == HEADLESS
    assert p["seven_day"]["used"] == pytest.approx(43.5)
    assert "estimate from a reading 60 min old (headless run)" in world.run("plan").out


def test_a_usage_limit_message_holds_starts_and_has_no_origin_ac_262_2(world):  # AC-262.2
    _plan_world(world)
    _both(world, 4 * M, 4 * M, HEADLESS, HEADLESS, five=5, seven=5)
    put_limit(world, until=world.now.replace(hour=15, minute=45))
    doc = world.plan()
    assert doc["plan"]["source"] == "limit" and doc["plan"]["origin"] is None and doc["plan"]["first_reading"] is False
    assert doc["starts"]["allowed"] is False and doc["starts"]["text"] == "usage limit until 15:45"
    assert "usage limit until 15:45" in world.run("plan").out and "(headless run)" not in world.run("plan").out


def test_the_keys_and_source_values_of_ac_210_2_keep_their_meaning_ac_262_2(world):  # AC-262.2
    _plan_world(world)
    _both(world, 4 * M, 4 * M, HEADLESS, HEADLESS)
    p = world.plan()["plan"]
    assert {"source", "read_at", "five_hour", "seven_day", "filler", "origin", "first_reading"} <= set(p)
    assert p["source"] in ("reading", "estimate", "limit", "unknown") and p["read_at"]
    assert world.run("status", "--json").json()["plan"] == p


def test_a_stale_reading_without_calibration_is_unknown_without_origin_ac_262_2(world):  # AC-262.2
    _plan_world(world)
    _both(world, 3 * H, 3 * H, HEADLESS, HEADLESS)
    tape(world, (world.now - 2 * H, 10_000_000))
    p = world.plan()["plan"]
    assert p["source"] == "unknown" and p["origin"] is None and p["first_reading"] is False
    assert f"plan usage: unknown ({UNKNOWN_TEXT[len('plan usage unknown ('):]}" in world.run("plan").out


# ---------------- AC-262.8: the first unit without a reading ----------------

def test_with_no_reading_one_unit_is_ready_and_the_others_wait_for_the_first_reading_ac_262_8(world):  # AC-262.8
    _plan_world(world)
    doc = world.plan()
    p = doc["plan"]
    assert p["first_reading"] is True and p["source"] == "unknown" and p["origin"] is None and p["hold"] is None
    assert p["five_hour"]["used"] is None and p["seven_day"]["used"] is None
    assert doc["starts"]["allowed"] is True and doc["starts"]["text"] is None
    cands = [c for c in doc["candidates"] if c["item"] in ("#1", "#2", "#3")]
    ready = [c for c in cands if c["verdict"] == "ready"]
    held = [c for c in cands if c["verdict"] == "held"]
    assert len(ready) == 1 and len(held) == 2
    assert all(c["reason"] == "budget" and c["detail"] == FIRST_HELD for c in held), held
    for cmd in ("plan", "status"):
        out = world.run(cmd).out
        assert out.count(f"held: {FIRST_HELD}") == 2, out
    assert FIRST_TEXT in world.run("plan").out.splitlines()
    assert FIRST_TEXT in world.run("status").out.splitlines()
    assert world.run("status", "--json").json()["plan"]["first_reading"] is True


def test_with_no_reading_a_cycle_starts_one_unit_and_never_a_second_ac_262_8(world):  # AC-262.8
    _plan_world(world)
    r = world.run("start", "--once")
    assert r.rc == 0 and "no starts" not in r.out, r
    assert len(world.calls()) == 1
    assert world.run("start", "--once").rc == 0 and len(world.calls()) == 1
    assert not [i for i in world.needs("--json").json()["items"] if i["kind"] == "budget"]


def test_as_soon_as_a_first_reading_exists_the_next_cycle_paces_by_it_ac_262_8(world):  # AC-262.8
    _plan_world(world)
    world.run("start", "--once")
    assert len(world.calls()) == 1
    _both(world, 1 * M, 1 * M, HEADLESS, HEADLESS, five=10, seven=30)
    doc = world.plan()
    assert doc["plan"]["first_reading"] is False and doc["plan"]["source"] == "reading"
    assert world.run("start", "--once").rc == 0
    assert len(world.calls()) == 2                                       # the band of AC-210.6 for 30 % used at 50 % of the week


def test_one_window_without_any_reading_is_still_the_first_reading_ac_262_8(world):  # AC-262.8
    _plan_world(world)
    put_readings(world, five=window(headless_point(world.now - 1 * M, 10, world.now + 3 * H)), seven=window(None))
    p = world.plan()["plan"]
    assert p["first_reading"] is True and p["source"] == "unknown"


def test_a_usage_limit_still_holds_when_there_is_no_reading_ac_262_8(world):  # AC-262.8
    _plan_world(world)
    put_limit(world, until=world.now + 2 * H)
    doc = world.plan()
    assert doc["plan"]["source"] == "limit" and doc["plan"]["first_reading"] is False and doc["starts"]["allowed"] is False
    assert world.run("start", "--once").rc == 0 and world.calls() == []


def test_a_stale_reading_without_a_calibration_keeps_the_starts_held_ac_262_8(world):  # AC-262.8
    _plan_world(world)
    _both(world, 3 * H, 3 * H, HEADLESS, HEADLESS, five=20, seven=20)
    tape(world, (world.now - 2 * H, 10_000_000))
    r = world.run("start", "--once")
    assert r.rc == 0 and f"no starts: {UNKNOWN_TEXT}" in r.out, r
    assert world.calls() == []
    assert world.plan()["plan"]["first_reading"] is False

