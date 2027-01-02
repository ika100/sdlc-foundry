"""Spec 271 unit tests: `dispatch_watchdog` (settings, open_rows, digest_lines, state edges) beside the acceptance tests."""
import datetime as dt
import time

import pytest

import dispatch_cycle as dc
import dispatch_gate
import dispatch_policy as dp
import dispatch_state as ds
import dispatch_watchdog as dw

SLUG = "o/n"
ROW = {"item": "spec-266", "kind": "fix", "mode": "single"}


def at(hour, minute=0):
    return dt.datetime(2026, 12, 21, hour, minute)


class Clock:
    now = at(9)


@pytest.fixture()
def clock(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    (tmp_path / "repo" / ".platform").mkdir(parents=True)
    c = Clock()
    c.repo = tmp_path / "repo"
    c.now = at(9)
    monkeypatch.setattr(ds, "now", lambda: c.now)
    yield c
    monkeypatch.undo()
    time.tzset()


def run_check(clock, *, queue=(), held=(), free=3, why_not=None, units=(), policy=None):
    out = dc.CycleResult(queue=list(queue), held=list(held), why_not=why_not)
    ds.update(SLUG, lambda st: st.update(last_cycle={"queue": out.queue, "held": out.held,
                                                      "slots": {"total": 4, "running": 4 - free, "free": free}}))
    return dw.check(clock.repo, SLUG, policy or dp.load(clock.repo), out, dispatch_gate.Gate(why_not=why_not), list(units))


def test_settings_default_and_policy_values(clock):
    s = dw.settings(dp.load(clock.repo))
    assert (s.remind_after, s.idle_after, s.slow_factor) == (dt.timedelta(hours=2), dt.timedelta(minutes=30), 2.0)
    pol = dp.load(clock.repo)
    pol.values["watchdog"] = {"remind_after": "90m"}
    s = dw.settings(pol)
    assert s.remind_after == dt.timedelta(minutes=90) and s.idle_after == dt.timedelta(minutes=30)


def test_the_unit_history_entry_carries_the_mode():
    import inspect

    import dispatch_units
    assert '"mode": unit.get("mode")' in inspect.getsource(dispatch_units._end)


def test_waits_for_text_comes_first_in_the_reason(clock):
    row = {**ROW, "waits_for": {"text": "waits for spec-1"}}
    run_check(clock, queue=[row])
    clock.now = at(9, 30)
    [need] = run_check(clock, queue=[row])
    assert need["reason"].endswith("(spec-266: waits for spec-1)")


def test_the_idle_reason_takes_waits_for_from_the_waiting_rows():
    cycle = {"queue": [ROW], "held": [], "waiting": [{"item": ROW["item"], "waits_for": {"text": "waits for spec-1"}}]}
    [row] = dw._waiting(cycle)
    assert dw._reason(row, None, 0) == "waits for spec-1"


def test_an_item_not_in_waiting_keeps_not_started():
    cycle = {"queue": [ROW], "held": [], "waiting": [{"item": "other", "waits_for": {"text": "waits for x"}}]}
    [row] = dw._waiting(cycle)
    assert dw._reason(row, None, 0) == "not started"


def test_a_pace_band_only_names_the_reason_when_the_units_reach_it(clock):
    out = dc.CycleResult(queue=[ROW])
    gate = dispatch_gate.Gate(max_running=3)
    cycle = {"slots": {"total": 4, "free": 3}}
    assert dw._reason(ROW, gate, 1) == "not started"
    assert dw._reason(ROW, gate, 3) == "pace band (at most 3 running)"
    assert out.queue and cycle


def test_the_state_section_is_created_on_first_use_and_the_log_is_capped(clock):
    run_check(clock)
    assert ds.load(SLUG)["watchdog"] == {"idle": {"since": None, "need": None}, "slow": {}, "reminders": {}, "log": [], "spans": []}
    ds.update(SLUG, lambda st: st["watchdog"].update(log=[{"kind": "idle", "item": "x", "start": "2026-12-21T01:00:00",
                                                           "end": "2026-12-21T02:00:00"}] * 250))
    run_check(clock)
    assert len(ds.load(SLUG)["watchdog"]["log"]) == 200


def test_old_entries_are_pruned(clock):
    old = {"kind": "idle", "item": "x", "start": "2026-01-01T01:00:00", "end": "2026-01-01T02:00:00"}
    ds.update(SLUG, lambda st: st.update(watchdog={"idle": {}, "slow": {}, "reminders": {}, "log": [old], "spans": [old]}))
    run_check(clock)
    assert ds.load(SLUG)["watchdog"]["log"] == [] and ds.load(SLUG)["watchdog"]["spans"] == []


def test_a_paused_unit_keeps_its_open_slow_need(clock):
    unit = {"unit": "spec-1.1", "item": "spec-1", "key": "spec-1", "kind": "fix", "mode": "single", "status": "running",
            "started_at": at(1).isoformat(), "run_id": "r", "spec": "1-x", "log": "/l", "worktree": ""}
    clock.now = at(9)
    assert len(run_check(clock, units=[unit])) == 1
    assert len(run_check(clock, units=[{**unit, "status": "paused"}])) == 1
    assert ds.load(SLUG)["watchdog"]["log"] == []


def test_open_rows_and_digest_lines_accept_the_state_or_its_section(clock):
    need = {"id": "idle:o/n:x", "kind": "idle", "since": "2026-12-21T09:00:00Z", "reason": "idle: r",
            "consequence": {"used": 1, "slots": 4, "waiting": ["spec-266", "spec-267"]}}
    slow = {"id": "slow:o/n:u.1", "kind": "slow", "since": "2026-12-21T09:10:00Z", "reason": "slow: r"}
    section = {"idle": {"since": "2026-12-21T09:00:00", "need": need}, "slow": {"u.1": slow},
               "reminders": {"a": {"first": "x", "count": 2, "last": "y", "item": "#42", "kind": "stuck", "since": "2026-12-21T08:00:00Z"},
                             "b": {"first": "x", "count": 0, "last": None, "item": "#43", "kind": "stuck"}},
               "log": [], "spans": []}
    rows = dw.open_rows({"watchdog": section})
    assert [(r["kind"], r["item"]) for r in rows] == [("idle", "spec-266"), ("slow", "u.1"), ("reminder", "#42")]
    assert rows[2]["text"] == "reminder 2 of 3" and rows == dw.open_rows(section)
    assert dw.open_rows({}) == []
    assert dw.digest_lines({"watchdog": section}, at(0), at(10)) == [
        "idle spec-266: 2026-12-21 09:00 to open (1.0 h)",
        "slow u.1: 2026-12-21 09:10 to open (0.8 h)",
        "slots idle while work waited: 1.0 h"]
    assert dw.digest_lines({}, None, at(10)) == []
