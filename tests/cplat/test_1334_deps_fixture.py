"""Issue #1334: `cplat component build deps` settles a missing fixture fixed outside the dependency files, and an escalation
names each still-missing name once, from the current red run.

Seam: `cplat.main(["component", "build", "deps", <spec>, ...])` on the spec 234 test repo, with the red check record written by
the test (helpers from test_234_deps_task).
"""
import spec
from test_160_lint_suppressions import g
from test_172_build_tests import SPEC_ID, commit
from test_234_deps_task import added_tasks, deps, repo_with_deps_files, write_record

DB_URL = [{"node": f"tests/test_api.py::test_{i}", "kind": "fixture", "name": "database_url"} for i in range(3)]
PG = [{"node": f"tests/test_api.py::test_{i}", "kind": "fixture", "name": "postgres"} for i in range(3)]
PKG = [{"node": f"tests/test_api.py::test_{i}", "kind": "package", "name": "testcontainers_1334"} for i in range(3)]


def test_a_fixture_miss_fixed_in_conftest_settles(tmp_path, capsys):
    root = repo_with_deps_files(tmp_path)
    write_record(root, DB_URL + PG)
    assert deps(capsys, root)[0] == 3
    (root / "tests" / "conftest.py").write_text("import pytest\n\n@pytest.fixture\ndef database_url():\n    return 'x'\n")
    commit(root, "test: add the fixtures")
    write_record(root, [])                                                       # the red run: only missing behaviour left
    rc, out, err = deps(capsys, root)
    assert rc == 0, err + out
    assert "ESCALATE" not in out and out.startswith("settled:")
    assert len(added_tasks(root)) == 1


def test_a_settled_task_is_marked_done_so_the_ship_does_not_run_it_again(tmp_path, capsys):
    root = repo_with_deps_files(tmp_path)
    write_record(root, DB_URL)
    assert deps(capsys, root)[0] == 3
    (root / "tests" / "conftest.py").write_text("import pytest\n\n@pytest.fixture\ndef database_url():\n    return 'x'\n")
    commit(root, "test: add the fixture")
    write_record(root, [])
    assert deps(capsys, root)[0] == 0
    [task] = added_tasks(root)
    assert task.get("done") is True
    assert g("status", "--porcelain", "--untracked-files=no", cwd=root).strip() == ""   # committed
    assert deps(capsys, root)[0] == 0                                              # and a rerun still settles


def test_a_still_missing_package_escalates_once_per_name(tmp_path, capsys):
    root = repo_with_deps_files(tmp_path)
    write_record(root, PKG + DB_URL)
    assert deps(capsys, root)[0] == 3
    (root / "pyproject.toml").write_text('[project]\nname = "app"\ndependencies = ["other"]\n')
    commit(root, "chore(deps): add other")
    write_record(root, PKG)                                                       # the fixture is fixed, the package is not
    rc, out, _ = deps(capsys, root)
    assert rc == 4
    first = out.splitlines()[0]
    names = first.partition("task: ")[2].partition("; tests:")[0]
    assert names == "package testcontainers_1334"                                 # once, and not the stale fixture from the title
    assert out.splitlines()[1] == "CAUSE: environment"


def test_the_task_title_names_each_missing_name_once(tmp_path, capsys):
    root = repo_with_deps_files(tmp_path)
    write_record(root, DB_URL + PG)
    rc, out, _ = deps(capsys, root)
    assert rc == 3
    assert out.splitlines()[0] == "DEPENDENCY TASK deps: fixture database_url, fixture postgres"
    [task] = added_tasks(root)
    assert task["title"].count("database_url") == 1 and task["title"].count("postgres") == 1
    assert spec.check(spec.read(root / "docs" / "specs" / SPEC_ID)) == []
