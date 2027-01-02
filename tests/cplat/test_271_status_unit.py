"""Unit tests of the watchdog line and JSON field of `cplat dispatch status` and the plan text (spec 271, task t5)."""
import datetime as dt

import pytest

import dispatch_policy
import dispatch_state as ds
import dispatch_view as dv
import runs

SLUG = "acme/shop-api"
NOW = dt.datetime(2026, 12, 21, 12, 0, 0)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(ds, "now", lambda: NOW)
    monkeypatch.setattr(runs, "_safe_buffer", lambda: [])
    return tmp_path


def _watchdog(**extra):
    return {"idle": {"since": "2026-12-21T09:00:00", "need": {
                "id": "idle:acme/shop-api:1", "kind": "idle", "since": "2026-12-21T09:00:00Z", "reason": "idle: slots wait",
                "consequence": {"used": 1, "slots": 4, "waiting": ["spec-266", "spec-267"]}}},
            "slow": {"spec-265.1": {"id": "slow:1", "kind": "slow", "since": "2026-12-21T10:00:00Z", "reason": "slow: spec-265.1"}},
            "reminders": {"escalation:1": {"first": "2026-12-21T04:10:00", "count": 2, "last": None, "item": "#42", "kind": "escalation"},
                          "escalation:2": {"first": "2026-12-21T04:10:00", "count": 0, "last": None, "item": "#43", "kind": "escalation"}},
            **extra}


def test_status_has_no_line_and_an_empty_field_without_notices(home):
    doc = dv.status_doc(home, SLUG, dispatch_policy.load(home))
    assert doc["watchdog"] == []
    assert "watchdog:" not in dv.render_status(doc)


def test_status_lists_idle_slow_and_reminder_in_one_line(home):
    ds.update(SLUG, lambda st: st.update(watchdog=_watchdog()))
    doc = dv.status_doc(home, SLUG, dispatch_policy.load(home))
    lines = dv.render_status(doc).splitlines()
    assert [ln for ln in lines if ln.startswith("watchdog:")] == ["watchdog: idle spec-266, slow spec-265.1, reminder #42"]
    assert lines.index("watchdog: idle spec-266, slow spec-265.1, reminder #42") > lines.index("escalated today (0):")


def test_the_json_rows_carry_kind_item_since_and_text(home):
    ds.update(SLUG, lambda st: st.update(watchdog=_watchdog()))
    rows = dv.status_doc(home, SLUG, dispatch_policy.load(home))["watchdog"]
    assert rows == [
        {"kind": "idle", "item": "spec-266", "since": "2026-12-21T09:00:00Z", "text": "idle: slots wait"},
        {"kind": "slow", "item": "spec-265.1", "since": "2026-12-21T10:00:00Z", "text": "slow: spec-265.1"},
        {"kind": "reminder", "item": "#42", "since": "2026-12-21T04:10:00", "text": "reminder 2 of 3"}]


def test_a_reminder_shows_its_since_else_its_first(home):
    wd = _watchdog()
    wd["reminders"]["escalation:1"]["since"] = "2026-12-21T05:00:00"
    ds.update(SLUG, lambda st: st.update(watchdog=wd))
    rows = dv.status_doc(home, SLUG, dispatch_policy.load(home))["watchdog"]
    assert [r["since"] for r in rows if r["kind"] == "reminder"] == ["2026-12-21T05:00:00"]
    del wd["reminders"]["escalation:1"]["since"]
    ds.update(SLUG, lambda st: st.update(watchdog=wd))
    rows = dv.status_doc(home, SLUG, dispatch_policy.load(home))["watchdog"]
    assert [r["since"] for r in rows if r["kind"] == "reminder"] == ["2026-12-21T04:10:00"]


def test_plan_text_shows_the_watchdog_leaves_as_defaults(home):
    doc = dv.plan_doc(home, SLUG, dispatch_policy.load(home), [])
    text = dv.render_plan(doc)
    assert "watchdog.remind_after: 2h (default)" in text
    assert "watchdog.idle_after: 30m (default)" in text
