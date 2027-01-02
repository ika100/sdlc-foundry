"""Unit tests of compare_report (spec 291, t12): hand-built records of the real candidates, start revisions pinned."""
from __future__ import annotations

import json

import compare_records as cr
import compare_report as rep
import compare_session
import compare_tasks
import pytest

REV = "a" * 40
ADOPTED = "b" * 40
MODEL = "claude-opus-5-5"
TASKS = compare_tasks.load()
NAMES = [t.name for t in TASKS]
SETUPS = ("plain", "light", "full")
_n = [0]


@pytest.fixture(autouse=True)
def pinned(monkeypatch):
    monkeypatch.setattr(compare_session, "start_rev", lambda task, setup="plain": REV)


def rec(task, setup, *, comparison="c1", trial=False, valid=True, passed=True, failing=(), pr=True, cost=1.0, tokens=1000, minutes=10.0,
        person="no", reason=None, main=MODEL, subagents=None, commit="1234567890", repo="o/sample", adoption=None, start=REV, **extra):
    _n[0] += 1
    t = next(x for x in TASKS if x.name == task)
    grade = {"passed": 4 if passed else 3, "total": 4, "failing": list(failing), "error": None} if pr else None
    bench = {"comparison": comparison, "trial": trial, "task": task, "setup": setup, "model": MODEL, "valid": valid,
             "sample": {"repo": repo, "start_rev": start, "adoption_rev": adoption}, "platform": {"commit": commit},
             "statement_sha": compare_tasks.statement_sha(t), "hidden_tests_sha": compare_tasks.hidden_tests_sha(t),
             "prices_taken": "2026-11-21", "pr": {"number": 1} if pr else None, "grade": grade, "cost_usd": cost, "tokens": tokens,
             "minutes": minutes, "person_needed": person, "person_reason": reason, "invalid": None if valid else "network",
             "loaded": {"model_ids": {"main": main, "subagents": subagents or {}}}, **extra}
    return {"run_id": f"r{_n[0]:04d}", "kind": "comparison", "ended_at": f"2026-10-24T08:{_n[0] // 60:02d}:{_n[0] % 60:02d}Z", "benchmark": bench}


def full_set(passes=(9, 9, 9), skip=(), **kw):
    """Nine runs per setup: the first n of nine (task by task) pass."""
    out = []
    for setup, n in zip(SETUPS, passes, strict=True):
        for t, task in enumerate(NAMES):
            for i in range(3):
                if (task, setup, i) not in skip:
                    out.append(rec(task, setup, passed=t * 3 + i < n, **kw))
    return out


def report(recs, followups=()):
    return rep.aggregate("c1", recs, list(followups), TASKS)


def pair(agg, a, b):
    return next(p for p in agg["pairs"] if (p["a"], p["b"]) == (a, b))


# ---- verdict -------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("passes", "verdict"), [
    ((5, 5, 5), "plain did at least as well as light and full"),
    ((2, 7, 6), "light did at least as well as full"),
    ((4, 4, 9), "full clearly better than light and plain"),
    ((2, 3, 6), "no decision: the difference is within noise"),
    ((9, 4, 4), "plain did at least as well as light and full"),
])
def test_each_verdict_line(passes, verdict):
    agg = report(full_set(passes))
    assert agg["verdict"] == verdict and agg["valid_runs"] == 27
    assert rep.render(agg).rstrip().splitlines()[-1 - agg["too_easy"]] == verdict


def test_a_gap_of_five_is_clear_and_four_is_not():
    agg = report(full_set((4, 4, 9)))
    assert pair(agg, "plain", "full")["clear"] and pair(agg, "plain", "full")["better"] == "full" and not pair(agg, "plain", "light")["clear"]
    text = rep.render(agg)
    assert "plain vs full: 4 of 9 vs 9 of 9 passed: full clearly better" in text
    assert "plain vs light: 4 of 9 vs 4 of 9 passed: no clear difference (4 of 9 vs 4 of 9): nine runs per setup cannot show a smaller gap" in text
    assert not pair(report(full_set((2, 6, 6))), "plain", "light")["clear"]


def test_the_direction_of_a_clear_gap_for_plain():
    text = rep.render(report(full_set((9, 4, 4))))
    assert "plain vs full: 9 of 9 vs 4 of 9 passed: plain clearly better" in text


def test_an_incomplete_comparison_has_no_pairs_and_the_count_as_verdict():
    agg = report(full_set(skip={("due-dates", "light", 2)}))
    text = rep.render(agg)
    assert agg["verdict"] == "no decision: 26 of 27 valid runs" and agg["pairs"] == [] and agg["too_easy"] is False
    assert text.rstrip().splitlines()[-1] == "no decision: 26 of 27 valid runs" and " vs " not in text


def test_every_run_passed_adds_the_too_easy_line():
    agg = report(full_set())
    lines = rep.render(agg).rstrip().splitlines()
    assert agg["too_easy"] is True
    assert lines[-2:] == ["plain did at least as well as light and full",
                          "every run passed: these tasks are too easy to show a quality difference"]
    assert report(full_set((8, 9, 9)))["too_easy"] is False


