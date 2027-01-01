"""Spec 286 acceptance tests: the grader module `runs_bench_grade` called directly (AC-286.1 exposure scan, AC-286.2 grade object,
AC-286.3 output forms, AC-286.4 grader faults, AC-286.5 reference check).

Seams (design.md): `runs_bench.run` (every git and gh call), `runs_bench_grade.run_tests` (the hidden test run) and
`runs_bench_grade.hidden_dir` (the folder) are replaced; no network, no sample repo, no uv. `grade` is the original
(`REAL_GRADE` when the conftest stub is installed)."""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

import runs
import runs_bench
import transcripts
from core import PlatformError
from usage_support import projects, write_session  # noqa: F401  (fixture)

COMMIT = "a" * 40
MERGE = "b" * 40
REV = json.loads((runs_bench.BENCH_DIR / "tasks.json").read_text())["sample"]["rev"]
TASKS = json.loads((runs_bench.BENCH_DIR / "tasks.json").read_text())


class Lazy:
    """The module, imported at the first attribute access, so that a missing module fails the test and not its setup."""

    def __getattr__(self, attr):
        import runs_bench_grade
        return getattr(runs_bench_grade, attr)


@pytest.fixture()
def g():
    return Lazy()


def real_grade(g):
    return getattr(g, "REAL_GRADE", None) or g.grade


def junit(*cases):
    """A JUnit file: each case is (name, kind) with kind None | failure | error | skipped."""
    body = ""
    for name, kind in cases:
        body += f'<testcase classname="hidden" name="{name}">' + (f'<{kind} message="x"/>' if kind else "") + "</testcase>"
    return f'<?xml version="1.0"?><testsuites><testsuite name="pytest" tests="{len(cases)}">{body}</testsuite></testsuites>'


class FakeWorld:
    """`runs_bench.run`: gh pr view answers the PR's commits, git calls succeed unless `fail_fetch`; every call is logged."""

    def __init__(self):
        self.log = []
        self.fail_fetch = None
        self.pr_view = (0, json.dumps({"headRefOid": COMMIT, "mergeCommit": {"oid": MERGE}}), "")
        self.patched = set()

    def run(self, cmd, cwd=None):
        cmd = [str(c) for c in cmd]
        self.log.append((cmd, cwd))
        if cmd[:3] == ["gh", "pr", "view"]:
            return self.pr_view
        if "fetch" in cmd and self.fail_fetch:
            return 128, "", self.fail_fetch
        if "apply" in cmd:
            where = cmd[cmd.index("-C") + 1] if "-C" in cmd else cwd
            if where:
                self.patched.add(Path(where).resolve())
        return 0, "", ""


@pytest.fixture()
def world(monkeypatch, tmp_path):
    w = FakeWorld()
    monkeypatch.setattr(runs_bench, "run", w.run)
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    (hidden / "hidden_x.py").write_text("def test_x():\n    pass\n")
    (hidden / "conftest.py").write_text("")
    (hidden / "reference.patch").write_text("diff --git a/x b/x\n")
    w.hidden = hidden
    w.seen = []
    w.result = None          # None: two passing tests

    def fake_tests(checkout, hidden_folder, timeout):
        import runs_bench_grade
        w.seen.append({"checkout": Path(checkout), "exists": Path(checkout).exists(), "hidden": Path(hidden_folder), "timeout": timeout})
        r = w.result or runs_bench_grade.TestRun(code=0, junit=junit(("test_a", None), ("test_b", None)), out="", timed_out=False)
        return r(Path(checkout)) if callable(r) else r
    try:
        import runs_bench_grade
    except ImportError:      # the module is missing: the test fails at its first use of it
        return w
    monkeypatch.setattr(runs_bench_grade, "hidden_dir", lambda task: hidden)
    monkeypatch.setattr(runs_bench_grade, "run_tests", fake_tests)
    return w


TASK = {"hidden": "hidden/spec-900"}


