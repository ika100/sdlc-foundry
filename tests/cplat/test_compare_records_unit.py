"""Unit tests of compare_records (spec 291, t11): hand-built records, the real `build` task, an explicit start revision."""
from __future__ import annotations

import sys
import types

import compare_records as cr
import compare_tasks
import pytest
import runs
import usage_cost
from core import PlatformError
from test_runs import clock, mem, store  # noqa: F401  (fixtures)

REV = "a" * 40
MODEL = "claude-opus-5-5"
TASK = compare_tasks.load("build")[0]
SSHA = compare_tasks.statement_sha(TASK)
HSHA = compare_tasks.hidden_tests_sha(TASK)
_n = [0]


def rec(setup="plain", *, comparison="c1", trial=False, valid=True, task=TASK, model=MODEL, cost=1.0, failing=(), pr=True,
        passed=None, rev=REV, statement=None, hidden=None, error=None, **extra):
    _n[0] += 1
    ok = (not failing) if passed is None else passed
    grade = {"passed": 4 if ok else 3, "total": 4, "failing": list(failing), "failures": [], "commit": "c", "error": error} if pr else None
    bench = {"comparison": comparison, "trial": trial, "task": task.name, "setup": setup, "model": model, "sample": {"start_rev": rev},
             "statement_sha": statement or compare_tasks.statement_sha(task), "hidden_tests_sha": hidden or compare_tasks.hidden_tests_sha(task),
             "valid": valid, "pr": {"number": 1} if pr else None, "grade": grade, "cost_usd": cost, **extra}
    return {"run_id": f"r{_n[0]:04d}", "kind": "comparison", "ended_at": f"2026-10-24T08:{_n[0] // 60:02d}:{_n[0] % 60:02d}Z",
            "benchmark": bench}


def trials(*, failing=True, n=3, **kw):
    return [rec(trial=True, failing=["t_x"] if failing and i == 0 else (), **kw) for i in range(n)]


def confirm(answer="yes", *, comparison="c1", rev=REV, statement=SSHA, hidden=HSHA, at="2026-10-24T09:00:00Z", task=TASK):
    return {"followup": cr.CONFIRM, "run_id": comparison, "at": at, "task": task.name, "answer": answer, "model": MODEL, "sample_rev": rev,
            "statement_sha": statement, "hidden_tests_sha": hidden, "failed_tests": ["t_x"], "trial_runs": []}


def qual(recs, follows):
    return cr.qualification(TASK, "c1", recs, follows, start_rev=REV)


# ---- qualification reasons, in order ---------------------------------------------------------------------------------------------

def test_a_task_with_three_valid_failing_confirmed_trials_qualifies():
    assert qual(trials(), [confirm()]) == (True, "qualified")


@pytest.mark.parametrize("n", [0, 1, 2])
def test_fewer_than_three_valid_trial_runs(n):
    assert qual(trials(n=n), [confirm()]) == (False, f"{n} of 3 valid trial runs")


def test_an_invalid_trial_run_does_not_count():
    recs = trials(n=2) + [rec(trial=True, valid=False)]
    assert qual(recs, []) == (False, "2 of 3 valid trial runs")


def test_comparison_runs_and_other_comparisons_are_not_trial_runs():
    recs = trials(n=2) + [rec(), rec(trial=True, comparison="c2")]
    assert qual(recs, []) == (False, "2 of 3 valid trial runs")


@pytest.mark.parametrize("what,kw", [("sample revision", {"rev": "b" * 40}), ("statement", {"statement": "0" * 12}),
                                     ("hidden tests", {"hidden": "0" * 12})])
def test_a_change_of_the_task_outdates_the_trial(what, kw):
    assert qual(trials(**kw), [confirm()]) == (False, f"{what} changed since the trial")


def test_a_confirmation_made_for_another_state_is_outdated():
    assert qual(trials(), [confirm(statement="0" * 12)]) == (False, "statement changed since the trial")
    assert qual(trials(), [confirm(rev="b" * 40)]) == (False, "sample revision changed since the trial")
    assert qual(trials(), [confirm(hidden="0" * 12)]) == (False, "hidden tests changed since the trial")