# ---- metric differences --------------------------------------------------------------------------------------------------------

def costs(task, setup, values, **kw):
    return [rec(task, setup, cost=v, **kw) for v in values]


def cheaper_set(plain, light):
    """Complete comparison with the given cost lists for build of plain and light, all else equal."""
    recs = [r for r in full_set() if not (_bench(r)["task"] == "build" and _bench(r)["setup"] in ("plain", "light"))]
    return recs + costs("build", "plain", plain) + costs("build", "light", light)


def _bench(r):
    return r["benchmark"]


def test_a_metric_differs_when_medians_are_further_apart_than_the_larger_spread():
    agg = report(cheaper_set([1.0, 1.0, 1.0], [5.0, 5.0, 5.0]))
    p = pair(agg, "plain", "light")
    assert p["tasks"]["build"]["cost_usd"] == "a lower" and p["tasks"]["build"]["tokens"] == "none" and p["tasks"]["due-dates"]["cost_usd"] == "none"
    assert "  build: cost different (plain lower), tokens no difference, minutes no difference" in rep.render(agg)
    assert pair(report(cheaper_set([5.0] * 3, [1.0] * 3)), "plain", "light")["tasks"]["build"]["cost_usd"] == "b lower"


def test_a_metric_does_not_differ_at_or_below_the_larger_spread():
    # plain spread 2 (median 2); light median 4 differs by exactly 2: no difference; median 5 differs by 3: different
    at = report(cheaper_set([1.0, 2.0, 3.0], [3.5, 4.0, 4.5]))
    assert pair(at, "plain", "light")["tasks"]["build"]["cost_usd"] == "none"
    above = report(cheaper_set([1.0, 2.0, 3.0], [4.5, 5.0, 5.5]))
    assert pair(above, "plain", "light")["tasks"]["build"]["cost_usd"] == "a lower"
    assert "cost no difference" in rep.render(at)


# ---- header and figures --------------------------------------------------------------------------------------------------------

def test_the_header_names_commits_samples_prices_and_the_selection_note():
    recs = full_set(commit="abcdef0123")
    agg = report(recs)
    lines = rep.render(agg).splitlines()
    assert lines[0] == f"comparison c1 of {MODEL}"
    assert lines[1] == f"platform abcdef0; samples o/sample@{REV[:7]}; prices of 2026-11-21"
    assert lines[2] == ("tasks selected: plain failed each at least once in three trial runs, so these pass rates do not describe "
                        "everyday work")
    assert agg["selection_note"] == lines[2] and agg["adoption_note"] == [] and agg["platform_commits"] == ["abcdef0"]


def test_two_platform_commits_are_listed_and_adoption_gets_its_note():
    recs = full_set()
    recs[0]["benchmark"]["platform"]["commit"] = "9999999aaa"
    recs.append(rec("existing-change", "light", repo="o/foreign", adoption=ADOPTED, start=ADOPTED))
    recs.append(rec("existing-change", "plain", repo="o/foreign", start=REV))
    agg = report(recs)
    lines = rep.render(agg).splitlines()
    assert lines[1].startswith("platform 9999999, 1234567; samples ")
    assert f"o/foreign@{REV[:7]} (adopted {ADOPTED[:7]})" in lines[1]
    assert lines[3] == "adoption of o/foreign: a one-time effort outside these figures"


def test_figures_per_task_pass3_person_invalid_and_models():
    recs = [r for r in full_set() if not (_bench(r)["task"] == "build" and _bench(r)["setup"] == "full")]
    sub = {"component:coder": "claude-sonnet-5-5"}
    recs += [rec("build", "full", subagents=sub, cost=1.0, tokens=1000, minutes=10.0),
             rec("build", "full", subagents=sub, passed=False, failing=["t"], person="yes", reason="limit", cost=2.0, tokens=2000, minutes=20.0),
             rec("build", "full", pr=False, person="yes", reason="no PR", subagents={"component:coder": "claude-haiku-5-5"}, cost=4.0,
                 tokens=4000, minutes=40.0),
             rec("build", "full", valid=False)]
    agg = report(recs)
    cell = agg["setups"]["full"]["tasks"]["build"]
    assert cell["passed"] == 1 and cell["done"] == 3 and cell["pass_all"] is False and cell["invalid"] == 1
    assert cell["cost_usd"] == {"median": 2.0, "low": 1.0, "high": 4.0} and cell["tokens"] == {"median": 2000, "low": 1000, "high": 4000}
    assert cell["minutes"] == {"median": 20.0, "low": 10.0, "high": 40.0}
    assert cell["person_needed"] == {"count": 2, "reasons": {"limit": 1, "no PR": 1}}
    assert cell["model_ids"] == {"main": [MODEL], "subagents": {"component:coder": ["claude-sonnet-5-5", "claude-haiku-5-5"]}}
    assert agg["setups"]["full"]["passed"] == 7 and agg["setups"]["full"]["done"] == 9 and len(cell["run_ids"]) == 3
    text = rep.render(agg)
    line = next(ln for ln in text.splitlines() if ln.startswith("  build:") and "person needed 2" in ln)
    assert line == ("  build: 1 of 3 passed, pass^3 no; cost USD 2.00 (1.00–4.00), tokens 2,000 (1,000–4,000), minutes 20.0 (10.0–40.0); "
                    "person needed 2 (limit 1, no PR 1); invalid 1; models main claude-opus-5-5, "
                    "subagents component:coder claude-sonnet-5-5/claude-haiku-5-5")
    assert "full: 7 of 9 passed" in text.splitlines()
    plain_build = next(ln for ln in text.splitlines() if ln.startswith("  build:") and "pass^3 yes" in ln)
    assert "person needed 0;" in plain_build and "invalid 0" in plain_build and "models main claude-opus-5-5" in plain_build