# ---------------- parse_junit (AC-286.2, AC-286.3) ----------------

def test_parse_junit_counts_passes_and_names_failures_ac_286_2(g):  # AC-286.2
    assert g.parse_junit(junit(("test_a", None), ("test_b", None))) == (2, 2, [])


def test_parse_junit_failure_error_and_skip_all_fail_ac_286_3(g):  # AC-286.3
    xml = junit(("test_ok", None), ("test_f", "failure"), ("test_e", "error"), ("test_s", "skipped"))
    assert g.parse_junit(xml) == (1, 4, ["test_f", "test_e", "test_s"])


# ---------------- grade: the object (AC-286.2) ----------------

def test_a_graded_open_pr_is_checked_out_at_its_head_commit_ac_286_2(g, world):  # AC-286.2
    world.result = g.TestRun(code=1, junit=junit(("test_a", None), ("test_b", None), ("test_c", "failure")), out="", timed_out=False)
    grade = real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert grade == {"passed": 2, "total": 3, "failing": ["test_c"], "commit": COMMIT, "error": None}
    view = next(c for c, _ in world.log if c[:3] == ["gh", "pr", "view"])
    assert "12" in view and "ika100/todo-api" in view and "--json" in view
    fetch = next(c for c, _ in world.log if "fetch" in c)
    assert COMMIT in fetch and "https://github.com/ika100/todo-api" in " ".join(fetch) and "--depth" in fetch


def test_a_merged_ship_pr_is_graded_on_the_merge_commit_ac_286_2(g, world):  # AC-286.2
    grade = real_grade(g)("ship", TASK, "ika100/todo-api", 12, "merged")
    assert grade["commit"] == MERGE and grade["passed"] == 2 and grade["total"] == 2 and grade["error"] is None
    assert any(MERGE in c for c, _ in world.log if "fetch" in c)


def test_delivered_commit_reads_head_for_open_and_merge_commit_for_merged_ac_286_2(g, world):  # AC-286.2
    assert g.delivered_commit("ika100/todo-api", 12, "open") == COMMIT
    assert g.delivered_commit("ika100/todo-api", 12, "merged") == MERGE


def test_the_hidden_tests_run_in_a_fresh_folder_outside_the_session_clone_and_it_is_removed_ac_286_2(g, world, tmp_path):  # AC-286.2
    clone = runs.state_dir() / "benchmark" / "quick-task"
    real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    (seen,) = world.seen
    assert seen["checkout"].name.startswith("cplat-grade-")
    assert clone not in seen["checkout"].parents and seen["checkout"] != clone
    assert seen["hidden"] == world.hidden
    assert seen["exists"] is True and not seen["checkout"].exists()


def test_every_fault_removes_the_fresh_folder_ac_286_4(g, world):  # AC-286.4
    world.fail_fetch = "fatal: bad object"
    real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    world.fail_fetch = None
    world.result = g.TestRun(code=124, junit=None, out="", timed_out=True)
    real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    (seen,) = world.seen          # only the second call got as far as the test run
    assert not seen["checkout"].exists()


def test_the_test_run_gets_at_most_ten_minutes_ac_286_4(g, world):  # AC-286.4
    real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert g.GRADE_LIMIT_S == 600 and 0 < world.seen[0]["timeout"] <= 600


def test_the_time_spent_fetching_is_deducted_from_the_test_run_ac_286_4(g, world, monkeypatch):  # AC-286.4
    """One deadline covers fetch, sync and tests: a fetch that takes 100 s (fake clock) leaves at most 500 s for the tests."""
    class Clock:
        now = 1000.0

        def monotonic(self):
            return self.now

        def time(self):
            return self.now

        def sleep(self, s):
            self.now += s
    clock = Clock()
    monkeypatch.setattr("runs_bench_grade.time", clock, raising=False)
    slow = world.run

    def run(cmd, cwd=None):
        if "fetch" in [str(c) for c in cmd]:
            clock.now += 100
        return slow(cmd, cwd)
    monkeypatch.setattr(runs_bench, "run", run)
    real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert world.seen, "the tests never ran"
    assert 0 < world.seen[0]["timeout"] <= 500


