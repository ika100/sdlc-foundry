"""Unit tests of `runs_bench_grade` (spec 286, t1): JUnit parsing, the fault texts, the deadline, the temp folder, the exposure scan,
the output lines and the reference check, with fake `runs_bench.run` and `run_tests` seams (no network, no uv)."""
import json
import os
import time
from pathlib import Path

import pytest

import runs_bench
import runs_bench_grade as rbg
import transcripts
from core import PlatformError
from usage_support import projects, write_session  # noqa: F401  (fixture)

COMMIT = "c" * 40
REAL = rbg.REAL_GRADE if hasattr(rbg, "REAL_GRADE") else rbg.grade
OK_XML = '<testsuites><testsuite><testcase name="a"/><testcase name="b"/></testsuite></testsuites>'


def xml_of(*cases):
    body = "".join(f'<testcase name="{n}">' + (f"<{k}/>" if k else "") + "</testcase>" for n, k in cases)
    return f"<testsuites><testsuite>{body}</testsuite></testsuites>"


@pytest.fixture()
def world(monkeypatch, tmp_path):
    state = {"fetch_err": None, "view": (0, json.dumps({"headRefOid": COMMIT, "mergeCommit": {"oid": "d" * 40}}), ""),
             "result": rbg.TestRun(0, OK_XML, "", False), "folders": []}

    def run(cmd, cwd=None):
        cmd = [str(c) for c in cmd]
        if cmd[:3] == ["gh", "pr", "view"]:
            return state["view"]
        if "fetch" in cmd and state["fetch_err"]:
            return 128, "", state["fetch_err"]
        return 0, "", ""

    def tests(checkout, hidden, timeout):
        state["folders"].append(Path(checkout))
        state["timeout"] = timeout
        return state["result"]
    hidden = tmp_path / "hid"
    hidden.mkdir()
    monkeypatch.setattr(runs_bench, "run", run)
    monkeypatch.setattr(rbg, "run_tests", tests)
    monkeypatch.setattr(rbg, "hidden_dir", lambda task: hidden)
    return state


def test_parse_junit_pass_failure_error_skip_and_malformed():
    assert rbg.parse_junit(xml_of(("a", None), ("b", None))) == (2, 2, [])
    assert rbg.parse_junit(xml_of(("a", None), ("b", "failure"), ("c", "error"), ("d", "skipped"))) == (1, 4, ["b", "c", "d"])
    with pytest.raises(ValueError):
        rbg.parse_junit("<testsuites><testcase")


def test_fault_texts(world):
    world["fetch_err"] = "x\nfatal: nope"
    assert REAL("build", {}, "o/r", 3, "open")["error"] == f"cannot check out {COMMIT[:7]}: fatal: nope"
    world["fetch_err"] = None
    world["view"] = (1, "", "boom")
    g = REAL("build", {}, "o/r", 3, "open")
    assert g["error"] == "cannot find the commit of PR #3: boom" and g["commit"] is None
    world["view"] = (0, json.dumps({"headRefOid": COMMIT, "mergeCommit": None}), "")
    world["result"] = rbg.TestRun(124, None, "", True)
    assert REAL("build", {}, "o/r", 3, "open")["error"] == "grading took longer than 10 minutes"
    world["result"] = rbg.TestRun(2, None, "bad option", False)
    assert REAL("build", {}, "o/r", 3, "open")["error"] == "the hidden tests cannot start: bad option"
    world["result"] = rbg.TestRun(1, None, "", False)
    assert REAL("build", {}, "o/r", 3, "open")["error"] == "the hidden tests cannot start: pytest exit code 1"


def test_a_merged_pr_is_graded_on_its_merge_commit(world):
    assert REAL("ship", {}, "o/r", 3, "merged")["commit"] == "d" * 40


def test_an_exhausted_deadline_is_a_timeout_without_running_tests(world, monkeypatch):
    class Clock:
        now = 0.0

        def monotonic(self):
            self.now += 700.0       # every look at the clock is 700 s later
            return self.now
    monkeypatch.setattr(rbg, "time", Clock())
    assert REAL("build", {}, "o/r", 3, "open")["error"] == "grading took longer than 10 minutes"
    assert world["folders"] == []


def test_the_fresh_folder_is_removed_on_success_and_fault(world):
    REAL("build", {}, "o/r", 3, "open")
    world["result"] = rbg.TestRun(124, None, "", True)
    REAL("build", {}, "o/r", 3, "open")
    assert len(world["folders"]) == 2 and not any(f.exists() for f in world["folders"])


def test_the_hidden_tests_judge_failures(world):
    world["result"] = rbg.TestRun(1, xml_of(("a", None), ("b", "failure")), "", False)
    assert REAL("build", {}, "o/r", 3, "open") == {"passed": 1, "total": 2, "failing": ["b"], "commit": COMMIT, "error": None}


def test_hidden_dir_names_the_workflow_in_the_error():
    with pytest.raises(PlatformError, match="benchmark quick-task has no hidden tests"):
        rbg._hidden("quick-task", {})


