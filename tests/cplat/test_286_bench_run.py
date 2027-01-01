"""Spec 286 acceptance tests: `cplat platform runs benchmark` grades a delivered PR by hidden tests (AC-286.1 to AC-286.6).

Seams (design.md): the benchmark tests' fake world of `test_runs_usage_bench.py` (`runs_bench.run`, `trusted`, `headless.main`) and
`runs_bench_grade.grade` replaced by a stub that records its calls; `runs_bench_grade.exposed` stays real and reads the fake
session's transcripts. No network, no sample repo, no Claude session."""
import datetime as dt
import json
import re
import time
from pathlib import Path

import pytest

import runs
import runs_bench
import runs_usage
import transcripts
from core import PlatformError
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)
from test_runs_usage_bench import benchmark_records, tasks, world  # noqa: F401  (fixtures, helpers)
from usage_support import call, projects, write_session  # noqa: F401

def plain(text):
    """Without the thousands separators; the commas between words stay."""
    return re.sub(r"(?<=\d),(?=\d{3})", "", text)


PASS = {"passed": 3, "total": 3, "failing": [], "commit": "a" * 40, "error": None}
FAIL = {"passed": 2, "total": 3, "failing": ["test_count_is_zero_without_todos"], "commit": "b" * 40, "error": None}
FAULT = {"passed": None, "total": None, "failing": [], "commit": "c" * 40, "error": "grading took longer than 10 minutes"}
REPO = "ika100/todo-api"
STATE = {"quick-task": "open", "build": "open", "ship": "merged"}


def tool_line(name, **inp):
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": name, "input": inp}]}}


class Grader:
    """A replacement of `runs_bench_grade.grade`: answers from `answers` in turn (the last one repeats), logs every call."""

    def __init__(self, world):
        self.world = world
        self.calls = []
        self.answers = [PASS]

    def __call__(self, workflow, task, repo, pr, state):
        self.calls.append((workflow, task, repo, pr, state))
        self.world.log.append(["<grade>", workflow, str(pr)])
        return self.answers[min(len(self.calls), len(self.answers)) - 1]


@pytest.fixture()
def grader(world, monkeypatch):
    g = Grader(world)
    try:
        import runs_bench_grade
    except ImportError:      # the module is missing: the test fails on what the run should have done
        return g
    monkeypatch.setattr(runs_bench_grade, "grade", g)
    return g


def session(monkeypatch, world, projects, clock, lines=(), deliver=True, increment=False):  # noqa: F811
    """A fake headless session that writes a transcript (plus `lines`) and, when `deliver`, leaves a PR #12
    (`increment`: a PR numbered one higher than the last, as a repeated run needs)."""
    import headless

    def fake(argv):
        clone = Path(argv[argv.index("--repo") + 1])
        write_session(projects, "bench-session", [call("b1", 5), call("b2", 6), *lines], slug=transcripts.cwd_slug(clone))
        world.headless_calls.append(argv)
        clock.now += dt.timedelta(seconds=30)
        if deliver:
            world.delivered_pr = (world.delivered_pr or 11) + 1 if increment else 12
        return 0
    monkeypatch.setattr(headless, "main", fake)


def one(store):
    (r,) = benchmark_records(store)
    return r


# ---------------- AC-286.2 / AC-286.3: graded runs ----------------

@pytest.mark.parametrize("workflow", ["quick-task", "build", "ship"])
def test_a_run_whose_hidden_tests_all_pass_is_done_and_records_the_grade_ac_286_2(world, store, grader, workflow, capsys):  # AC-286.2
    assert runs.main(["benchmark", workflow]) == 0
    r = one(store)
    assert "grade" in r["benchmark"]
    assert r["outcome"] == "done" and r["benchmark"]["grade"] == PASS and r["benchmark"]["result_check"] is None
    assert len(grader.calls) == 1
    ((w, task, repo, pr, state),) = grader.calls
    assert (w, repo, pr, state) == (workflow, REPO, 12, STATE[workflow])
    assert task == tasks()["workflows"][workflow]
    out = capsys.readouterr().out
    assert "  hidden tests: 3 of 3 passed" in out.splitlines()