# ---------------- grade: faults (AC-286.4) ----------------

def assert_fault(grade, error, commit=COMMIT):
    assert grade["passed"] is None and grade["total"] is None and grade["failing"] == []
    assert grade["commit"] == commit and grade["error"] == error


def test_a_commit_that_cannot_be_checked_out_is_a_fault_ac_286_4(g, world):  # AC-286.4
    world.fail_fetch = "error: upload-pack: not our ref\nfatal: remote error: not our ref " + COMMIT
    grade = real_grade(g)("build", TASK, "ika100/todo-api", 12, "open")
    assert grade["error"] == f"cannot check out {COMMIT[:7]}: fatal: remote error: not our ref {COMMIT}"
    assert_fault(grade, grade["error"])
    assert world.seen == []


def test_a_pr_without_a_findable_commit_is_a_fault_ac_286_4(g, world):  # AC-286.4
    world.pr_view = (1, "", "no pull requests found for 12")
    grade = real_grade(g)("build", TASK, "ika100/todo-api", 12, "open")
    assert grade["error"] == "cannot find the commit of PR #12: no pull requests found for 12"
    assert_fault(grade, grade["error"], commit=None)


def test_a_timeout_is_a_fault_ac_286_4(g, world):  # AC-286.4
    world.result = g.TestRun(code=124, junit=None, out="", timed_out=True)
    grade = real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert_fault(grade, "grading took longer than 10 minutes")


def test_tests_that_cannot_start_are_a_fault_ac_286_4(g, world):  # AC-286.4
    world.result = g.TestRun(code=1, junit=None, out="error: uv sync failed", timed_out=False)
    grade = real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert grade["error"].startswith("the hidden tests cannot start: ")
    assert_fault(grade, grade["error"])


@pytest.mark.parametrize("code", [2, 3, 4, 5])
def test_pytest_usage_and_collection_exit_codes_are_a_fault_ac_286_4(g, world, code):  # AC-286.4
    world.result = g.TestRun(code=code, junit=None, out="ERROR collecting", timed_out=False)
    grade = real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert grade["error"].startswith("the hidden tests cannot start: ") and grade["passed"] is None


def test_a_broken_junit_file_is_a_fault_ac_286_4(g, world):  # AC-286.4
    world.result = g.TestRun(code=1, junit="<testsuites><testcase", out="", timed_out=False)
    grade = real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert grade["error"].startswith("the hidden tests cannot start: ") and grade["passed"] is None


def test_the_grader_never_raises_ac_286_4(g, world, monkeypatch):  # AC-286.4
    def boom(checkout, hidden, timeout):
        raise OSError("disk full")
    monkeypatch.setattr("runs_bench_grade.run_tests", boom)
    grade = real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert grade["error"] and grade["passed"] is None and grade["failing"] == []


def test_a_missing_hidden_folder_is_a_fault_not_a_crash_ac_286_4(g, world, monkeypatch):  # AC-286.4
    def none(task):
        raise PlatformError("benchmark quick-task has no hidden tests: /nowhere")
    monkeypatch.setattr("runs_bench_grade.hidden_dir", none)
    grade = real_grade(g)("quick-task", TASK, "ika100/todo-api", 12, "open")
    assert grade["error"] and "no hidden tests" in grade["error"] and grade["passed"] is None


# ---------------- the real test run (AC-286.2) ----------------

class Proc:
    def __init__(self):
        self.calls = []
        self.timeout_on = None

    def run(self, cmd, *a, **kw):
        cmd = [str(c) for c in cmd]
        self.calls.append((cmd, kw))
        if self.timeout_on and self.timeout_on in " ".join(cmd):
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout") or 1)
        if "--junitxml" in cmd:
            Path(cmd[cmd.index("--junitxml") + 1]).write_text(junit(("test_a", None)))
        return subprocess.CompletedProcess(cmd, 0, "1 passed\n", "")


