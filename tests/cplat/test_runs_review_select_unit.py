"""Unit tests of runs_review_select (spec 287, t1): rule boundaries, the queue, the chain and the weekly count."""
import datetime

import pytest

import runs
import runs_review_select as sel


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))


def journey(wall=60.0, cost=5.0, platform=0, outcome="done"):
    rounds = [{"cause": "platform"}] * platform + [{"cause": "code"}]
    return {"run_id": "j", "kind": "journey", "outcome": outcome, "mode": "interactive",
            "journey": {"total": {"wall_minutes": wall}, "stages": [{"id": "1.build", "extra_rounds": rounds}]},
            "usage": {"totals": {"cost_usd": cost}}}


def none(_):
    return False


@pytest.mark.parametrize("kwargs, want", [
    ({"wall": 90.0}, None), ({"wall": 90.1}, "journey"),
    ({"cost": 14.0}, None), ({"cost": 14.01}, "journey"), ({"cost": "unknown"}, None),
    ({"platform": 0}, None), ({"platform": 1}, "journey"),
    ({"outcome": "abandoned"}, "journey"),
])
def test_journey_boundaries(kwargs, want):
    assert sel.select(journey(**kwargs), none) == want


@pytest.mark.parametrize("bench, want", [
    ({"outcome": "done", "benchmark": {"grade": None}}, None),
    ({"outcome": "done", "benchmark": {"grade": {"failing": [], "error": None}}}, None),
    ({"outcome": "done", "benchmark": {"grade": {"failing": ["t"], "error": None}}}, "benchmark"),
    ({"outcome": "done", "benchmark": {"grade": {"failing": [], "error": "x"}}}, "benchmark"),
    ({"outcome": "failed"}, "benchmark"),
])
def test_benchmark_rules(bench, want):
    assert sel.select({"kind": "benchmark", **bench}, none) == want


def test_headless_dedup_and_garbage():
    h = {"run_id": "h", "kind": "headless", "mode": "headless", "outcome": "escalated", "ships": ["s1"]}
    assert sel.select(h, lambda i: i == "s1") is None
    assert sel.select(h, none) == "headless-escalated"
    assert sel.select({"kind": "ship", "mode": "interactive", "outcome": "escalated"}, none) is None
    assert sel.select({"journey": 3, "kind": "journey", "outcome": "done", "usage": "x"}, none) is None
    assert "driven ship run s1 is reviewed instead" in sel.rule_text(h, lambda i: i == "s1")
    assert "not selected for review (AC-287.1)" in sel.rule_text({"run_id": "x", "kind": "ship"}, none)


def test_finish_queues_selected_runs_with_chain():
    parent = runs.start("headless", repo="acme/x", mode="headless")
    import os
    os.environ["CPLAT_RUN_PARENT"] = parent
    try:
        child = runs.start("benchmark", repo="acme/x")
    finally:
        del os.environ["CPLAT_RUN_PARENT"]
    runs.finish(child, "failed")
    ok = runs.start("benchmark", repo="acme/x")
    runs.finish(ok, "done")
    queue = sel.entries()
    assert set(queue) == {child}
    assert queue[child]["status"] == "pending" and queue[child]["rule"] == "benchmark"
    assert parent in queue[child]["chain"]
    assert sel.update(child, status="reviewed")["status"] == "reviewed"
    assert sel.update("nope", status="x") is None


def test_weekly_count_across_iso_week_boundary():
    sel.session_started("a", "2026-10-18T23:59:59Z")   # Sunday, week 42
    sel.session_started("b", "2026-10-19T00:00:00Z")   # Monday, week 43
    sel.session_started("b", "2026-10-22T10:00:00Z")
    sel.session_started("c", "2026-10-25T23:59:59Z")
    assert sel.sessions_this_week(datetime.datetime(2026, 10, 24, 12)) == 2
    assert sel.sessions_this_week("2026-10-18T12:00:00Z") == 1
    assert sel.sessions_this_week("garbage") == 0
