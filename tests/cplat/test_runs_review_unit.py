"""Unit tests of `runs_review` (spec 287): the store and the reviewer session are faked."""
import json

import pytest

import runs
import runs_review
import runs_review_select as select
import runs_review_session as session
import runs_store
from review_world import ENDED, NOW, SID, bench_rec, cli, ledger, put, review_files, text
from test_runs import buffered_lines, clock, mem, store  # noqa: F401  (fixtures)


@pytest.fixture()
def fake(store, clock, monkeypatch):  # noqa: F811
    """The clock at NOW and a reviewer session that answers `wrong-result` and logs its calls."""
    clock.set(NOW)
    monkeypatch.delenv("CPLAT_REVIEW", raising=False)
    box = type("Box", (), {"calls": [], "result": session.Accepted("wrong-result", f"{SID} unphased", "it failed", 10, 0.02),
                           "store": store})()

    def review_session(entry, model, *, timeout_s=600):
        box.calls.append((entry["run_id"], model))
        return box.result

    monkeypatch.setattr(session, "review_session", review_session)
    return box


def test_a_follow_up_sits_on_the_day_the_run_ended():
    line = {"followup": "review", "signature": "review", "run_id": "r1", "at": "2026-10-25T01:00:00Z", "run_ended_at": ENDED}
    assert runs_store.record_path(line).startswith("runs/2026/10/24/r1.review.")
    assert runs_store.record_path({**line, "run_ended_at": None}).startswith("runs/2026/10/25/")


def test_a_review_is_stored_and_the_queue_entry_follows(fake, capsys):
    run_id = put(fake.store, bench_rec())
    assert cli("review", run_id) == 0
    (stored,) = review_files(fake.store).values()
    assert stored["status"] == "reviewed" and stored["usage"] == {"tokens": 10, "cost_usd": 0.02}
    assert stored["run_kind"] == "benchmark" and stored["rule"] == "benchmark" and stored["run_ended_at"] == ENDED
    entry = select.entries()[run_id]
    assert entry["status"] == "reviewed" and entry["class"] == "wrong-result"
    assert select.sessions_this_week(NOW) == 1


def test_an_unreviewable_run_starts_no_ledger_entry(fake, capsys):
    fake.result = session.Unreviewable("no session recorded")
    run_id = put(fake.store, bench_rec())
    assert cli("review", run_id) == 0
    assert select.sessions_this_week(NOW) == 0
    assert "review %s: unreviewable (no session recorded)" % run_id in text(capsys)


@pytest.mark.parametrize("result, why", [(session.Failed("reviewer timed out after 10 min"), "reviewer timed out after 10 min"),
                                          (session.Rejected("no finding"), "answer rejected: no finding")])
def test_a_failed_or_rejected_session_stores_nothing_and_stays_pending(fake, capsys, result, why):
    fake.result = result
    run_id = put(fake.store, bench_rec())
    assert cli("review", run_id) == 1
    assert f"review {run_id}: pending ({why})" in text(capsys)
    assert review_files(fake.store) == {} and select.entries()[run_id]["status"] == "pending"
    assert select.sessions_this_week(NOW) == 1                       # the session did start


def test_the_weekly_limit_stores_a_marker_and_starts_nothing(fake, capsys):
    ledger([(f"seed-{i}", "2026-10-22T10:00:00Z") for i in range(20)])
    run_id = put(fake.store, bench_rec())
    assert cli("review", run_id) == 1
    assert fake.calls == []
    (stored,) = review_files(fake.store).values()
    assert stored["status"] == "pending" and stored["reason"] == "weekly limit" and stored["model"] is None


def test_the_weekly_limit_never_overwrites_a_stored_review(fake, capsys):
    run_id = put(fake.store, bench_rec())
    assert cli("review", run_id) == 0
    ledger([(f"seed-{i}", "2026-10-22T10:00:00Z") for i in range(20)])
    assert cli("review", run_id, "--again") == 1
    (stored,) = review_files(fake.store).values()
    assert stored["status"] == "reviewed"