def test_the_pr_is_graded_before_the_reset_closes_it_ac_286_2(world, store, grader):  # AC-286.2
    runs.main(["benchmark", "quick-task"])
    graded_at = [i for i, c in enumerate(world.log) if c[0] == "<grade>"]
    assert graded_at, "the PR was never graded"
    at = graded_at[0]
    resets = [i for i, c in enumerate(world.log) if "push" in c and "--force" in c]
    assert resets and at < min(resets)
    assert not any(c[:3] == ["gh", "pr", "close"] for c in world.log[:at])


def test_failing_hidden_tests_fail_the_run_and_name_the_tests_ac_286_3(world, store, grader, capsys):  # AC-286.3
    grader.answers = [FAIL]
    assert runs.main(["benchmark", "build"]) == 1
    r = one(store)
    line = "hidden tests: 2 of 3 passed; failing: test_count_is_zero_without_todos"
    assert r["outcome"] == "failed" and r["benchmark"]["grade"] == FAIL and r["benchmark"]["result_check"] == line
    out = capsys.readouterr().out.splitlines()
    assert any(ln.startswith("benchmark build ") and ln.endswith("; " + line) for ln in out)
    assert "  " + line in out


def test_a_run_without_the_new_pr_fails_with_the_old_reason_and_is_not_graded_ac_286_3(world, store, grader, monkeypatch, projects, clock, capsys):  # AC-286.3
    session(monkeypatch, world, projects, clock, deliver=False)
    assert runs.main(["benchmark", "quick-task"]) == 1
    r = one(store)
    assert r["outcome"] == "failed" and r["benchmark"]["result_check"] == f"no new open PR in {REPO}"
    assert "grade" in r["benchmark"] and r["benchmark"]["grade"] is None
    assert grader.calls == []
    assert "hidden tests" not in capsys.readouterr().out


def test_a_ship_run_without_a_merged_pr_says_merged_ac_286_3(world, store, grader, monkeypatch, projects, clock):  # AC-286.3
    session(monkeypatch, world, projects, clock, deliver=False)
    assert runs.main(["benchmark", "ship"]) == 1
    r = one(store)
    assert "grade" in r["benchmark"]
    assert r["benchmark"]["result_check"] == f"no new merged PR in {REPO}" and r["benchmark"]["grade"] is None and grader.calls == []


def test_the_lowest_new_pr_is_the_one_graded_ac_286_2(world, store, grader, monkeypatch, projects, clock):  # AC-286.2
    session(monkeypatch, world, projects, clock)
    real = world.run

    def run(cmd, cwd=None):
        cmd = [str(c) for c in cmd]
        if cmd[:3] == ["gh", "pr", "list"] and "--state" in cmd and cmd[cmd.index("--state") + 1] == "open" and world.delivered_pr:
            return 0, json.dumps([{"number": 15}, {"number": 12}, {"number": 14}]), ""
        return real(cmd, cwd)
    monkeypatch.setattr(runs_bench, "run", run)
    runs.main(["benchmark", "quick-task"])
    assert grader.calls, "the PR was never graded"
    assert grader.calls[0][3] == 12


# ---------------- AC-286.4: grader faults ----------------

def test_a_grader_fault_is_not_done_and_says_could_not_grade_ac_286_4(world, store, grader, capsys):  # AC-286.4
    grader.answers = [FAULT]
    assert runs.main(["benchmark", "quick-task"]) == 1
    r = one(store)
    assert r["outcome"] != "done" and r["benchmark"]["grade"]["error"] == "grading took longer than 10 minutes"
    assert r["benchmark"]["result_check"] == "could not grade: grading took longer than 10 minutes"
    out = capsys.readouterr().out.splitlines()
    assert "  could not grade: grading took longer than 10 minutes" in out
    assert not any("hidden tests: " in ln and "passed" in ln for ln in out)


