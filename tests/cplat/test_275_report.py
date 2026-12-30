"""Spec 275 acceptance tests: `cplat platform runs report` and the weekly retro count each frozen-test decision once (AC-275.7).

Seams: `runs_report.aggregate` / `runs_report.render_text` on run records as the run store holds them (escalated records with
`deferred_test_refusals` items that carry `sha256`) and `retro_report.build` for one week. Contract: design.md, sections
`cplat platform runs report` and Weekly retro.
"""
import runs_report
import retro_world
from retro_world import SHOP, run as retro_run
from test_239_report import ENDED, agg
from test_runs_report import esc, rec

SPEC_A = "007-price-alerts"
FILE_A = "tests/test_alerts.py"
FILE_B = "tests/test_hooks.py"
REASON = "frozen acceptance test change refused (assertion lines changed)"
LINE = "frozen-test decisions: 2 over 1 specs (repeats folded: 2)"


def refusal(file, sha, spec=SPEC_A):
    return {"file": file, "task": "t2", "reason": "assertion lines changed", "at": ENDED, "sha256": sha * 64,
            "proposed": "the fixture", "diff": "+1/-1 lines", "spec": spec}


def stop(run_id, ended, file, sha, spec=SPEC_A, **extra):
    return rec(run_id, ended, outcome="escalated", spec=spec, escalation=esc(f"{file}: {REASON}", "decision"),
               deferred_test_refusals=[refusal(file, sha, spec)], **extra)


def dataset():
    return [
        stop("a1", "2026-10-22T08:00:00Z", FILE_A, "a"),
        stop("a2", "2026-10-22T09:00:00Z", FILE_A, "a"),                      # the same file and content: a repeat
        stop("a3", "2026-10-22T10:00:00Z", FILE_A, "a"),                      # and again
        stop("b1", "2026-10-22T11:00:00Z", FILE_B, "b"),                      # another file: a decision
        rec("z1", ENDED, outcome="escalated", escalation=esc("which database?", "decision")),
    ]


def test_the_report_counts_decisions_specs_and_folded_repeats_ac_275_7():  # AC-275.7
    assert agg(dataset()).get("frozen_test_decisions") == {"decisions": 2, "specs": 1, "repeats_folded": 2}


def test_a_changed_content_is_a_new_decision_ac_275_7():  # AC-275.7
    records = [stop("a1", "2026-10-22T08:00:00Z", FILE_A, "a"), stop("a2", "2026-10-22T09:00:00Z", FILE_A, "c")]
    assert agg(records).get("frozen_test_decisions") == {"decisions": 2, "specs": 1, "repeats_folded": 0}


def test_two_specs_count_separately_ac_275_7():  # AC-275.7
    records = [stop("a1", "2026-10-22T08:00:00Z", FILE_A, "a"), stop("c1", "2026-10-22T09:00:00Z", FILE_A, "a", spec="008-other")]
    assert agg(records).get("frozen_test_decisions") == {"decisions": 2, "specs": 2, "repeats_folded": 0}


def test_records_without_a_sha256_take_no_part_ac_275_7():  # AC-275.7
    old = {"file": FILE_A, "task": "t2", "reason": "assertion lines changed", "at": ENDED}
    records = [rec("o1", ENDED, outcome="escalated", spec=SPEC_A, escalation=esc(f"{FILE_A}: {REASON}", "decision"),
                   deferred_test_refusals=[old])]
    assert agg(records).get("frozen_test_decisions") == {"decisions": 0, "specs": 0, "repeats_folded": 0}


def test_the_text_line_follows_the_spec_corrections_ac_275_7():  # AC-275.7
    lines = runs_report.render_text(agg(dataset())).splitlines()
    assert LINE in lines
    assert lines[lines.index(LINE) - 1].startswith("spec corrections:")


def test_the_line_is_printed_with_zeros_too_ac_275_7():  # AC-275.7
    lines = runs_report.render_text(agg([rec("r1", ENDED)])).splitlines()
    assert "frozen-test decisions: 0 over 0 specs (repeats folded: 0)" in lines


def test_the_key_follows_spec_corrections_ac_275_7():  # AC-275.7
    keys = list(agg(dataset()))
    assert "frozen_test_decisions" in keys
    assert keys[keys.index("spec_corrections") + 1] == "frozen_test_decisions"


def test_the_retro_counts_the_repeats_once_in_escalations_decision_ac_275_7():  # AC-275.7
    def stopped(name, ended, file, sha):
        return retro_run(name, ended, outcome="escalated", repo=SHOP, spec=SPEC_A, escalation=esc(f"{file}: {REASON}", "decision"),
                         deferred_test_refusals=[refusal(file, sha)])

    recs = [stopped("d1", "2026-10-20T10:00:00Z", FILE_A, "a"), stopped("d2", "2026-10-21T10:00:00Z", FILE_A, "a"),
            stopped("d3", "2026-10-22T10:00:00Z", FILE_A, "a"), stopped("d4", "2026-10-23T10:00:00Z", FILE_B, "b")]
    decision = retro_world.build(recs)["escalations"]["decision"]
    assert decision["count"] == {"current": 2, "previous": 0}