def test_again_overwrites_the_same_path(fake):
    run_id = put(fake.store, bench_rec())
    assert cli("review", run_id) == 0
    (first,) = review_files(fake.store)
    fake.result = session.Accepted("spec-gap", f"{SID} unphased", "unclear", None, None)
    assert cli("review", run_id, "--again") == 0
    files = review_files(fake.store)
    assert list(files) == [first] and files[first]["class"] == "spec-gap" and files[first]["usage"] is None


@pytest.mark.parametrize("why", ["unset", "public", "unreachable"])
def test_a_review_is_buffered_when_the_store_cannot_take_it(fake, monkeypatch, why):
    run_id = put(fake.store, bench_rec())
    if why == "public":
        fake.store.vis = "public"
    elif why == "unreachable":
        fake.store.reachable = False
    else:
        monkeypatch.delenv("CPLAT_RUNS_REPO")
    entry = {"run_id": run_id, "kind": "benchmark", "rule": "benchmark", "ended_at": ENDED, "sessions": [SID], "steps": [], "status": "pending"}
    out = runs_review.review_one(entry, "haiku", False)
    assert out.state == "reviewed"
    (line,) = [ln for ln in buffered_lines() if ln.get("followup") == "review"]
    assert line["run_id"] == run_id and line["status"] == "reviewed"
    assert not review_files(fake.store)


def test_pending_reviews_go_oldest_first(fake, capsys):
    for name, ended in (("b2", "2026-10-24T11:30:00Z"), ("b1", "2026-10-24T10:30:00Z")):
        put(fake.store, bench_rec(name, ended=ended))
        assert cli("review", "20261024T" + ended[11:].replace(":", "") + "-" + name.rjust(8, "0")) == 0
    for run_id in list(select.entries()):
        select.update(run_id, status="pending")
    fake.calls.clear()
    assert cli("review", "--pending") == 0
    assert [c[0] for c in fake.calls] == sorted(c[0] for c in fake.calls)
    assert "reviewed 2, unreviewable 0, pending 0" in text(capsys)


def test_the_refusal_names_the_rule_and_the_missing_run_is_an_error(fake, capsys):
    run_id = put(fake.store, bench_rec(outcome="done"))
    assert cli("review", run_id) == 1
    assert "was not selected for review (AC-287.1)" in text(capsys)
    assert cli("review", "20261024T000000Z-00000000") == 1
    assert "not found on this machine or in the run store" in text(capsys)
    assert fake.calls == []


def test_a_bad_model_and_bad_arguments_are_refused(fake, capsys):
    assert cli("review", "x", "--model", "gpt") == 1
    assert cli("review") == 1
    assert cli("review", "x", "--pending") == 1
    assert cli("review", "--pending", "--again") == 1


def test_after_prints_nothing_when_the_review_is_off(fake, monkeypatch):
    run_id = put(fake.store, bench_rec())
    assert cli("review", run_id) == 0
    select.update(run_id, status="pending")
    monkeypatch.setenv("CPLAT_REVIEW", "off")
    assert runs_review.after(run_id) is None
    assert fake.calls == [(run_id, "haiku")]


def test_after_reviews_the_pending_runs_of_the_tree_and_never_raises(fake, monkeypatch):
    child = put(fake.store, bench_rec("c1"))
    assert cli("review", child) == 0
    select.update(child, status="pending", chain=["root-1"])
    assert runs_review.after("other") is None
    assert runs_review.after("root-1") == f"review: {child} wrong-result"

    def boom(*a, **kw):
        raise RuntimeError("x")
    select.update(child, status="pending")
    monkeypatch.setattr(runs_review, "review_one", boom)
    assert runs_review.after(child) == f"review: {child} pending (review error: RuntimeError)"
    monkeypatch.setattr(runs_review, "_pending", boom)
    assert runs_review.after(child) == f"review: {child} pending (review error: RuntimeError)"


def test_the_review_line_is_plain_json(fake):
    run_id = put(fake.store, bench_rec())
    assert cli("review", run_id) == 0
    (stored,) = review_files(fake.store).values()
    assert json.dumps(stored)