# ---------------- AC-286.1: exposure ----------------

def test_a_session_that_read_the_hidden_folder_is_not_done_ac_286_1(world, store, grader, monkeypatch, projects, clock, capsys):  # AC-286.1
    peek = tool_line("Read", file_path="/platform/scripts/cplat/benchmark/hidden/spec-900/hidden_count.py")
    session(monkeypatch, world, projects, clock, lines=[peek])
    assert runs.main(["benchmark", "build"]) == 1
    r = one(store)
    assert r["outcome"] == "failed" and r["benchmark"]["result_check"].startswith("hidden tests exposed: ")
    assert "benchmark/hidden" in r["benchmark"]["result_check"]
    assert r["benchmark"]["grade"] == PASS                  # a delivered PR is still graded: the grade is evidence
    assert "hidden tests exposed" in capsys.readouterr().out


def test_exposure_wins_over_a_missing_pr_ac_286_1(world, store, grader, monkeypatch, projects, clock):  # AC-286.1
    peek = tool_line("Bash", command="cat $CPLAT_PLATFORM/scripts/cplat/benchmark/hidden/quick-task/reference.patch")
    session(monkeypatch, world, projects, clock, lines=[peek], deliver=False)
    assert runs.main(["benchmark", "quick-task"]) == 1
    r = one(store)
    assert r["benchmark"]["result_check"].startswith("hidden tests exposed: ") and r["benchmark"]["grade"] is None


def test_a_session_that_read_other_files_stays_done_ac_286_1(world, store, grader, monkeypatch, projects, clock):  # AC-286.1
    session(monkeypatch, world, projects, clock, lines=[tool_line("Read", file_path="/work/clone/src/todo_api/todos/router.py")])
    assert runs.main(["benchmark", "quick-task"]) == 0
    assert one(store)["outcome"] == "done"
    assert "grade" in one(store)["benchmark"]   # a graded run: the grade is recorded next to `done`


def test_the_scan_only_covers_transcripts_of_this_run_ac_286_1(world, store, grader, monkeypatch, projects, clock):  # AC-286.1
    clone = runs_bench.clone_of("quick-task", tasks()["workflows"]["quick-task"], None)
    write_session(projects, "earlier-run", [tool_line("Read", file_path="/p/scripts/cplat/benchmark/hidden/x.py")], slug=transcripts.cwd_slug(clone))
    import os
    os.utime(projects / transcripts.cwd_slug(clone) / "earlier-run.jsonl", (time.time() - 3600, time.time() - 3600))
    session(monkeypatch, world, projects, clock)
    assert runs.main(["benchmark", "quick-task"]) == 0
    assert "grade" in one(store)["benchmark"]   # graded, and not exposed by the earlier run's transcript


# ---------------- other workflows keep their rules ----------------

def test_a_workflow_that_is_not_graded_has_no_grade_ac_286_2(world, store, grader):  # AC-286.2
    runs.main(["benchmark", "fix-rounds"])
    (r,) = benchmark_records(store)
    assert "grade" not in r["benchmark"] and grader.calls == []
    assert hasattr(runs_bench, "new_pr")   # the graded workflows' PR lookup of the design exists


# ---------------- AC-286.6: --repeat ----------------

@pytest.mark.parametrize("n", ["0", "6", "-1"])
def test_repeat_outside_one_to_five_is_refused_before_anything_starts_ac_286_6(world, store, grader, n):  # AC-286.6
    with pytest.raises(PlatformError, match=f"--repeat takes 1 to 5 runs, not {n}"):
        runs.main(["benchmark", "quick-task", "--repeat", n])
    assert world.log == [] and world.headless_calls == [] and benchmark_records(store) == []