def test_only_the_newest_three_valid_runs_of_a_cell_count():
    recs = full_set() + [rec("build", "plain", cost=9.0)]
    cell = report(recs)["setups"]["plain"]["tasks"]["build"]
    assert cell["done"] == 3 and cell["cost_usd"]["high"] == 9.0 and len(cell["run_ids"]) == 3


def test_an_outdated_run_is_in_no_figure():
    recs = [r for r in full_set() if not (_bench(r)["task"] == "build" and _bench(r)["setup"] == "plain")]
    recs += [rec("build", "plain", start="c" * 40) for _ in range(3)]
    agg = report(recs)
    assert agg["setups"]["plain"]["tasks"]["build"]["done"] == 0 and agg["valid_runs"] == 24
    assert agg["setups"]["plain"]["tasks"]["build"]["cost_usd"]["median"] is None
    assert "cost USD - (-–-)" in rep.render(agg)


# ---- trials ---------------------------------------------------------------------------------------------------------------------

def confirm(task, answer="yes"):
    t = next(x for x in TASKS if x.name == task)
    return {"followup": cr.CONFIRM, "run_id": "c1", "at": "2026-10-24T09:00:00Z", "task": task, "answer": answer, "sample_rev": REV,
            "statement_sha": compare_tasks.statement_sha(t), "hidden_tests_sha": compare_tasks.hidden_tests_sha(t)}


def trial_runs(task, cost=50.0, **kw):
    return [rec(task, "plain", trial=True, passed=i == 2, failing=() if i == 2 else ["t_x"], cost=cost, **kw) for i in range(3)]


def test_trials_are_listed_apart_and_in_no_figure():
    recs = full_set() + trial_runs("build") + trial_runs("due-dates", cost=1.0)[:2]
    agg = report(recs, [confirm("build")])
    by = {t["task"]: t for t in agg["trials"]}
    assert set(by) == {"build", "due-dates"}
    assert by["build"] == {"task": "build", "passed": 1, "qualified": True, "reason": "qualified", "cost_usd": 150.0,
                           "run_ids": by["build"]["run_ids"]} and len(by["build"]["run_ids"]) == 3
    assert by["due-dates"]["qualified"] is False and by["due-dates"]["reason"] == "2 of 3 valid trial runs" and by["due-dates"]["cost_usd"] == 2.0
    assert agg["valid_runs"] == 27 and agg["setups"]["plain"]["tasks"]["build"]["cost_usd"] == {"median": 1.0, "low": 1.0, "high": 1.0}
    text = rep.render(agg).splitlines()
    assert "trials:" in text
    assert "  build: 1 of 3 passed, qualified, USD 150.00" in text
    assert "  due-dates: 0 of 3 passed, not qualified: 2 of 3 valid trial runs, USD 2.00" in text
    assert all(rid not in json.dumps(agg["setups"]) for t in agg["trials"] for rid in t["run_ids"])


def test_a_report_without_trials_has_no_trials_part():
    assert "trials:" not in rep.render(report(full_set()))


def test_the_json_shape_is_serialisable_and_has_every_key():
    agg = report(full_set() + trial_runs("build"), )
    data = json.loads(json.dumps(agg))
    assert set(data) == {"comparison", "model", "platform_commits", "samples", "prices_taken", "selection_note", "adoption_note", "setups",
                         "pairs", "trials", "verdict", "too_easy", "valid_runs"}
    assert data["model"] == MODEL and [(p["a"], p["b"]) for p in data["pairs"]] == [("plain", "light"), ("plain", "full"), ("light", "full")]
    assert set(data["pairs"][0]["tasks"]["build"]) == {"cost_usd", "tokens", "minutes"}
    assert set(data["setups"]["plain"]["tasks"]["build"]) == {"passed", "done", "pass_all", "cost_usd", "tokens", "minutes", "person_needed",
                                                               "invalid", "model_ids", "run_ids"}


def test_another_comparison_is_not_mixed_in():
    recs = full_set() + [rec("build", "plain", comparison="c2", cost=99.0)]
    assert report(recs)["setups"]["plain"]["tasks"]["build"]["cost_usd"]["high"] == 1.0
