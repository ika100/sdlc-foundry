"""Spec 239 acceptance tests: `cplat platform runs report` counts deferred test approvals and their share (AC-239.9).

Seams: `runs_report.aggregate` and `runs_report.render_text` on run records as the run store holds them (`deferred_test_approvals`
items, `deferred_test_refusals` items, `deferred-test-approval` follow-up lines). Contract: design.md, section Runs report.
"""
import runs_report
from test_runs_report import NOW, esc, rec

ENDED = "2026-10-22T10:00:00Z"
OLD_ENDED = "2026-07-01T10:00:00Z"                                          # outside the 30-day window


def item(file, rule="assertions kept", status="pending"):
    return {"file": file, "task": "t2", "rule": rule, "reason": "the defect", "answer": "" if rule == "assertions kept" else "yes",
            "diff": "+1/-1 lines; tests changed: test_a; assertion lines changed: 0", "red": "a" * 40, "sha256": "b" * 64,
            "status": status, "at": "2026-10-22T09:00:00Z"}


def follow(run_id, file, status, at):
    return {"schema": 1, "followup": "deferred-test-approval", "signature": f"deferred:{file}", "run_id": run_id, "at": at,
            "file": file, "status": status, "reason": "r", "ref": ""}


def agg(records, followups=()):
    return runs_report.aggregate(records, list(followups), malformed=0, buffered=0, since_days=30, repo=None, store="acme/runs", now=NOW)


def dataset():
    records = [
        rec("a1", ENDED, deferred_test_approvals=[item("f1"), item("f2", "answer")]),
        rec("b1", ENDED, deferred_test_approvals=[item("f3", status="reverted")]),
        rec("c1", ENDED, deferred_test_approvals=[item("f4")]),
        rec("old", OLD_ENDED, deferred_test_approvals=[item("fold")]),       # outside the window: not counted
        # an escalation on a refused test diff counts in the denominator; one without refusals does not
        rec("x1", ENDED, outcome="escalated", escalation=esc("tests/test_a.py: frozen acceptance test change refused", "decision"),
            deferred_test_refusals=[{"file": "tests/test_a.py", "task": "t2", "reason": "assertion lines changed", "at": ENDED}]),
        rec("x2", ENDED, outcome="escalated", escalation=esc("which database?", "decision")),
    ]
    followups = [follow("a1", "f2", "confirmed", "2026-10-22T11:00:00Z"),
                 follow("c1", "f4", "confirmed", "2026-10-22T11:00:00Z"), follow("c1", "f4", "reverted", "2026-10-22T12:00:00Z")]
    return records, followups


def test_the_counts_follow_the_newest_status_and_the_window_ac_239_9():  # AC-239.9
    data = agg(*dataset()).get("deferred_test_approvals")
    assert data == {"total": 4, "assertions_kept": 3, "answer": 1, "confirmed": 1, "reverted": 2, "pending": 1,
                    "refused_escalations": 1, "deferred_share": 0.8}


def test_the_text_has_the_two_lines_ac_239_9():  # AC-239.9
    lines = runs_report.render_text(agg(*dataset())).splitlines()
    assert "deferred test approvals: 4 (assertions kept 3, answer 1; confirmed 1, reverted 2, pending 1)" in lines
    assert "deferred share of frozen-test changes: 80.0 %" in lines


def test_the_share_is_null_and_the_text_says_none_without_either_count_ac_239_9():  # AC-239.9
    out = agg([rec("r1", ENDED)])
    assert out.get("deferred_test_approvals") == {"total": 0, "assertions_kept": 0, "answer": 0, "confirmed": 0, "reverted": 0,
                                              "pending": 0, "refused_escalations": 0, "deferred_share": None}
    lines = runs_report.render_text(out).splitlines()
    assert "deferred test approvals: 0 (assertions kept 0, answer 0; confirmed 0, reverted 0, pending 0)" in lines
    assert "deferred share of frozen-test changes: none" in lines


def test_a_refusal_without_a_deferral_is_a_zero_share_ac_239_9():  # AC-239.9
    records = [r for r in dataset()[0] if r["run_id"] == "x1"]
    data = agg(records).get("deferred_test_approvals") or {}
    assert (data.get("total"), data.get("refused_escalations"), data.get("deferred_share")) == (0, 1, 0.0)


def test_the_key_comes_after_pr_wait_outcome_and_before_validation_ac_239_9():  # AC-239.9
    keys = list(agg(*dataset()))
    assert keys[keys.index("pr_wait_outcome") + 1:][:1] == ["deferred_test_approvals"]
    assert "validation" not in keys or keys.index("validation") > keys.index("deferred_test_approvals")


def test_the_lines_come_after_the_unattended_ships_block_ac_239_9():  # AC-239.9
    lines = runs_report.render_text(agg(*dataset())).splitlines()
    first = next((i for i, ln in enumerate(lines) if ln.startswith("deferred test approvals:")), None)
    assert first is not None and lines[first + 1].startswith("deferred share of frozen-test changes:")
    assert first > next(i for i, ln in enumerate(lines) if ln.startswith("Filed issues:"))