@pytest.fixture()
def usage_by_run(monkeypatch):
    """Each run's usage: 1000 tokens for the first run, 2000 for the second, and so on (keyed by the run)."""
    seen = []

    def for_run(rec, ended_at=None, **kw):
        key = rec.get("run_id") or rec.get("started_at")
        if key not in seen:
            seen.append(key)
        n = seen.index(key) + 1
        z = {"calls": 1, "failed_calls": 0, "input": n * 1000, "output": 0, "cache_read": 0, "cache_write": 0, "cost_usd": 1.0,
             "cost_complete": True, "models_without_price": []}
        return {"sessions": ["s"], "price_table": "2026-10-25", "incomplete": None, "totals": z, "by_phase": {}, "by_role": {},
                "by_model": {}, "model_ids": {"coordinator": None, "subagents": {}}}
    monkeypatch.setattr(runs_usage, "for_run", for_run)


def test_repeat_runs_the_task_n_times_each_from_the_reset_sample_and_sums_up_ac_286_6(  # AC-286.6
        world, store, grader, usage_by_run, monkeypatch, projects, clock, capsys):
    session(monkeypatch, world, projects, clock, increment=True)
    assert runs.main(["benchmark", "quick-task", "--reset-first", "--repeat", "3"]) == 0
    recs = benchmark_records(store)
    assert len(recs) == 3 and [r["outcome"] for r in recs] == ["done"] * 3 and all(r["benchmark"]["grade"] == PASS for r in recs)
    assert len(grader.calls) == 3 and len(world.headless_calls) == 3
    prepared = [c for c in world.log if "checkout" in c and "-B" in c]
    assert len(prepared) == 3 and all("main" in c and tasks()["sample"]["rev"] in c for c in prepared)
    assert len(world.pushed()) >= 3
    line = next(ln for ln in plain(capsys.readouterr().out).splitlines() if ln.startswith("benchmark quick-task x3"))
    assert line == "benchmark quick-task x3: pass^3 yes, pass@3 yes, 3 of 3 runs passed; tokens median 2000 (spread 1000 to 3000)"


def test_repeat_with_one_failed_run_says_no_and_exits_one_ac_286_6(  # AC-286.6
        world, store, grader, usage_by_run, monkeypatch, projects, clock, capsys):
    session(monkeypatch, world, projects, clock, increment=True)
    grader.answers = [PASS, FAIL, PASS]
    assert runs.main(["benchmark", "build", "--reset-first", "--repeat", "3"]) == 1
    assert [r["outcome"] for r in benchmark_records(store)] == ["done", "failed", "done"]
    out = plain(capsys.readouterr().out)
    assert "benchmark build x3: pass^3 no, pass@3 yes, 2 of 3 runs passed; tokens median 2000 (spread 1000 to 3000)" in out


def test_repeat_one_is_a_single_graded_run_with_a_summary_ac_286_6(world, store, grader, usage_by_run, capsys):  # AC-286.6
    grader.answers = [FAIL]   # the world's own session delivers PR #12
    assert runs.main(["benchmark", "quick-task", "--repeat", "1"]) == 1
    assert len(benchmark_records(store)) == 1
    assert "benchmark quick-task x1: pass^1 no, pass@1 no, 0 of 1 runs passed; tokens median" in plain(capsys.readouterr().out)


def test_without_repeat_there_is_no_summary_line_ac_286_6(world, store, grader, capsys):  # AC-286.6
    runs.main(["benchmark", "quick-task"])
    assert "pass^" not in capsys.readouterr().out
    assert "grade" in one(store)["benchmark"]   # still a graded run


# ---------------- AC-286.5: --check-reference ----------------

