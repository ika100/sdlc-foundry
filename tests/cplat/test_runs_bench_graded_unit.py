"""Unit tests of the wiring of graded benchmarks in runs_bench (spec 286): `new_pr`, the grade in the record, `--repeat` bounds."""
import json

import pytest

import runs
import runs_bench
import runs_bench_grade
from core import PlatformError
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)
from test_runs_usage_bench import benchmark_records, world  # noqa: F401  (fixtures, helpers)
from usage_support import projects  # noqa: F401  (fixture)

GOOD = {"passed": 1, "total": 1, "failing": [], "commit": "a" * 40, "error": None}


def test_new_pr_is_the_lowest_number_above_the_snapshot(monkeypatch):
    monkeypatch.setattr(runs_bench, "_ok", lambda cmd, cwd=None: json.dumps([{"number": 9}, {"number": 7}, {"number": 3}]))
    assert runs_bench.new_pr("o/r", "open", {"newest_pr": 5}) == 7


def test_new_pr_is_none_without_a_newer_pr(monkeypatch):
    monkeypatch.setattr(runs_bench, "_ok", lambda cmd, cwd=None: "[]")
    assert runs_bench.new_pr("o/r", "merged", {"newest_pr": 5}) is None


def test_result_keeps_its_reason_for_a_missing_pr(monkeypatch):
    monkeypatch.setattr(runs_bench, "_ok", lambda cmd, cwd=None: "[]")
    assert runs_bench.result("quick-task", "o/r", {}) == "no new open PR in o/r"


def test_result_reports_a_gh_fault(monkeypatch):
    def boom(cmd, cwd=None):
        raise RuntimeError("gh down")
    monkeypatch.setattr(runs_bench, "_ok", boom)
    assert runs_bench.result("build", "o/r", {}).startswith("could not check the result: gh down")


def test_graded_workflows_are_the_three_pr_workflows():
    assert runs_bench.GRADED == ("quick-task", "build", "ship")


@pytest.mark.parametrize("n", ["0", "6"])
def test_repeat_is_refused_before_any_git_call(world, store, n):  # noqa: F811
    with pytest.raises(PlatformError, match="--repeat takes 1 to 5 runs"):
        runs.main(["benchmark", "build", "--repeat", n])
    assert world.log == [] and benchmark_records(store) == []


def test_a_passing_grade_is_recorded_and_printed(world, store, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(runs_bench_grade, "grade", lambda *a: GOOD)
    assert runs.main(["benchmark", "quick-task"]) == 0
    (r,) = benchmark_records(store)
    assert r["benchmark"]["grade"] == GOOD
    assert "  hidden tests: 1 of 1 passed" in capsys.readouterr().out.splitlines()
