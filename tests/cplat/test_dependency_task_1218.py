"""#1218: a new package is added by a dependency task (only manifest and lock files, no criteria), and the build runs that
task before the acceptance tests import the package. `cplat spec check` refuses a manifest beside code in a plan not yet
built; `cplat component build schedule` names the dependency tasks on its `before tests:` line."""
import pytest

import buildcmd
import replan
import spec
from test_spec import edit_plan, make

T1 = "{id: t1, title: model, files: [a.py], covers: [AC-007.1], parallel_safe: true, depends_on: []}"


@pytest.fixture(autouse=True)
def no_shape(monkeypatch):
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)


def plan_errors(s):
    return spec.check_plan(s, *s.plan)


def test_a_manifest_beside_code_is_refused_before_the_build(tmp_path):
    make(tmp_path, status="approved")
    s = edit_plan(tmp_path, T1, T1.replace("files: [a.py]", "files: [a.py, pyproject.toml, uv.lock]"))
    errs = plan_errors(s)
    assert len(errs) == 1 and errs[0].startswith("task t1: pyproject.toml, uv.lock beside code")


def test_a_manifest_in_a_task_with_criteria_is_refused(tmp_path):
    make(tmp_path, status="approved")
    s = edit_plan(tmp_path, T1, T1.replace("files: [a.py]", "files: [package.json]"))
    assert [e for e in plan_errors(s) if e.startswith("task t1:")]


def test_a_dependency_task_passes_and_runs_before_the_tests(tmp_path):
    make(tmp_path, status="approved")
    t0 = "{id: t0, title: deps, files: [pyproject.toml, uv.lock], covers: [], parallel_safe: true, depends_on: []}"
    s = edit_plan(tmp_path, f"  - {T1}", f"  - {t0}\n  - {T1}")
    assert plan_errors(s) == []
    tasks = {t["id"]: t for t in s.plan[0]["tasks"]}
    assert spec.before_tests(tasks["t0"]) and not spec.before_tests(tasks["t1"])


def test_a_dependency_task_cannot_wait_for_another_task(tmp_path):
    make(tmp_path, status="approved")
    t0 = "{id: t0, title: deps, files: [go.mod, go.sum], covers: [], parallel_safe: true, depends_on: [t1]}"
    s = edit_plan(tmp_path, f"  - {T1}", f"  - {T1}\n  - {t0}")
    assert [e for e in plan_errors(s) if e.startswith("task t0:")]


@pytest.mark.parametrize("status", ["building", "done"])
def test_a_plan_already_building_is_left_alone(tmp_path, status):
    make(tmp_path, status=status)
    s = edit_plan(tmp_path, T1, T1.replace("files: [a.py]", "files: [a.py, pyproject.toml]"))
    assert plan_errors(s) == []


def test_a_done_task_and_a_gitops_task_are_left_alone(tmp_path):
    make(tmp_path, status="approved")
    s = edit_plan(tmp_path, T1, T1.replace("files: [a.py]", "files: [a.py, pyproject.toml]").replace("depends_on: []", "depends_on: [], done: true"))
    assert plan_errors(s) == []


@pytest.mark.parametrize("path", ["web/package.json", "App/App.csproj", "requirements-dev.txt", "build.gradle.kts"])
def test_dependency_files_by_name(path):
    assert spec.dependency_file(path)
    assert not spec.dependency_file("src/pyproject_tools.py")


@pytest.mark.parametrize("path", ["devbox.json", "devbox.lock", "pnpm-workspace.yaml", "global.json",
                                  ".config/dotnet-tools.json", "gradle/libs.versions.toml"])
def test_dev_environment_files_are_dependency_files_1239(path):
    assert spec.dependency_file(path)


def test_a_devbox_package_task_passes_and_runs_before_the_tests_1239(tmp_path, monkeypatch):
    """#1239: a task adding a devbox package (postgresql for the test fixtures) runs before the acceptance tests, so
    `cplat spec check` passes it as a dependency task and the schedule names it on its `before tests:` line."""
    monkeypatch.setattr(replan, "history", lambda repo, spec_id: [])
    make(tmp_path, status="approved")
    t4 = "{id: t4, title: postgres, files: [devbox.json, devbox.lock], covers: [], parallel_safe: true, depends_on: []}"
    s = edit_plan(tmp_path, f"  - {T1}", f"  - {T1}\n  - {t4}")
    assert plan_errors(s) == []
    assert buildcmd.schedule(tmp_path, "7")["before_tests"] == ["t4"]
    s = edit_plan(tmp_path, "files: [devbox.json, devbox.lock]", "files: [a.py, devbox.json, devbox.lock]")
    assert [e for e in plan_errors(s) if e.startswith("task t4: devbox.json, devbox.lock beside code")]


def test_the_schedule_names_the_dependency_tasks_before_the_tests(tmp_path, monkeypatch):
    monkeypatch.setattr(replan, "history", lambda repo, spec_id: [])
    make(tmp_path, status="building")
    t0 = "{id: t0, title: deps, files: [pyproject.toml, uv.lock], covers: [], parallel_safe: true, depends_on: []}"
    edit_plan(tmp_path, f"  - {T1}", f"  - {t0}\n  - {T1}")
    data = buildcmd.schedule(tmp_path, "7")
    assert data["before_tests"] == ["t0"]
    assert "before tests: t0" in buildcmd.schedule_text(data)
    edit_plan(tmp_path, "depends_on: []}\n  - {id: t1", "depends_on: [], done: true}\n  - {id: t1")
    assert buildcmd.schedule(tmp_path, "7")["before_tests"] == []
