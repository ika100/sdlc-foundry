"""Spec 275 (AC-275.7), unit level: the decision fold of the reports leaves old records and other causes alone."""
import frozen_need
import retro_world
from retro_world import SHOP, run as retro_run
from test_239_report import ENDED, agg
from test_runs_report import esc, rec

REASON = "frozen acceptance test change refused (assertion lines changed)"


def item(file, sha):
    return {"file": file, "task": "t2", "reason": "x", "at": ENDED, "sha256": sha * 64, "proposed": "p", "diff": "d", "spec": "007-a"}


def stop(run_id, ended, file, sha, cause="decision"):
    return rec(run_id, ended, outcome="escalated", spec="007-a", escalation=esc(f"{file}: {REASON}", cause),
               deferred_test_refusals=[item(file, sha)])


def test_fold_counts_in_time_order_whatever_the_input_order():
    later, earlier = stop("b", "2026-10-22T09:00:00Z", "f.py", "a"), stop("a", "2026-10-22T08:00:00Z", "f.py", "a")
    out = frozen_need.fold([[later], [earlier]])
    assert (out["decisions"], out["specs"], out["repeats_folded"], out["folded"]) == (1, 1, 1, {0})


def test_a_stop_with_another_cause_is_not_a_decision():
    assert agg([stop("a", "2026-10-22T08:00:00Z", "f.py", "a", cause="environment")])["frozen_test_decisions"]["decisions"] == 0


def test_the_retro_keeps_other_decisions():
    recs = [retro_run("d1", "2026-10-20T10:00:00Z", outcome="escalated", repo=SHOP, escalation=esc("which database?", "decision")),
            retro_run("d2", "2026-10-21T10:00:00Z", outcome="escalated", repo=SHOP, escalation=esc("which database?", "decision"))]
    assert retro_world.build(recs)["escalations"]["decision"]["count"]["current"] == 2