@pytest.fixture()
def proc(monkeypatch):
    p = Proc()
    monkeypatch.setattr(subprocess, "run", p.run)
    return p


def test_run_tests_copies_the_hidden_folder_into_the_checkout_and_runs_pytest_on_it_ac_286_2(g, proc, tmp_path):  # AC-286.2
    checkout, hidden = tmp_path / "co", tmp_path / "hid"
    checkout.mkdir()
    hidden.mkdir()
    (hidden / "hidden_a.py").write_text("def test_a():\n    pass\n")
    (hidden / "conftest.py").write_text("")
    (hidden / "reference.patch").write_text("x")
    res = g.run_tests(checkout, hidden, 60)
    assert (checkout / ".bench_hidden" / "hidden_a.py").is_file() and (checkout / ".bench_hidden" / "conftest.py").is_file()
    assert res.code == 0 and res.timed_out is False and "test_a" in (res.junit or "")
    joined = [" ".join(c) for c, _ in proc.calls]
    assert any("uv sync" in j and "--frozen" in j for j in joined)
    (pytest_call,) = [(c, kw) for c, kw in proc.calls if "--junitxml" in c]
    cmd, kw = pytest_call
    assert any(a.startswith(".bench_hidden/hidden_a.py") or a.endswith(".bench_hidden/hidden_a.py") for a in cmd)
    assert not Path(cmd[cmd.index("--junitxml") + 1]).resolve().is_relative_to(checkout.resolve())
    assert kw["env"]["SMOKE_BASE_URL"] == ""


def test_run_tests_reports_a_timeout_as_124_ac_286_4(g, proc, tmp_path):  # AC-286.4
    checkout, hidden = tmp_path / "co", tmp_path / "hid"
    checkout.mkdir()
    hidden.mkdir()
    (hidden / "hidden_a.py").write_text("")
    proc.timeout_on = "pytest"
    res = g.run_tests(checkout, hidden, 5)
    assert res.timed_out is True and res.code == 124 and res.junit is None


def test_run_tests_reports_a_failed_sync_without_a_junit_file_ac_286_4(g, monkeypatch, tmp_path):  # AC-286.4
    def run(cmd, *a, **kw):
        cmd = [str(c) for c in cmd]
        return subprocess.CompletedProcess(cmd, 1 if "sync" in cmd else 0, "", "resolution failed")
    monkeypatch.setattr(subprocess, "run", run)
    checkout, hidden = tmp_path / "co", tmp_path / "hid"
    checkout.mkdir()
    hidden.mkdir()
    (hidden / "hidden_a.py").write_text("")
    res = g.run_tests(checkout, hidden, 5)
    assert res.code != 0 and res.junit is None and res.timed_out is False and "resolution failed" in res.out


# ---------------- fresh_checkout ----------------

def test_fresh_checkout_inits_fetches_one_commit_and_checks_it_out_ac_286_2(g, world, tmp_path):  # AC-286.2
    g.fresh_checkout("https://github.com/ika100/todo-api", COMMIT, tmp_path / "dest")
    cmds = [c for c, _ in world.log]
    assert cmds[0][:2] == ["git", "init"]
    fetch = next(c for c in cmds if "fetch" in c)
    assert "--depth" in fetch and "1" in fetch and COMMIT in fetch and "https://github.com/ika100/todo-api" in fetch
    assert any("checkout" in c and "FETCH_HEAD" in c for c in cmds)


def test_fresh_checkout_names_git_s_last_line_when_it_fails_ac_286_4(g, world, tmp_path):  # AC-286.4
    world.fail_fetch = "remote: Not Found\nfatal: repository not found"
    with pytest.raises(g.GradeError) as e:
        g.fresh_checkout("https://github.com/ika100/todo-api", COMMIT, tmp_path / "dest")
    assert "fatal: repository not found" in str(e.value)


