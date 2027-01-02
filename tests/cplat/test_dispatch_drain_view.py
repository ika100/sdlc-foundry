"""Module-level tests of the drain view in dispatch_drain (spec 302): current, ended units, their lines, the time format, the notice item."""
import datetime as dt

import pytest

import dispatch_drain as dd
import dispatch_state as ds

SLUG = "acme/shop-api"
NOW = dt.datetime(2026, 11, 10, 12, 0, 0)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(ds, "now", lambda: NOW)
    return tmp_path


def _utc(local: dt.datetime) -> str:
    return local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _entry(unit, item, outcome, ended_at, reason=None):
    return {"unit": unit, "item": item, "kind": "fix", "outcome": outcome, "reason": reason, "started_at": "2026-11-10T08:00:00",
            "ended_at": ended_at}


def _drain(written=None, since=None, **extra):
    def go(st):
        st["steering"]["paused"] = "drain"
        st["drain"] = {"since": since or _utc(dt.datetime(2026, 11, 10, 10, 0, 0)), "written": written}
        st.update(extra)
    ds.update(SLUG, go)


def _history(*entries):
    ds.update(SLUG, lambda st: st["history"].extend(entries))


@pytest.mark.parametrize("outcome,reason,how", [
    ("done", None, "shipped"),
    ("escalated", "3 CI fix rounds", "escalated: 3 CI fix rounds"),
    ("stuck", "ended\ntwice", "escalated: ended twice"),
    ("lost", None, "failed: lost"),
    ("failed", "no   progress", "failed: no progress"),
])
def test_how_maps_the_outcome_and_makes_the_reason_one_line(home, outcome, reason, how):
    _drain()
    _history(_entry("issue-1.1", "#1", outcome, "2026-11-10T11:00:00", reason))
    [e] = dd.ended(SLUG, dd.current(SLUG).since)
    assert e.how == how
    assert e.line == f"  issue-1.1 #1 {how}"


def test_the_reason_is_cut_at_300_characters(home):
    _drain()
    _history(_entry("issue-1.1", "#1", "failed", "2026-11-10T11:00:00", "x" * 500))
    [e] = dd.ended(SLUG, dd.current(SLUG).since)
    assert len(e.reason) == 300


def test_ended_keeps_the_entries_at_or_after_since_in_history_order(home):
    _drain(since=_utc(dt.datetime(2026, 11, 10, 10, 0, 0)))
    _history(_entry("a.1", "#1", "done", "2026-11-10T09:59:59"), _entry("b.1", "#2", "done", "2026-11-10T10:00:00"),
             _entry("c.1", "#3", "lost", "2026-11-10T11:30:00"), _entry("d.1", "#4", "done", None), _entry("e.1", "#5", "done", "garbage"))
    assert [e.unit for e in dd.ended(SLUG, dd.current(SLUG).since)] == ["b.1", "c.1"]


def test_counts_tally_shipped_escalated_and_failed(home):
    _drain()
    _history(_entry("a.1", "#1", "done", "2026-11-10T11:00:00"), _entry("b.1", "#2", "stuck", "2026-11-10T11:01:00"),
             _entry("c.1", "#3", "lost", "2026-11-10T11:02:00"), _entry("d.1", "#4", "done", "2026-11-10T11:03:00"))
    assert dd.counts(dd.ended(SLUG, dd.current(SLUG).since)) == (2, 1, 1)


def test_current_is_none_without_a_drain_and_after_a_plain_pause(home):
    assert dd.current(SLUG) is None
    ds.update(SLUG, lambda st: st["steering"].update(paused="all"))
    assert dd.current(SLUG) is None


def test_current_shows_since_and_when_the_drain_is_over(home):
    _drain(written="2026-11-10T11:00:00Z")
    drain = dd.current(SLUG)
    assert drain is not None and drain.over_at == "2026-11-10T11:00:00Z"


def test_when_has_the_time_today_and_the_date_in_front_on_another_day(home):
    today = _utc(dt.datetime(2026, 11, 10, 9, 5, 0))
    other = _utc(dt.datetime(2026, 11, 9, 23, 30, 0))
    assert dd.when(today, now=NOW) == "09:05"
    assert dd.when(other, now=NOW) == "2026-11-09 23:30"
    assert dd.when(today) == "09:05"


def test_notice_item_is_none_while_the_drain_is_not_over_and_after_a_plain_pause(home):
    assert dd.notice_item(SLUG) is None
    _drain(written=None)
    assert dd.notice_item(SLUG) is None
    ds.update(SLUG, lambda st: st["steering"].update(paused="all"))
    assert dd.notice_item(SLUG) is None


def test_notice_item_of_a_drain_that_is_over(home):
    since = _utc(dt.datetime(2026, 11, 10, 10, 0, 0))
    over = _utc(dt.datetime(2026, 11, 10, 11, 45, 0))
    _drain(written=over, since=since)
    _history(_entry("a.1", "#1", "done", "2026-11-10T11:00:00"), _entry("b.1", "#2", "escalated", "2026-11-10T11:10:00", "red"))
    item = dd.notice_item(SLUG)
    assert item == {
        "id": f"drained:{SLUG}:{since}", "kind": "drained",
        "reason": f"drained: {SLUG}: no unit runs since 11:45 (1 shipped, 1 escalated, 0 failed)",
        "detail": "  a.1 #1 shipped\n  b.1 #2 escalated: red", "since": over, "stage": "Build", "cwd_repo": SLUG,
        "object": {"type": "repo", "repo": SLUG, "spec": None, "run_id": None},
    }


def test_notice_item_of_an_empty_drain_says_so(home):
    _drain(written=_utc(dt.datetime(2026, 11, 10, 11, 45, 0)))
    item = dd.notice_item(SLUG)
    assert item is not None and item["detail"] == "no unit ended during the drain"
    assert "(0 shipped, 0 escalated, 0 failed)" in item["reason"]
