"""Spec 271 acceptance tests: the `watchdog:` policy keys and the `watchdog:` line of `cplat dispatch status` (AC-271.8).

Contract: design.md "Policy" (exact error lines, defaults, `plan` text) and "open_rows" (status line, `watchdog` JSON field).
"""
import pytest

import dispatch_policy as dp
from core import PlatformError
from dispatch_world import world  # noqa: F401  (fixture)

BASE = "budget:\n  tokens_per_day: 100\n"
FILE = ".platform/dispatch.yml"
DEFAULT = {"remind_after": "2h", "idle_after": "30m", "slow_factor": 2}


def load(tmp_path, extra):
    (tmp_path / ".platform").mkdir(exist_ok=True)
    (tmp_path / ".platform" / "dispatch.yml").write_text(BASE + extra)
    return dp.load(tmp_path)


def test_the_defaults_are_two_hours_thirty_minutes_and_factor_two(tmp_path):  # AC-271.8
    pol = load(tmp_path, "")
    assert pol.values.get("watchdog") == DEFAULT
    assert {"watchdog.remind_after", "watchdog.idle_after", "watchdog.slow_factor"} <= set(pol.defaulted)


def test_valid_values_at_the_minimum_are_accepted_and_kept(tmp_path):  # AC-271.8
    pol = load(tmp_path, "watchdog:\n  remind_after: 30m\n  idle_after: 10m\n  slow_factor: 1.5\n")
    assert pol.values["watchdog"] == {"remind_after": "30m", "idle_after": "10m", "slow_factor": 1.5}
    assert not {"watchdog.remind_after", "watchdog.idle_after", "watchdog.slow_factor"} & set(pol.defaulted)


def test_a_partial_mapping_keeps_the_other_defaults(tmp_path):  # AC-271.8
    pol = load(tmp_path, "watchdog:\n  idle_after: 1h\n")
    assert pol.values["watchdog"] == {**DEFAULT, "idle_after": "1h"}
    assert "watchdog.idle_after" not in pol.defaulted and "watchdog.remind_after" in pol.defaulted


REMIND = "a duration of at least 30m, like 2h or 90m"
IDLE = "a duration of at least 10m, like 30m or 1h"


@pytest.mark.parametrize("text, line", [
    ("remind_after: 20m", f"{FILE}: watchdog.remind_after: 20m is not allowed (allowed: {REMIND})"),
    ("remind_after: 120", f"{FILE}: watchdog.remind_after: 120 is not allowed (allowed: {REMIND})"),
    ("idle_after: 5m", f"{FILE}: watchdog.idle_after: 5m is not allowed (allowed: {IDLE})"),
    ("slow_factor: 1.4", f"{FILE}: watchdog.slow_factor: 1.4 is not allowed (allowed: a number >= 1.5)"),
    ("slow_factor: abc", f"{FILE}: watchdog.slow_factor: abc is not allowed (allowed: a number >= 1.5)"),
    ("frobnicate: 1", f"{FILE}: watchdog.frobnicate: unknown key (allowed: remind_after, idle_after, slow_factor)"),
])
def test_an_out_of_range_value_fails_with_the_key_named(tmp_path, text, line):  # AC-271.8
    with pytest.raises(PlatformError) as e:
        load(tmp_path, f"watchdog:\n  {text}\n")
    assert str(e.value) == line


def test_a_boolean_slow_factor_is_refused_naming_the_key(tmp_path):  # AC-271.8
    with pytest.raises(PlatformError) as e:
        load(tmp_path, "watchdog:\n  slow_factor: true\n")
    assert str(e.value).startswith(f"{FILE}: watchdog.slow_factor: ") and "is not allowed (allowed: a number >= 1.5)" in str(e.value)


@pytest.mark.parametrize("verb", ["plan", "status"])
def test_the_commands_fail_naming_the_key(world, verb):  # AC-271.8
    world.policy_text(BASE + "watchdog:\n  idle_after: 5m\n")
    r = world.run(verb)
    assert r.rc == 1 and "watchdog.idle_after" in r.err and r.err.startswith("ERROR:"), r


def test_plan_shows_the_three_keys_with_their_defaults(world):  # AC-271.8
    world.policy()
    out = world.run("plan").out
    for line in ("  watchdog.remind_after: 2h (default)", "  watchdog.idle_after: 30m (default)", "  watchdog.slow_factor: 2 (default)"):
        assert line in out.splitlines(), out
    world.policy(watchdog={"idle_after": "1h"})
    out = world.run("plan").out.splitlines()
    assert "  watchdog.idle_after: 1h" in out and "  watchdog.remind_after: 2h (default)" in out


# ---------------- the status line ----------------

def seed(world):
    world.policy()
    world.write_state(watchdog={
        "idle": {"since": "2026-12-21T09:00:00", "need": {
            "id": "idle:o/n:2026-12-21T09:00:00Z", "kind": "idle", "since": "2026-12-21T09:00:00Z",
            "reason": "idle: 1 of 4 slots used for 30 min while 1 items wait (spec-266: not started)",
            "consequence": {"used": 1, "slots": 4, "waiting": ["spec-266"]}}},
        "slow": {"spec-265.1": {"id": "slow:o/n:spec-265.1", "kind": "slow", "since": "2026-12-21T10:00:00Z",
                                "reason": "slow: spec-265.1 running 3.0 h in phase running (usual 1.0 h); log: /x"}},
        "reminders": {"escalation:o/n:42:1": {"first": "2026-12-21T04:10:00", "count": 1, "last": "2026-12-21T06:10:00",
                                               "item": "#42", "kind": "escalation"}},
        "log": [], "spans": []})


def test_status_says_nothing_without_open_watchdog_needs(world):  # AC-271.8
    world.policy()
    r = world.run("status")
    assert r.rc == 0 and not [ln for ln in r.lines if ln.startswith("watchdog:")]
    assert world.run("status", "--json").json().get("watchdog") == []


def test_status_lists_the_open_watchdog_needs_in_one_line(world):  # AC-271.8
    seed(world)
    r = world.run("status")
    assert r.rc == 0, r
    assert [ln for ln in r.lines if ln.startswith("watchdog:")] == ["watchdog: idle spec-266, slow spec-265.1, reminder #42"]


def test_status_json_carries_the_watchdog_rows(world):  # AC-271.8
    seed(world)
    rows = world.run("status", "--json").json().get("watchdog") or []
    assert [(r["kind"], r["item"]) for r in rows] == [("idle", "spec-266"), ("slow", "spec-265.1"), ("reminder", "#42")]
    assert all(isinstance(r["since"], str) and r["since"] and isinstance(r["text"], str) and r["text"] for r in rows)
    assert rows[2]["text"] == "reminder 1 of 3"