def test_run_tests_returns_without_a_junit_file_when_pytest_wrote_none(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 4, "usage", ""))
    (tmp_path / "co").mkdir()
    (tmp_path / "h").mkdir()
    (tmp_path / "h" / "hidden_a.py").write_text("")
    res = rbg.run_tests(tmp_path / "co", tmp_path / "h", 5)
    assert res.code == 4 and res.junit is None and not res.timed_out
    assert not (tmp_path / "co" / ".bench_hidden" / "reference.patch").exists()


def line(name, **inp):
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": name, "input": inp}]}}


def test_exposure_in_a_subagent_transcript_and_not_in_an_older_file(projects, tmp_path):
    clone = tmp_path / "clone"
    slug = transcripts.cwd_slug(clone)
    sub = {"a1": ({"agentType": "svc:coder"}, [line("Read", file_path="/p/scripts/cplat/benchmark/hidden/x.py")])}
    write_session(projects, "s1", [line("Read", file_path="/clean")], subagents=sub, slug=slug)
    write_session(projects, "old", [line("Read", file_path="/p/scripts/cplat/benchmark/hidden/y.py")], slug=slug)
    os.utime(projects / slug / "old.jsonl", (1000, 1000))
    found = rbg.exposed(clone, time.time() - 5)
    assert len(found) == 1 and found[0].startswith("Read ")


def test_exposure_matches_the_absolute_hidden_path(projects, tmp_path):
    clone = tmp_path / "clone"
    path = str((runs_bench.BENCH_DIR / "hidden").resolve())
    write_session(projects, "s1", [line("Bash", command=f"ls {path}")], slug=transcripts.cwd_slug(clone))
    assert len(rbg.exposed(clone, 0)) == 1


def test_grade_line_forms():
    assert rbg.grade_line({"passed": 2, "total": 2, "failing": [], "commit": COMMIT, "error": None}) == "hidden tests: 2 of 2 passed"
    assert rbg.grade_line({"passed": 1, "total": 2, "failing": ["b"], "commit": COMMIT, "error": None}) == "hidden tests: 1 of 2 passed; failing: b"
    assert rbg.grade_line({"passed": None, "total": None, "failing": [], "commit": None, "error": "e"}) == "could not grade: e"


TASKS = {"sample": {"repo": "o/r", "rev": "r" * 40}, "workflows": {"build": {"hidden": "x"}}}


def test_check_reference_outcomes(world, monkeypatch):
    seen = []

    def tests(checkout, hidden, timeout):
        seen.append(Path(checkout))
        return world["answers"][len(seen) - 1]
    monkeypatch.setattr(rbg, "run_tests", tests)
    ok_run = rbg.TestRun(0, xml_of(("a", None), ("b", None)), "", False)
    half = rbg.TestRun(1, xml_of(("a", None), ("b", "failure")), "", False)
    world["answers"] = [ok_run, half]
    assert rbg.check_reference("build", TASKS) == (True, ["build: reference 2 of 2 passed; unmodified sample 1 of 2 passed"])
    assert not any(p.exists() for p in seen)
    seen.clear()
    world["answers"] = [half, half]
    ok, lines = rbg.check_reference("build", TASKS)
    assert not ok and lines[1] == "build: the reference fails b"
    seen.clear()
    world["answers"] = [ok_run, ok_run]
    ok, lines = rbg.check_reference("build", TASKS)
    assert not ok and lines[1] == "build: the unmodified sample passes every hidden test"


def test_check_reference_fetch_fault_and_missing_hidden_tests(world, monkeypatch):
    world["fetch_err"] = "fatal: gone"
    ok, lines = rbg.check_reference("build", TASKS)
    assert not ok and lines == [f"build: could not check: cannot check out {'r' * 7}: fatal: gone"]

    def none(task):
        raise PlatformError("benchmark task has no hidden tests: /x")
    monkeypatch.setattr(rbg, "hidden_dir", none)
    with pytest.raises(PlatformError, match="benchmark build has no hidden tests"):
        rbg.check_reference("build", TASKS)


def test_run_tests_installs_the_extras_into_the_checkouts_own_environment(monkeypatch, tmp_path):
    """The sample keeps pytest in an extra, and uv would overwrite the environment the caller's shell names."""
    import subprocess
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "/elsewhere/.venv")
    monkeypatch.setenv("VIRTUAL_ENV", "/elsewhere/.venv")
    calls = []

    def run(cmd, *a, **kw):
        calls.append(([str(c) for c in cmd], kw["env"]))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(subprocess, "run", run)
    checkout, hidden = tmp_path / "co", tmp_path / "hid"
    checkout.mkdir()
    hidden.mkdir()
    (hidden / "hidden_a.py").write_text("")
    rbg.run_tests(checkout, hidden, 5)
    assert [c[:2] for c, _ in calls] == [["uv", "sync"], ["uv", "run"]]
    for cmd, env in calls:
        assert "--all-extras" in cmd
        assert env["UV_PROJECT_ENVIRONMENT"] == str((checkout / ".venv").resolve()) and "VIRTUAL_ENV" not in env
