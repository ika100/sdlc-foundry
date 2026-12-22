"""Spec 265 t7: the claim store of the dispatcher (unit tests)."""
from __future__ import annotations

import datetime as dt
import subprocess

import dispatch_claims as dc
import dispatch_state as ds
import pytest

SLUG = "acme/shop-api"
NOW = dt.datetime(2026, 12, 22, 12, 0, 0)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(ds, "base", lambda slug: tmp_path / "base")
    monkeypatch.setattr(ds, "now", lambda: NOW)


def put(cid, **fields):
    rec = {"claim_id": cid, "claimed_at": fields.pop("claimed_at", NOW.isoformat()), "key": "issue-1", "unit": f"{cid}-u",
           "slot": 1, "status": "out", "lease_expires_at": (NOW + dt.timedelta(hours=1)).isoformat()}
    rec.update(fields)
    dc.update(SLUG, cid, lambda r: rec)


def test_update_load_and_order():
    put("b", claimed_at="2026-12-22T11:00:00")
    put("a", claimed_at="2026-12-22T10:00:00")
    assert [r["claim_id"] for r in dc.records(SLUG)] == ["a", "b"]
    assert dc.update(SLUG, "a", lambda r: r.update(pr="x"))["pr"] == "x"
    assert dc.load(SLUG, "a")["pr"] == "x" and dc.load(SLUG, "zz") is None


def test_live_excludes_expired_and_ended_ac_265_8():  # AC-265.8
    put("a")
    put("b", key="issue-2", lease_expires_at=(NOW - dt.timedelta(minutes=1)).isoformat())
    put("c", key="issue-3", status="landing", lease_expires_at=(NOW - dt.timedelta(hours=9)).isoformat())
    put("d", key="issue-4", status="done")
    assert sorted(r["claim_id"] for r in dc.live(SLUG)) == ["a", "c"]
    assert dc.live_key(SLUG, "issue-1") == "a" and dc.live_key(SLUG, "issue-2") is None
    assert dc.live_count(SLUG) == 1
    assert dc.held_keys(SLUG) == {"issue-1": "a", "issue-3": "c"}
    assert {r["status"] for r in dc.slot_rows(SLUG)} == {"running", "landing"}


def test_booking_units_and_unknown_today_ac_265_8():  # AC-265.8
    put("a", booked={"tokens": 5, "usd": None}, reported_at="t")
    put("b", key="issue-2", status="lost", ended_at=NOW.isoformat())
    put("c", key="issue-3", status="lost", ended_at=NOW.isoformat(), stale_reported=True)
    put("d", key="issue-4", status="lost", ended_at="2026-12-20T10:00:00")
    by = {u["unit"]: u["result"] for u in dc.booking_units(SLUG)}
    assert by["a-u"] == {"ended_at": "t", "tokens": 5, "cost_usd": None} and by["b-u"] is None
    assert dc.unknown_today(SLUG) == ["b-u"]


def test_last_end_and_new_id():
    put("a", status="escalated", claimed_at="2026-12-22T09:00:00")
    put("b", status="unfinished", claimed_at="2026-12-22T10:00:00")
    put("c", status="out", claimed_at="2026-12-22T11:00:00")
    assert dc.last_end(SLUG, "issue-1")["claim_id"] == "b" and dc.last_end(SLUG, "issue-9") is None
    assert dc.new_id("issue-1.2") != dc.new_id("issue-1.2") and dc.new_id("issue-1.2").startswith("issue-1-2-")


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(origin), str(work))
    _git(work, "checkout", "-q", "-b", "fix/x")
    commits = []
    for n in range(3):
        (work / f"f{n}").write_text(str(n))
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", f"c{n}")
        commits.append(_git(work, "rev-parse", "HEAD"))
    _git(work, "push", "-q", "origin", "fix/x")
    return work, origin, commits


def test_resume_commit_ac_265_4(repo):  # AC-265.4
    work, _, (c0, c1, c2) = repo
    assert dc.resume_commit(work, SLUG, "issue-1", c2) is None
    put("a", status="escalated", head_commit=c0, answer_commit=c1)
    assert dc.resume_commit(work, SLUG, "issue-1", c2) == c1              # the answer commit on top of the head
    assert dc.resume_commit(work, SLUG, "issue-1", c0) == c0              # the answer commit is not on origin
    dc.update(SLUG, "a", lambda r: r.update(answer_commit=None))
    assert dc.resume_commit(work, SLUG, "issue-1", c2) == c0


def test_checkout_clones_and_cleans_up_ac_265_4(repo):  # AC-265.4
    work, origin, (c0, c1, _) = repo
    _git(work, "remote", "set-url", "origin", str(origin))
    with dc.checkout(work, SLUG, "n1", "fix/x", c1) as co:
        assert _git(co, "rev-parse", "HEAD") == c1 and _git(co, "branch", "--show-current") == "fix/x"
        assert _git(co, "remote", "get-url", "origin") == str(origin)
        assert co.is_dir()
    assert not co.exists()