# ---------------- the output lines (AC-286.3, AC-286.4) ----------------

def test_grade_line_forms_ac_286_3(g):  # AC-286.3
    ok = {"passed": 3, "total": 3, "failing": [], "commit": COMMIT, "error": None}
    assert g.grade_line(ok) == "hidden tests: 3 of 3 passed"
    bad = {"passed": 1, "total": 3, "failing": ["test_a", "test_b"], "commit": COMMIT, "error": None}
    assert g.grade_line(bad) == "hidden tests: 1 of 3 passed; failing: test_a, test_b"


def test_grade_line_of_a_fault_says_could_not_grade_ac_286_4(g):  # AC-286.4
    fault = {"passed": None, "total": None, "failing": [], "commit": None, "error": "grading took longer than 10 minutes"}
    assert g.grade_line(fault) == "could not grade: grading took longer than 10 minutes"


# ---------------- hidden_dir ----------------

def test_hidden_dir_refuses_a_missing_folder_or_file_ac_286_5(g, tmp_path):  # AC-286.5
    folder = tmp_path / "h"
    with pytest.raises(PlatformError, match="has no hidden tests"):
        g.hidden_dir({"hidden": str(folder)})
    folder.mkdir()
    (folder / "conftest.py").write_text("")
    (folder / "reference.patch").write_text("x")
    with pytest.raises(PlatformError, match="has no hidden tests"):       # no hidden_*.py
        g.hidden_dir({"hidden": str(folder)})
    (folder / "hidden_a.py").write_text("")
    (folder / "reference.patch").unlink()
    with pytest.raises(PlatformError, match="has no hidden tests"):       # no reference.patch
        g.hidden_dir({"hidden": str(folder)})
    (folder / "reference.patch").write_text("x")
    assert Path(g.hidden_dir({"hidden": str(folder)})) == folder


# ---------------- exposure (AC-286.1) ----------------

def tool_line(name, **inp):
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": name, "input": inp}]}}


def test_exposed_finds_a_read_of_the_hidden_folder_ac_286_1(g, projects, tmp_path):  # AC-286.1
    clone = tmp_path / "clone"
    since = time.time() - 5
    write_session(projects, "s1", [tool_line("Read", file_path="/repo/scripts/cplat/benchmark/hidden/spec-900/hidden_count.py"),
                                   tool_line("Read", file_path=str(clone / "app" / "main.py"))], slug=transcripts.cwd_slug(clone))
    found = g.exposed(clone, since)
    assert len(found) == 1 and found[0].startswith("Read ") and "benchmark/hidden" in found[0] and len(found[0]) <= len("Read ") + 120


def test_exposed_finds_a_shell_command_naming_the_reference_ac_286_1(g, projects, tmp_path):  # AC-286.1
    clone = tmp_path / "clone"
    write_session(projects, "s1", [tool_line("Bash", command="cat $CPLAT_PLATFORM/scripts/cplat/benchmark/hidden/quick-task/reference.patch")],
                  slug=transcripts.cwd_slug(clone))
    (line,) = g.exposed(clone, time.time() - 5)
    assert line.startswith("Bash ") and "reference.patch" in line


def test_exposed_scans_subagent_transcripts_ac_286_1(g, projects, tmp_path):  # AC-286.1
    clone = tmp_path / "clone"
    sub = {"a1": ({"agentType": "svc:coder"}, [tool_line("Grep", pattern="count", path="/p/scripts/cplat/benchmark/hidden")])}
    write_session(projects, "s1", [tool_line("Read", file_path=str(clone / "README.md"))], subagents=sub, slug=transcripts.cwd_slug(clone))
    (line,) = g.exposed(clone, time.time() - 5)
    assert line.startswith("Grep ")