def test_a_newer_current_confirmation_beats_an_outdated_one():
    assert qual(trials(), [confirm(statement="0" * 12, at="2026-10-24T10:00:00Z"), confirm()]) == (True, "qualified")


def test_plain_passed_all_three():
    assert qual(trials(failing=False), [confirm()]) == (False, "plain passed all 3")


def test_no_pr_failed_a_hidden_test():
    recs = [rec(trial=True, pr=False), rec(trial=True), rec(trial=True)]
    assert qual(recs, [confirm()]) == (False, "no PR failed a hidden test")


def test_failed_tests_not_confirmed_and_not_covered():
    assert qual(trials(), []) == (False, "failed tests not confirmed")
    assert qual(trials(), [confirm("no")]) == (False, "failed tests not covered by the statement")


def test_the_confirmation_of_another_task_or_comparison_does_not_count():
    other = compare_tasks.Task(**{**TASK.__dict__, "name": "other"})
    assert qual(trials(), [confirm(task=other), confirm(comparison="c2")]) == (False, "failed tests not confirmed")


def test_qualified_lists_the_names():
    recs = trials()
    assert cr.qualified([TASK], "c1", recs, [confirm()], start_rev=lambda t: REV) == [TASK.name]
    assert cr.qualified([TASK], "c1", recs, [], start_rev=lambda t: REV) == []


# ---- valid cells, currency, the open comparison ----------------------------------------------------------------------------------

def test_a_cell_keeps_the_newest_three_valid_current_runs():
    recs = [rec("light") for _ in range(5)] + [rec("light", valid=False), rec("light", statement="0" * 12), rec("full"), rec("light", trial=True)]
    got = cr.valid_cell(recs, "c1", TASK, "light", REV)
    assert [r["run_id"] for r in got] == [r["run_id"] for r in recs[2:5]]


def test_current_compares_revision_statement_and_hidden_tests():
    assert cr.current(rec(), TASK, REV)
    assert not cr.current(rec(rev="b" * 40), TASK, REV)
    assert not cr.current(rec(statement="0" * 12), TASK, REV)
    assert not cr.current(rec(hidden="0" * 12), TASK, REV)


def test_current_asks_compare_session_for_the_start_revision(monkeypatch):
    fake_session(monkeypatch, lambda task, setup="plain": REV if setup == "plain" else "z")
    assert cr.current(rec("plain"), TASK) and not cr.current(rec("light"), TASK)


def fake_session(monkeypatch, start_rev):
    """compare_session is another task's module: a stand-in with its `start_rev`, whether or not the real one exists yet."""
    monkeypatch.setitem(sys.modules, "compare_session", types.SimpleNamespace(start_rev=start_rev))


def test_the_open_comparison_is_the_one_of_the_model_below_27_valid_runs():
    one_task = [rec(s, comparison="c1") for s in ("plain", "light", "full") for _ in range(3)]
    assert cr.open_comparison(MODEL, one_task) == "c1"
    assert cr.open_comparison("claude-other", one_task) is None
    assert cr.open_comparison(MODEL, []) is None


def test_a_comparison_with_all_27_valid_runs_is_closed():
    recs = []
    for name in ("a", "b", "c"):
        t = compare_tasks.Task(**{**TASK.__dict__, "name": name})
        recs += [rec(s, task=t) for s in ("plain", "light", "full") for _ in range(3)]
    assert cr.valid_count("c1", recs) == 27
    assert cr.open_comparison(MODEL, recs) is None
    recs.append(rec("plain", valid=False, comparison="c2"))
    assert cr.open_comparison(MODEL, recs) == "c2"


def test_open_comparison_reopens_when_runs_become_outdated(monkeypatch):
    fake_session(monkeypatch, lambda task, setup="plain": REV)
    recs = [rec(s, statement=None) for s in ("plain", "light", "full") for _ in range(3)]
    assert cr.valid_count("c1", recs, [TASK]) == 9
    stale = [rec(s, statement="0" * 12) for s in ("plain", "light", "full") for _ in range(3)]
    assert cr.valid_count("c1", stale, [TASK]) == 0


