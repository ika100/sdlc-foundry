"""Unit tests of `retro_causes` (spec 287, AC-287.6, AC-287.7): the counts, the empty week and the public leak check."""
import retro_causes
import retro_report
from retro_world import SHOP, WEEK, build, records, run

FINDING = "the grader never counted the last todo item in the list"


def fail(name, ended, outcome="failed"):
    return run(name, ended, kind="benchmark", outcome=outcome, repo=SHOP)


def review(rec, status="reviewed", klass="wrong-result", reason=None, at=None, session="sess-x"):
    ok = status == "reviewed"
    return {"schema": 1, "followup": "review", "signature": "review", "run_id": rec["run_id"], "at": at or "2026-10-30T00:00:00Z",
            "run_ended_at": rec["ended_at"], "run_kind": rec["kind"], "rule": "benchmark", "status": status,
            "model": "haiku" if ok else None, "class": klass if ok else None, "evidence": f"{session} build" if ok else None,
            "finding": FINDING if ok else None, "reason": reason, "usage": None}


CUR = fail("c1", "2026-10-20T09:00:00Z")
CUR2 = fail("c2", "2026-10-21T09:00:00Z")
PREV = fail("p1", "2026-10-13T09:00:00Z")
UNREV = fail("u1", "2026-10-22T09:00:00Z")
NONE = fail("n1", "2026-10-23T09:00:00Z")
LIMIT = fail("l1", "2026-10-24T09:00:00Z")
ALL = [CUR, CUR2, PREV, UNREV, NONE, LIMIT]
REVIEWS = [review(CUR, session="sess-c1"), review(CUR2, klass="environment", session="sess-c2"), review(PREV, session="sess-p1"),
           review(UNREV, status="unreviewable", reason="transcript not found"),
           review(LIMIT, status="pending", reason="weekly limit")]


def test_counts_of_two_weeks_and_the_difference():
    sec = retro_causes.section(ALL, REVIEWS, WEEK)
    assert sec["classes"]["wrong-result"] == {"current": 1, "previous": 1, "diff": 0}
    assert sec["classes"]["environment"] == {"current": 1, "previous": 0, "diff": 1}
    assert sec["no_data"] is False and sec["reviewed"] == {"current": 2, "previous": 1}


def test_unreviewable_and_not_reviewed_are_counted_with_the_weekly_limit_marker():
    sec = retro_causes.section(ALL, REVIEWS, WEEK)
    assert sec["unreviewable"] == {"current": 1, "previous": 0}
    assert sec["not_reviewed"] == {"current": 2, "previous": 0}
    assert sec["not_reviewed_weekly_limit"] == {"current": 1, "previous": 0}


def test_a_week_without_reviews_has_no_data():
    sec = retro_causes.section(ALL, [], WEEK)
    assert sec["no_data"] is True
    assert retro_causes.render(sec, True).splitlines()[1] == "no data for this week"


def test_the_public_body_has_counts_and_ids_while_the_private_one_has_the_texts():
    sec = retro_causes.section(ALL, REVIEWS, WEEK)
    public, private = retro_causes.render(sec, True), retro_causes.render(sec, False)
    assert CUR["run_id"] in public and "wrong-result" in public
    for text in (FINDING, "sess-c1", "build"):
        assert text not in public and text in private
    assert f"- wrong-result {CUR['run_id']} sess-c1 build — {FINDING}" in private


def test_leaks_catches_a_finding_pasted_into_a_proposal():
    report = build(records() + ALL, followups=REVIEWS)
    assert retro_report.leaks("nothing private here", report) == []
    assert f"finding of run {CUR['run_id']}" in retro_report.leaks(f"Fix: {FINDING.upper()}", report)
    assert "session sess-c2" in retro_report.leaks("see sess-c2", report)