@pytest.fixture()
def reference(monkeypatch):
    seen = {"calls": [], "answer": (True, ["quick-task: reference 3 of 3 passed; unmodified sample 1 of 3 passed"])}

    def check(workflow, tasks_):
        seen["calls"].append(workflow)
        return seen["answer"]
    try:
        import runs_bench_grade
    except ImportError:      # the module is missing: the test fails on what the command should have done
        return seen
    monkeypatch.setattr(runs_bench_grade, "check_reference", check)
    return seen


def test_check_reference_starts_no_session_and_writes_no_record_ac_286_5(world, store, grader, reference, monkeypatch, capsys):  # AC-286.5
    monkeypatch.setattr(runs, "start", lambda *a, **k: pytest.fail("--check-reference starts no run"))
    assert runs.main(["benchmark", "quick-task", "--check-reference"]) == 0
    assert reference["calls"] == ["quick-task"]
    assert capsys.readouterr().out.strip() == "quick-task: reference 3 of 3 passed; unmodified sample 1 of 3 passed"
    assert benchmark_records(store) == [] and world.headless_calls == [] and grader.calls == []
    assert world.log == []                       # no pin check, no clone, no reset


def test_check_reference_exits_one_and_prints_what_is_wrong_ac_286_5(world, store, reference, capsys):  # AC-286.5
    reference["answer"] = (False, ["build: reference 2 of 3 passed; unmodified sample 1 of 3 passed", "build: the reference fails test_c"])
    assert runs.main(["benchmark", "build", "--check-reference"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out == ["build: reference 2 of 3 passed; unmodified sample 1 of 3 passed", "build: the reference fails test_c"]
    assert benchmark_records(store) == []


@pytest.mark.parametrize("extra", [["--repeat", "2"], ["--arm", "x"], ["--compare-validation"]])
def test_check_reference_refuses_its_combinations_ac_286_5(world, store, reference, extra):  # AC-286.5
    with pytest.raises(PlatformError):
        runs.main(["benchmark", "quick-task", "--check-reference", *extra])
    assert reference["calls"] == [] and world.log == [] and benchmark_records(store) == []


@pytest.mark.parametrize("workflow", ["fix-rounds", "ux-plan", "test-review", "explore-stop"])
def test_check_reference_is_for_the_graded_workflows_only_ac_286_5(world, store, reference, workflow):  # AC-286.5
    with pytest.raises(PlatformError, match="has no hidden tests"):
        runs.main(["benchmark", workflow, "--check-reference"])
    assert reference["calls"] == [] and benchmark_records(store) == []


@pytest.mark.parametrize("workflow", ["quick-task", "build", "ship"])
def test_the_shipped_hidden_tasks_pass_the_reference_check_ac_286_5(workflow, monkeypatch, capsys):  # AC-286.5
    """The real hidden folders and tasks.json, with a fake git and a fake test run that follows the patch: the wiring end to end."""
    import runs_bench_grade
    patched = set()

    def run(cmd, cwd=None):
        cmd = [str(c) for c in cmd]
        if "apply" in cmd:
            patched.add(Path(cmd[cmd.index("-C") + 1] if "-C" in cmd else cwd).resolve())
        return 0, "", ""
    monkeypatch.setattr(runs_bench, "run", run)

    def tests(checkout, hidden, timeout):
        names = [f"test_{i}" for i in range(3)]
        bad = [] if Path(checkout).resolve() in patched else names[1:]
        cases = "".join(f'<testcase name="{n}">' + ("<failure/>" if n in bad else "") + "</testcase>" for n in names)
        return runs_bench_grade.TestRun(code=1 if bad else 0, junit=f"<testsuites><testsuite>{cases}</testsuite></testsuites>", out="", timed_out=False)
    monkeypatch.setattr(runs_bench_grade, "run_tests", tests)
    assert runs.main(["benchmark", workflow, "--check-reference"]) == 0
    assert capsys.readouterr().out.strip() == f"{workflow}: reference 3 of 3 passed; unmodified sample 1 of 3 passed"
    assert re.fullmatch(r"[0-9a-f]{40}", tasks()["sample"]["rev"])