def test_the_newest_open_comparison_of_a_model_is_returned():
    recs = [rec(comparison="old"), rec(comparison="new"), rec(comparison="other", model="claude-x")]
    assert cr.open_comparison(MODEL, recs) == "new"


# ---- spent ------------------------------------------------------------------------------------------------------------------------

def test_spent_includes_trial_invalid_outdated_and_comparison_runs_of_that_comparison_only():
    recs = [rec(trial=True, cost=10.0), rec(valid=False, cost=20.0), rec("light", statement="0" * 12, cost=10.0), rec(cost=1.5),
            rec(comparison="c2", cost=99.0)]
    assert cr.spent("c1", recs) == pytest.approx(41.5)
    assert cr.spent("none", recs) == 0.0


def unpriced(by_model, **kw):
    r = rec(**kw)
    r["benchmark"]["cost_usd"] = None
    r["usage"] = {"by_model": by_model}
    return r


def test_a_record_without_cost_is_priced_from_its_usage_at_exact_prices():
    prices = usage_cost.Prices("2026-11-21", {MODEL: {"input": 10.0, "output": 20.0, "cache_read": 1.0, "cache_write": 12.5}})
    r = unpriced({MODEL: {"input": 1_000_000, "output": 500_000, "cache_read": 0, "cache_write": 0},
                  usage_cost.FAILED: {"input": 5, "output": 5}})
    assert cr.spent("c1", [r], prices) == pytest.approx(20.0)


def test_a_cost_that_cannot_be_priced_raises():
    prices = usage_cost.Prices("2026-11-21", {"claude-opus-5": {"input": 1.0, "output": 1.0, "cache_read": 1.0, "cache_write": 1.0}})
    r = unpriced({MODEL: {"input": 1, "output": 1}})      # only an older price (a prefix) exists
    with pytest.raises(PlatformError, match=f"cost of run {r['run_id']} cannot be priced"):
        cr.spent("c1", [r], prices)
    no_usage = rec()
    no_usage["benchmark"]["cost_usd"] = "unknown"
    with pytest.raises(PlatformError, match="cannot be priced"):
        cr.spent("c1", [no_usage], prices)


# ---- reading the store and the buffer, stale runs --------------------------------------------------------------------------------

def test_read_keeps_comparison_records_and_followups_from_store_and_buffer(store, clock, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cr, "now", lambda: clock.now)
    r1 = runs.start("comparison", repo="o/r", mode="headless")
    runs.finish(r1, "done", fields={"benchmark": {"comparison": "c1", "task": "build"}})
    r2 = runs.start("ship", repo="o/r")
    runs.finish(r2, "done")
    runs.followup("c1", cr.CONFIRM, {"task": "build", "answer": "yes"})
    runs.followup(r2, "person", {})
    got, follows = cr.read()
    assert [r["run_id"] for r in got] == [r1]
    assert [f["followup"] for f in follows] == [cr.CONFIRM]


def test_read_without_a_store_reads_the_buffer(monkeypatch, clock):  # noqa: F811
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)
    monkeypatch.setattr(cr, "now", lambda: clock.now)
    r1 = runs.start("comparison", repo="o/r", mode="headless")
    runs.finish(r1, "failed", fields={"benchmark": {"comparison": "c1"}})
    assert [r["run_id"] for r in cr.read()[0]] == [r1]


def test_stale_active_lists_the_active_comparison_runs_only(clock):  # noqa: F811
    a = runs.start("comparison", repo="o/r", mode="headless")
    runs.start("ship", repo="o/r")
    b = runs.start("comparison", repo="o/r", mode="headless")
    done = runs.start("comparison", repo="o/r", mode="headless")
    runs.finish(done, "failed", fields={"benchmark": {"comparison": "c1"}})
    assert cr.stale_active() == sorted([a, b])


def test_new_id_is_unique_and_dated(clock, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cr, "now", lambda: clock.now)
    a, b = cr.new_id(), cr.new_id()
    assert a != b and a.startswith("cmp-20261024-")
