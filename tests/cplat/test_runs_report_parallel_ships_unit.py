"""Unit tests of runs_report.aggregate_parallel_ships (spec 270, AC-270.9)."""
import datetime as dt
import time

import pytest

import runs_report

SLUG = "acme/app"
NOW = dt.datetime(2026, 12, 22, 12, 0, 0, tzinfo=dt.timezone.utc)


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def ship(rid, spec, start, end, outcome="done"):
    return {"run_id": rid, "kind": "dispatch", "repo": SLUG, "spec": spec, "started_at": start, "ended_at": end,
            "outcome": outcome, "dispatch": {"kind": "ship", "unit": "u"}}


def wait(reason, start, end, repo=SLUG):
    return {"followup": "dispatch-wait", "reason": reason, "repo": repo, "from": start, "to": end}


def run(kept, followups=(), since=1, repo=SLUG):
    days = runs_report.aggregate_parallel_ships(kept, list(followups), since_days=since, repo=repo, now=NOW)["days"]
    return {d["day"]: d for d in days}


def test_two_overlapping_ships_give_a_mean_of_two_over_their_shared_hours():
    kept = [ship("a", "1-a", "2026-12-21T08:00:00Z", "2026-12-21T10:00:00Z"),
            ship("b", "2-b", "2026-12-21T08:00:00Z", "2026-12-21T10:00:00Z")]
    assert run(kept)["2026-12-21"]["mean_running"] == 2.0


def test_shipped_counts_distinct_specs_and_done_only():
    kept = [ship("a", "1-a", "2026-12-21T08:00:00Z", "2026-12-21T09:00:00Z"),
            ship("b", "1-a", "2026-12-21T10:00:00Z", "2026-12-21T11:00:00Z"),
            ship("c", "2-b", "2026-12-21T10:00:00Z", "2026-12-21T11:00:00Z", outcome="escalated")]
    day = run(kept)["2026-12-21"]
    assert day["shipped"] == 1 and day["specs"] == ["1-a"]


def test_a_wait_across_midnight_is_split():
    day = run([], [wait("overlaps", "2026-12-21T22:00:00Z", "2026-12-22T01:30:00Z")])
    assert day["2026-12-21"]["waited_h"]["overlaps"] == 2.0 and day["2026-12-22"]["waited_h"]["overlaps"] == 1.5


def test_a_day_without_ships_shows_at_once_dash():
    agg = {"parallel_ships": {"days": list(run([]).values())}}
    text = "\n".join(runs_report._parallel_lines(agg["parallel_ships"]))
    assert "2026-12-21  shipped 0  at once –  waited ship-busy 0.0 h, overlaps 0.0 h" in text


def test_an_open_record_runs_until_now():
    kept = [{**ship("a", "1-a", "2026-12-22T10:00:00Z", None, outcome=None)}]
    assert run(kept)["2026-12-22"]["mean_running"] == 1.0


def test_the_repo_filter_applies_to_follow_ups():
    followups = [wait("ship-busy", "2026-12-21T08:00:00Z", "2026-12-21T09:00:00Z", repo="acme/other")]
    assert run([], followups)["2026-12-21"]["waited_h"]["ship-busy"] == 0.0
    assert run([], followups, repo=None)["2026-12-21"]["waited_h"]["ship-busy"] == 1.0