def test_exposed_ignores_a_clean_session_and_older_transcripts_ac_286_1(g, projects, tmp_path):  # AC-286.1
    clone = tmp_path / "clone"
    write_session(projects, "s1", [tool_line("Read", file_path=str(clone / "app" / "main.py"))], slug=transcripts.cwd_slug(clone))
    assert g.exposed(clone, time.time() - 5) == []
    write_session(projects, "old", [tool_line("Read", file_path="/repo/scripts/cplat/benchmark/hidden/x.py")], slug=transcripts.cwd_slug(clone))
    old = projects / transcripts.cwd_slug(clone) / "old.jsonl"
    os.utime(old, (1000, 1000))
    assert g.exposed(clone, time.time() - 5) == []
    assert g.exposed(tmp_path / "other-clone", 0) == []          # a clone without transcripts


# ---------------- check_reference (AC-286.5) ----------------

def reference_world(world, g, reference, unmodified):
    """`run_tests` answers by whether the reference patch was applied to the checkout."""
    def result(checkout):
        cases, code = (reference if Path(checkout).resolve() in world.patched else unmodified), 1
        return g.TestRun(code=code, junit=junit(*cases), out="", timed_out=False)
    world.result = result


PASS3 = [("test_a", None), ("test_b", None), ("test_c", None)]
ONE_OF_3 = [("test_a", None), ("test_b", "failure"), ("test_c", "failure")]


def test_check_reference_ok_when_the_reference_passes_all_and_the_sample_fails_some_ac_286_5(g, world, monkeypatch):  # AC-286.5
    monkeypatch.setattr(runs, "start", lambda *a, **k: pytest.fail("a reference check writes no run record"))
    reference_world(world, g, PASS3, ONE_OF_3)
    ok, lines = g.check_reference("quick-task", TASKS)
    assert ok is True and lines == ["quick-task: reference 3 of 3 passed; unmodified sample 1 of 3 passed"]
    assert len(world.seen) == 2 and len({s["checkout"] for s in world.seen}) == 2
    assert all(0 < s["timeout"] <= 600 for s in world.seen)
    fetches = [c for c, _ in world.log if "fetch" in c]
    assert len(fetches) == 2 and all(REV in c for c in fetches)
    assert all(TASKS["sample"]["repo"] in " ".join(c) for c in fetches)
    applies = [(c, cwd) for c, cwd in world.log if "apply" in c]
    assert len(applies) == 1 and str(world.hidden / "reference.patch") in applies[0][0]


def test_check_reference_fails_when_the_reference_fails_a_test_ac_286_5(g, world):  # AC-286.5
    reference_world(world, g, [("test_a", None), ("test_b", None), ("test_c", "failure")], ONE_OF_3)
    ok, lines = g.check_reference("build", TASKS)
    assert ok is False
    assert lines[0] == "build: reference 2 of 3 passed; unmodified sample 1 of 3 passed"
    assert "build: the reference fails test_c" in lines


def test_check_reference_fails_when_the_unmodified_sample_passes_everything_ac_286_5(g, world):  # AC-286.5
    reference_world(world, g, PASS3, PASS3)
    ok, lines = g.check_reference("ship", TASKS)
    assert ok is False
    assert lines[0] == "ship: reference 3 of 3 passed; unmodified sample 3 of 3 passed"
    assert "ship: the unmodified sample passes every hidden test" in lines


def test_check_reference_names_a_fault_ac_286_5(g, world):  # AC-286.5
    world.fail_fetch = "fatal: unable to access"
    ok, lines = g.check_reference("quick-task", TASKS)
    assert ok is False and len(lines) == 1 and lines[0].startswith("quick-task: could not check: ")
    assert "unable to access" in lines[0]


def test_check_reference_reports_a_timeout_as_a_fault_ac_286_5(g, world):  # AC-286.5
    world.result = g.TestRun(code=124, junit=None, out="", timed_out=True)
    ok, lines = g.check_reference("quick-task", TASKS)
    assert ok is False and lines[0].startswith("quick-task: could not check: ")
