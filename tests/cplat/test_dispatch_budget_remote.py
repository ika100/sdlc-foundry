"""Spec 265, task t9: the claims of remote slots in the budget booking and in the machine's slot pool."""
from __future__ import annotations

import datetime as dt

import dispatch_budget as db
import dispatch_claims as dc
import dispatch_state as ds
import pytest
import run_slot

SLUG = "acme/shop-api"
NOW = dt.datetime(2026, 12, 22, 12, 0, 0)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)
    monkeypatch.delenv(run_slot.ENV, raising=False)
    monkeypatch.setattr(ds, "now", lambda: NOW)


def put(cid, **fields):
    rec = {"claim_id": cid, "claimed_at": NOW.isoformat(), "key": f"issue-{cid}", "unit": f"{cid}-u", "slot": 1, "status": dc.BUILDING,
           "lease_expires_at": (NOW + dt.timedelta(hours=1)).isoformat()}
    rec.update(fields)
    dc.update(SLUG, cid, lambda r: rec)


def test_a_reported_claim_is_booked_like_a_unit_ac_265_7():  # AC-265.7
    put("a", status="done", booked={"tokens": 700, "usd": 1.5}, reported_at="2026-12-22T11:00:00Z")
    usage = db.book(SLUG, [])
    assert (usage.used, usage.usd, usage.unknown, usage.unknown_usd) == (700, 1.5, [], [])
    assert db.book(SLUG, []).used == 700                                     # booked once


def test_a_lost_claim_books_zero_and_is_not_unknown_ac_265_8():  # AC_265.8
    put("b", status="lost", ended_at=NOW.isoformat())
    usage = db.book(SLUG, [])
    assert (usage.used, usage.usd, usage.unknown, usage.unknown_usd) == (0, 0.0, [], [])


def test_a_late_report_of_a_lost_claim_adds_its_usage_ac_265_8():  # AC-265.8
    put("c", status="lost", ended_at=NOW.isoformat())
    assert db.book(SLUG, []).used == 0
    dc.update(SLUG, "c", lambda r: r.update(booked={"tokens": 40, "usd": 0.1}, reported_at="t", stale_reported=True))
    assert db.book(SLUG, []).used == 40


def test_local_units_are_booked_as_before_ac_265_9(monkeypatch):  # AC-265.9
    monkeypatch.setattr(ds, "read_result", lambda wt: {"run_id": "r1", "ended_at": "x", "tokens": 100, "cost_usd": 0.2})
    assert db.book(SLUG, [{"unit": "issue-1.1", "worktree": "/nowhere"}]).used == 100


def test_building_claims_leave_the_pool_of_a_manual_run_ac_265_1(tmp_path, monkeypatch):  # AC-265.1
    monkeypatch.setattr(run_slot, "total", lambda repo: 2)
    monkeypatch.setattr(ds, "slug_of", lambda repo: SLUG)
    put("d")                                                                 # one building claim holds one of two slots
    with run_slot.held(tmp_path, "headless", wait=False) as n:
        assert n == 1
        with pytest.raises(run_slot.SlotBusy):
            monkeypatch.delenv(run_slot.ENV)
            with run_slot.held(tmp_path, "headless", wait=False):
                pass


def test_a_landing_claim_holds_no_build_slot_ac_265_8(tmp_path, monkeypatch):  # AC-265.8
    monkeypatch.setattr(run_slot, "total", lambda repo: 1)
    monkeypatch.setattr(ds, "slug_of", lambda repo: SLUG)
    put("e", status="landing")
    with run_slot.held(tmp_path, "headless", wait=False) as n:
        assert n == 1


def test_claims_beyond_the_pool_leave_no_slot_ac_265_1(tmp_path, monkeypatch):  # AC-265.1
    monkeypatch.setattr(run_slot, "total", lambda repo: 1)
    monkeypatch.setattr(ds, "slug_of", lambda repo: SLUG)
    put("f")
    with pytest.raises(run_slot.SlotBusy):
        with run_slot.held(tmp_path, "headless", wait=False):
            pass
