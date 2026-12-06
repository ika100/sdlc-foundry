"""Spec 234 acceptance tests: `cplat component build deps` adds the build's one dependency task, then settles or escalates
(AC-234.4, AC-234.5).

Seam: `cplat.main(["component", "build", "deps", <spec>, ...])` on the spec 172 `proj` repo (spec 007 `building`, a plan, two
acceptance test files), with the record file of the red check (`<git dir>/cplat-red-check.json`) written by the test. The build
prompt is read by its command lines only. Contract: design.md, "`cplat component build deps`".
"""
import json
import re
from pathlib import Path

import cplat
import spec
from test_160_lint_suppressions import g
from test_172_build_tests import SPEC_ID, commit
from test_205_build_red_check import pytest_repo

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "plugins" / "component" / "commands" / "build.md"

PKG_MISSING = {"node": "tests/test_acceptance.py::test_a", "kind": "package", "name": "testcontainers_234"}
FIXTURE_MISSING = {"node": "tests/test_hook.py::test_h", "kind": "fixture", "name": "no_such_fixture_234"}


def repo_with_deps_files(tmp_path):
    root = pytest_repo(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nname = "app"\ndependencies = []\n')
    (root / "uv.lock").write_text("version = 1\n")
    commit(root, "dependency files")
    return root


def write_record(root, missing):
    rec = {"head": g("rev-parse", "HEAD", cwd=root).strip(), "exit": 1, "files": {}, "at": "2026-12-06T10:00:00Z",
           "missing": missing}
    (root / ".git" / "cplat-red-check.json").write_text(json.dumps(rec))


def deps(capsys, root, *extra):
    capsys.readouterr()
    try:
        rc = cplat.main(["component", "build", "deps", SPEC_ID, *extra, "--repo", str(root)])
    except SystemExit as e:
        rc = e.code
    out = capsys.readouterr()
    return rc, out.out, out.err


def plan_tasks(root):
    return spec.read(root / "docs" / "specs" / SPEC_ID).plan[0]["tasks"]


def added_tasks(root):
    return [t for t in plan_tasks(root) if t.get("added_by") == "red-check"]


def subjects(root):
    return g("log", "--format=%s", cwd=root).splitlines()


# ---------------- AC-234.4: the task ----------------

def test_a_missing_dependency_adds_one_dependency_files_only_task_ac_234_4(tmp_path, capsys):  # AC-234.4
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING, FIXTURE_MISSING])
    rc, out, err = deps(capsys, root)
    assert rc == 3, err + out
    lines = out.splitlines()
    assert lines[0] == "DEPENDENCY TASK deps: package testcontainers_234, fixture no_such_fixture_234"
    assert lines[1].startswith("files: ") and "pyproject.toml" in lines[1] and "uv.lock" in lines[1]
    assert lines[2] == (f"next: a coder runs task deps (no isolation); cplat spec task-done {SPEC_ID} deps; "
                        f"run the red check again; then cplat component build deps {SPEC_ID}")
    [task] = added_tasks(root)
    assert task["id"] == "deps" and task["covers"] == [] and task["depends_on"] == [] and task["parallel_safe"] is False
    assert "testcontainers_234" in task["title"] and "no_such_fixture_234" in task["title"]
    assert {"pyproject.toml", "uv.lock"} <= set(task["files"]) and all(spec.dependency_file(f) for f in task["files"])
    assert spec.before_tests(task)                                             # the plan check runs it before the acceptance tests


def test_the_task_is_committed_on_the_branch_with_a_sign_off_and_the_plan_stays_valid_ac_234_4(tmp_path, capsys):  # AC-234.4
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    assert subjects(root)[0] == f"chore(plan): {SPEC_ID} add dependency task deps"
    assert "Signed-off-by:" in g("log", "-1", "--format=%B", cwd=root)
    assert g("status", "--porcelain", cwd=root).strip() == ""                    # committed, nothing left over
    assert [t["id"] for t in plan_tasks(root)][:2] == ["t1", "t2"]               # the plan's own tasks stay
    assert spec.check(spec.read(root / "docs" / "specs" / SPEC_ID)) == []


def test_an_existing_task_id_gets_the_deps_red_id_ac_234_4(tmp_path, capsys):  # AC-234.4
    root = repo_with_deps_files(tmp_path)
    plan = root / "docs" / "specs" / SPEC_ID / "plan.md"
    plan.write_text(plan.read_text().replace("  - {id: t2,", "  - {id: deps, title: x, files: [c.py], covers: [AC-007.2], parallel_safe: true, depends_on: []}\n  - {id: t2,"))
    commit(root, "a task named deps")
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    assert [t["id"] for t in added_tasks(root)] == ["deps-red"]


def test_the_schedule_lists_the_task_before_the_tests_ac_234_4(tmp_path, capsys):  # AC-234.4
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    capsys.readouterr()
    assert cplat.main(["component", "build", "schedule", SPEC_ID, "--repo", str(root)]) == 0
    out = capsys.readouterr().out
    before = out.split("before tests:")[1].splitlines()[0]
    assert "deps" in before


