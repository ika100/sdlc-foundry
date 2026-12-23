"""Spec 265 t15: `dispatch_report_claim.report` (checks, booking, stale reports, repeats)."""
import datetime as dt
import json

import pytest

import dispatch_claims as dc
import dispatch_report_claim as rc
import dispatch_state as ds
import runs
from dispatch_world import world  # noqa: F401  (fixture)

SLUG = "acme/shop-api"
CID = "issue-1.1-aaaaaaaa"
TOKENS = {"input": 1000, "output": 200, "cache_read": 0, "cache_write": 0}


@pytest.fixture()
def env(world):
    world._patch_clock()
    world.policy(slots=2, budget={"tokens_per_day": 20_000_000})
    world.issue(1)
    return world


def put(env, **fields):
    started = env.now
    rec = {"schema": 1, "claim_id": CID, "unit": "issue-1.1", "key": "issue-1", "item": "#1", "kind": "fix", "mode": "single",
           "branch": "fix/issue-1", "spec": None, "tracks": [], "issues": [1], "slot": 1, "run_id": None, "admission_value": "v1",
           "claimed_at": started.isoformat(timespec="seconds"), "status": "out",
           "lease_expires_at": (started + dt.timedelta(hours=6)).isoformat(timespec="seconds"), "pr": None, "head_commit": None}
    rec.update(fields)
    dc.update(SLUG, CID, lambda r: rec)


def doc(**over):
    out = {"schema": 1, "claim_id": CID, "unit": "issue-1.1", "admission_value": "v1", "outcome": "done", "head_commit": None,
           "pull_request": None, "usage": {"tokens": TOKENS, "by_model": {}, "model": None, "cost_usd": 2.0, "complete": True},
           "readings": None, "reset_at": None, "escalation": None, "run_record": [],
           "ended_at": "2026-11-10T13:00:00+00:00"}
    out.update(over)
    return out


def send(env, content, capsys):
    path = env.tmp / "outcome.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content))
    code = rc.report(env.repo, path)
    return code, capsys.readouterr()


def test_not_json_and_wrong_schema_are_refused_without_a_write(env, capsys):
    put(env)
    code, got = send(env, "{ nope", capsys)
    assert code == 1 and "malformed outcome: not valid JSON" in got.err
    code, got = send(env, doc(schema=2), capsys)
    assert code == 1 and "outcome schema 2 is not supported (expected 1)" in got.err
    assert dc.load(SLUG, CID)["status"] == "out" and "booked" not in dc.load(SLUG, CID)


def test_unknown_claim_then_admission_value(env, capsys):
    put(env)
    code, got = send(env, doc(claim_id="issue-9.1-deadbeef"), capsys)
    assert code == 1 and f"unknown claim issue-9.1-deadbeef for {SLUG}" in got.err
    code, got = send(env, {k: v for k, v in doc().items() if k != "admission_value"}, capsys)
    assert code == 1 and "admission_value: missing" in got.err
    code, got = send(env, doc(admission_value="other"), capsys)
    assert code == 1 and f"admission value of {CID} does not match its claim" in got.err
    assert dc.load(SLUG, CID)["status"] == "out"


def test_a_valid_done_books_releases_and_ends(env, capsys):
    put(env)
    code, got = send(env, doc(run_record=[{"run_id": "r-1", "kind": "headless"}]), capsys)
    assert code == 0 and f"reported {CID}: done" in got.out
    rec = dc.load(SLUG, CID)
    assert rec["status"] == "done" and rec["booked"] == {"tokens": 1200, "usd": 2.0} and rec["reported_at"]
    assert "r-1" in [r.get("run_id") for r in runs._read_buffer()]
    assert ds.load(SLUG)["ledger"][ds.today()]["usd"]["issue-1.1"] == pytest.approx(2.0)


def test_a_second_report_is_acknowledged_and_books_nothing(env, capsys):
    put(env)
    assert send(env, doc(), capsys)[0] == 0
    before = ds.load(SLUG)["ledger"]
    code, got = send(env, doc(), capsys)
    assert code == 0 and f"already reported: {CID}" in got.out and ds.load(SLUG)["ledger"] == before


def test_incomplete_usage_books_unknown(env, capsys):
    put(env)
    usage = {"tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}, "by_model": {}, "model": None,
             "cost_usd": None, "complete": False}
    assert send(env, doc(usage=usage), capsys)[0] == 0
    assert dc.load(SLUG, CID)["booked"] == {"tokens": None, "usd": None}


def test_a_lost_claim_books_and_changes_no_item(env, capsys):
    put(env, status="lost", ended_at=ds.stamp())
    code, got = send(env, doc(outcome="escalated", escalation={"cause": "decision", "reason": "late"}), capsys)
    assert code == 3 and f"stale claim {CID}: usage booked, outcome ignored" in got.out
    rec = dc.load(SLUG, CID)
    assert rec["status"] == "lost" and rec["stale_reported"] is True and rec["booked"]["tokens"] == 1200
    assert "needs-decision" not in env.labels_of(1)
    code, got = send(env, doc(), capsys)
    assert code == 0 and f"already reported: {CID}" in got.out
