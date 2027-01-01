"""Spec 296 acceptance tests: `cplat platform runs report` and the weekly retro count the frozen-test approvals applied from
recorded answers, with the questions asked and the answers rejected (AC-296.8).

Seams: `runs_report.aggregate` / `runs_report.render_text` on run records as the run store holds them (`deferred_test_refusals` items
with `person_only`, `approved_test_diffs` items with `kind: "answer"`, `frozen-test-answer` follow-up lines) and `retro_report.build`
/ `retro_report.render_text` for one week. Contract: design.md, section `cplat platform runs report` and Weekly retro.
"""
import retro_report
import runs_report
from retro_world import RID, WEEK, build as retro_build, records as retro_records
from test_239_report import ENDED, OLD_ENDED, agg
from test_runs_report import esc, rec

SPEC_A = "007-price-alerts"
FILE_A = "tests/test_alerts.py"
FILE_B = "tests/test_hooks.py"
LINE = "frozen-test approvals applied from recorded answers: 1 (asked 2, rejected 1)"
ZERO = "frozen-test approvals applied from recorded answers: 0 (asked 0, rejected 0)"
COUNTS = {"applied": 1, "asked": 2, "rejected": 1}


def refusal(file, sha, person=True):
    return {"file": file, "task": "t2", "reason": "adds a skip", "at": ENDED, "sha256": sha * 64, "proposed": "p", "diff": "d",
            "spec": SPEC_A, "person_only": person, "lines": "15", "question": "q", "blob": None, "proposal": None}


def applied(file, sha, kind="answer"):
    return {"file": file, "task": "t2", "reason": "answer of 2026-10-22: approve", "kind": kind, "sha256": sha * 64, "lines": "15", "at": ENDED}


def stop(run_id, *refusals):
    return rec(run_id, ENDED, outcome="escalated", spec=SPEC_A, escalation=esc("tests/test_alerts.py: frozen acceptance test change refused", "decision"),
               deferred_test_refusals=list(refusals))


def answered(run_id, file, sha, verdict, at, spec=SPEC_A):
    return {"schema": 1, "followup": "frozen-test-answer", "signature": f"frozen-answer:{file}:{sha * 64}", "run_id": run_id, "at": at,
            "repo": "acme/a", "spec": spec, "file": file, "sha256": sha * 64, "verdict": verdict}


def dataset():
    records = [
        stop("a1", refusal(FILE_A, "a"), refusal(FILE_B, "b")),
        stop("a2", refusal(FILE_A, "a")),                                  # the same file and content in another run: one question
        stop("a3", refusal(FILE_B, "c", person=False)),                    # a refusal an answer settles: not asked of the person
        rec("b1", ENDED, spec=SPEC_A, approved_test_diffs=[applied(FILE_A, "a"), applied(FILE_B, "b", kind="tightened")]),
        rec("b2", ENDED, spec=SPEC_A, approved_test_diffs=[applied(FILE_A, "a")]),         # the same approval again: counted once
        rec("old", OLD_ENDED, spec=SPEC_A, approved_test_diffs=[applied(FILE_B, "b")]),    # outside the window
        rec("none", ENDED),
    ]
    followups = [
        answered("a1", FILE_A, "a", "reject", "2026-10-22T11:00:00Z"),
        answered("a2", FILE_A, "a", "reject", "2026-10-22T12:00:00Z"),      # the same content: counted once
        answered("a1", FILE_B, "b", "approve", "2026-10-22T11:00:00Z"),     # an approve is no rejection
        answered("a1", FILE_B, "z", "reject", "2026-07-01T11:00:00Z"),      # outside the window
    ]
    return records, followups


def test_the_counts_are_distinct_per_file_and_content_ac_296_8():  # AC-296.8
    assert agg(*dataset()).get("frozen_test_recorded_approvals") == COUNTS


def test_the_text_line_has_the_counts_ac_296_8():  # AC-296.8
    assert LINE in runs_report.render_text(agg(*dataset())).splitlines()


def test_the_line_comes_right_after_the_frozen_test_decisions_ac_296_8():  # AC-296.8
    lines = runs_report.render_text(agg(*dataset())).splitlines()
    first = next(i for i, ln in enumerate(lines) if ln.startswith("frozen-test decisions:"))
    assert lines[first + 1] == LINE


def test_without_any_record_the_counts_are_zero_and_the_line_is_printed_ac_296_8():  # AC-296.8
    out = agg([rec("r1", ENDED)])
    assert out.get("frozen_test_recorded_approvals") == {"applied": 0, "asked": 0, "rejected": 0}
    assert ZERO in runs_report.render_text(out).splitlines()


def test_the_key_follows_the_frozen_test_decisions_ac_296_8():  # AC-296.8
    keys = list(agg(*dataset()))
    assert keys[keys.index("frozen_test_decisions") + 1] == "frozen_test_recorded_approvals"


def test_the_line_is_one_function_of_the_counts_ac_296_8():  # AC-296.8
    assert runs_report.recorded_approvals_line(COUNTS) == LINE


def test_an_answer_followup_is_no_filed_issue_ac_296_8():  # AC-296.8
    records, followups = dataset()
    filed = agg(records, followups)["filed"]
    assert filed == {"new": 0, "+1": 0, "suppressed": 0, "pending": 0}


def test_an_older_record_without_the_new_keys_is_not_counted_ac_296_8():  # AC-296.8
    old = {"file": FILE_A, "task": "t2", "reason": "adds a skip", "at": ENDED, "sha256": "a" * 64, "proposed": "p", "diff": "d", "spec": SPEC_A}
    out = agg([stop("o1", old), rec("o2", ENDED, approved_test_diffs=[{"file": FILE_A, "task": "t2", "reason": "r"}])])
    assert out.get("frozen_test_recorded_approvals") == {"applied": 0, "asked": 0, "rejected": 0}


# ---------------- the weekly retro ----------------

def week():
    recs = retro_records()
    for r in recs:
        if r["run_id"] == RID("c1"):
            r["deferred_test_refusals"] = [refusal(FILE_A, "a"), refusal(FILE_B, "b")]
            r["approved_test_diffs"] = [applied(FILE_A, "a")]
        if r["run_id"] == RID("p1"):                                       # the week before: not counted
            r["deferred_test_refusals"] = [refusal(FILE_A, "d")]
    return recs


def test_the_weekly_retro_counts_its_own_week_ac_296_8():  # AC-296.8
    followups = [answered(RID("c1"), FILE_A, "a", "reject", "2026-10-22T11:00:00Z")]
    report = retro_build(week(), week=WEEK, followups=followups)
    assert report.get("frozen_test_recorded_approvals") == COUNTS | {"asked": 2}


def test_the_weekly_retro_text_shows_the_same_line_ac_296_8():  # AC-296.8
    followups = [answered(RID("c1"), FILE_A, "a", "reject", "2026-10-22T11:00:00Z")]
    lines = retro_report.render_text(retro_build(week(), week=WEEK, followups=followups)).splitlines()
    assert LINE in lines
    assert lines[lines.index(LINE) - 1].startswith("spec corrections:")


def test_an_older_report_without_the_key_prints_no_line_ac_296_8():  # AC-296.8
    report = retro_build(week(), week=WEEK)
    assert "frozen_test_recorded_approvals" in report
    report.pop("frozen_test_recorded_approvals")
    assert not any(ln.startswith("frozen-test approvals applied") for ln in retro_report.render_text(report).splitlines())