def test_no_missing_dependency_adds_nothing_ac_234_4(tmp_path, capsys):  # AC-234.4
    root = repo_with_deps_files(tmp_path)
    write_record(root, [])
    head = g("rev-parse", "HEAD", cwd=root)
    rc, out, err = deps(capsys, root)
    assert rc == 0 and out.strip() == "none: the red check reports no missing dependency", err
    assert added_tasks(root) == [] and g("rev-parse", "HEAD", cwd=root) == head


def test_no_record_file_is_exit_2_with_the_hint_ac_234_4(tmp_path, capsys):  # AC-234.4
    root = repo_with_deps_files(tmp_path)
    rc, out, err = deps(capsys, root)
    assert rc == 2
    assert f"deps: no red check recorded; run the line cplat component build tests {SPEC_ID} --red prints" in out + err
    assert added_tasks(root) == []


def test_the_json_form_names_the_state_ac_234_4(tmp_path, capsys):  # AC-234.4
    root = repo_with_deps_files(tmp_path)
    rc, out, _ = deps(capsys, root, "--json")
    assert rc == 2 and out.startswith("{") and json.loads(out)["state"] == "no-record"
    write_record(root, [PKG_MISSING])
    rc, out, _ = deps(capsys, root, "--json")
    assert out.startswith("{"), out
    doc = json.loads(out)
    assert rc == 3 and doc["state"] == "added" and doc["task"] == "deps" and doc["spec"] == SPEC_ID
    assert doc["missing"] == [PKG_MISSING] and doc["cause"] is None


# ---------------- AC-234.5: settled or escalated ----------------

def test_a_dependency_file_changed_and_nothing_missing_settles_ac_234_5(tmp_path, capsys):  # AC-234.5
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    (root / "pyproject.toml").write_text('[project]\nname = "app"\ndependencies = ["testcontainers"]\n')
    commit(root, "chore(deps): add testcontainers")
    write_record(root, [])
    rc, out, err = deps(capsys, root)
    assert rc == 0, err + out
    assert out.strip() == "settled: the dependency task deps added package testcontainers_234"
    assert len(added_tasks(root)) == 1


def test_a_missing_dependency_after_the_task_escalates_as_environment_ac_234_5(tmp_path, capsys):  # AC-234.5
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    (root / "pyproject.toml").write_text('[project]\nname = "app"\ndependencies = ["other"]\n')
    commit(root, "chore(deps): add other")
    write_record(root, [PKG_MISSING, FIXTURE_MISSING])                           # still missing
    rc, out, _ = deps(capsys, root)
    assert rc == 4
    assert out.splitlines()[0] == ("ESCALATE: missing dependency after one dependency task: package testcontainers_234, "
                                   "fixture no_such_fixture_234; tests: tests/test_acceptance.py::test_a, tests/test_hook.py::test_h")
    assert out.splitlines()[1] == "CAUSE: environment"
    assert len(added_tasks(root)) == 1                                          # the task runs at most once per build


def test_a_coder_that_changed_no_dependency_file_escalates_even_when_nothing_is_missing_ac_234_5(tmp_path, capsys):  # AC-234.5
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    (root / "a.py").write_text("x = 2\n")
    commit(root, "not a dependency file")
    write_record(root, [])
    rc, out, _ = deps(capsys, root)
    assert rc == 4
    assert out.splitlines()[0] == ("ESCALATE: missing dependency after one dependency task: package testcontainers_234; "
                                   "tests: none recorded")
    assert out.splitlines()[1] == "CAUSE: environment"


def test_the_json_form_of_an_escalation_carries_reason_and_cause_ac_234_5(tmp_path, capsys):  # AC-234.5
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    rc, out, _ = deps(capsys, root, "--json")                                    # nothing changed, still missing
    assert out.startswith("{"), out
    doc = json.loads(out)
    assert rc == 4 and doc["state"] == "escalate" and doc["cause"] == "environment" and doc["task"] == "deps"
    assert doc["reason"].startswith("missing dependency after one dependency task: package testcontainers_234")
    rc, out, _ = deps(capsys, root)                                             # and again: no second task
    assert rc == 4 and len(added_tasks(root)) == 1


def test_a_rerun_after_settling_adds_no_second_task_ac_234_5(tmp_path, capsys):  # AC-234.5
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    (root / "uv.lock").write_text("version = 2\n")
    commit(root, "lock")
    write_record(root, [FIXTURE_MISSING])                                        # a new missing name after the one task
    rc, out, _ = deps(capsys, root)
    assert rc == 4 and "no_such_fixture_234" in out.splitlines()[0]
    assert len(added_tasks(root)) == 1


def test_the_plan_check_gets_no_new_rule_for_the_dependency_ac_234_5(tmp_path, capsys):  # AC-234.5
    root = repo_with_deps_files(tmp_path)
    write_record(root, [PKG_MISSING])
    assert deps(capsys, root)[0] == 3
    assert spec.check(spec.read(root / "docs" / "specs" / SPEC_ID)) == []


# ---------------- AC-234.4, AC-234.5: the build runs the command ----------------

def test_the_build_prompt_runs_the_deps_command_and_escalates_as_environment_ac_234_4():  # AC-234.4
    text = BUILD.read_text()
    assert re.search(r"cplat\s+component\s+build\s+deps", text)       # interface: the command line the build runs
    assert re.search(r"--cause\s+environment", text)                  # interface: the escalation flag it passes on exit 4
    assert re.search(r"missing dependency", text)                     # interface: the red-check line it routes
