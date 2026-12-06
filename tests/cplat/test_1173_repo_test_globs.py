"""#1173: a repo names where its tests live with `test_globs` in `.platform-settings.yml`.

Seams: small git repos under tmp_path with a service-python `.copier-answers.yml` (shape globs `tests/**/*.py`) and tests in
`app/tests/`, as in a uv workspace; `spec.main`, `cplat.main` and `mutation.mutate` run on them. Without the setting every
command behaves as before."""
import json
import subprocess
from pathlib import Path

import pytest

import cplat
import mutation
import settings
import spec
from core import PlatformError
from test_spec import PY_BEFORE, make

GLOBS = ["app/tests/**/*.py"]


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def repo(root: Path, *, override: object = None, status: str = "building", tests: dict | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/service-python\nproject_name: app\n")
    if override is not None:
        (root / ".platform-settings.yml").write_text(f"test_globs: {json.dumps(override)}\n")
    make(root, status=status)
    for rel, text in (tests if tests is not None else {
            "app/tests/test_alerts.py": "def test_mail():  # AC-007.1\n    ...\n\n\ndef test_hook():  # AC-007.2\n    ...\n"}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    return root


def call(capsys, fn, argv):
    capsys.readouterr()
    rc = fn(argv)
    out = capsys.readouterr()
    return rc, out.out, out.err


# ---------------- trace ----------------

def test_trace_finds_the_criteria_under_app_tests_with_the_setting(tmp_path, capsys):
    r = repo(tmp_path / "r", override=GLOBS)
    rc, out, err = call(capsys, spec.main, ["--repo", str(r), "trace", "007", "--json"])
    assert rc == 0, out + err
    doc = json.loads(out)
    assert doc["missing"] == []
    assert doc["criteria"] == {"AC-007.1": ["app/tests/test_alerts.py"], "AC-007.2": ["app/tests/test_alerts.py"]}


def test_without_the_setting_trace_searches_the_shape_globs_as_before(tmp_path, capsys):
    r = repo(tmp_path / "r")
    rc, out, _ = call(capsys, spec.main, ["--repo", str(r), "trace", "007", "--json"])
    assert rc == 1 and json.loads(out)["missing"] == ["AC-007.1", "AC-007.2"]
    moved = repo(tmp_path / "m", tests={"tests/test_alerts.py": "def test_a():  # AC-007.1 AC-007.2\n    ...\n"})
    rc, out, _ = call(capsys, spec.main, ["--repo", str(moved), "trace", "007", "--json"])
    assert rc == 0 and json.loads(out)["criteria"]["AC-007.1"] == ["tests/test_alerts.py"]


# ---------------- test-diff ----------------

def test_test_diff_sees_a_changed_acceptance_test_under_app_tests(tmp_path, capsys):
    r = repo(tmp_path / "r", override=GLOBS, tests={"app/tests/test_x.py": PY_BEFORE})
    (r / "app/tests/test_x.py").write_text(PY_BEFORE.replace("200.01", "1"))
    rc, out, _ = call(capsys, spec.main, ["--repo", str(r), "test-diff", "HEAD"])
    assert rc == 1
    assert "app/tests/test_x.py: changed" in out


def test_without_the_setting_test_diff_leaves_app_tests_alone_as_before(tmp_path, capsys):
    r = repo(tmp_path / "r", tests={"app/tests/test_x.py": PY_BEFORE})
    (r / "app/tests/test_x.py").write_text(PY_BEFORE.replace("200.01", "1"))
    rc, out, _ = call(capsys, spec.main, ["--repo", str(r), "test-diff", "HEAD"])
    assert rc == 0 and "app/tests/test_x.py" not in out


# ---------------- build tests and mutation ----------------

def test_build_tests_names_the_acceptance_files_under_app_tests(tmp_path, capsys):
    r = repo(tmp_path / "r", override=GLOBS)
    rc, out, err = call(capsys, cplat.main, ["component", "build", "tests", "007", "--load", "--base", "HEAD", "--json",
                                             "--repo", str(r)])
    assert rc == 0, out + err
    assert json.loads(out)["files"] == ["app/tests/test_alerts.py"]


def test_mutation_runs_the_tests_under_app_tests(tmp_path, monkeypatch):
    r = repo(tmp_path / "r", override=GLOBS, status="approved", tests={
        "src/app/rules.py": "def is_adult(age):\n    return False\n",
        "app/tests/test_rules.py": "def test_ac_007_1(): ...  # AC-007.1\n"})
    git(r, "checkout", "-qb", "feature/007")
    (r / "src/app/rules.py").write_text("def is_adult(age):\n    return age >= 18\n")
    git(r, "commit", "-qam", "feature")
    ran: list = []
    monkeypatch.setattr(mutation, "run_tests", lambda root, files, timeout=None: ran.append(list(files)) or len(ran) == 1)  # baseline green
    result = mutation.mutate(r, "007", base="main")
    assert result["status"] == "done", result
    assert ran and all(files == ["app/tests/test_rules.py"] for files in ran)


# ---------------- cplat shape ----------------

def test_shape_prints_the_effective_globs_and_their_source(tmp_path, capsys):
    with_setting = repo(tmp_path / "a", override=GLOBS)
    rc, out, err = call(capsys, cplat.main, ["shape", "--repo", str(with_setting)])
    assert rc == 0, err
    doc = json.loads(out)
    assert (doc["test_globs"], doc["test_globs_source"]) == (GLOBS, ".platform-settings.yml test_globs")
    without = repo(tmp_path / "b")
    rc, out, err = call(capsys, cplat.main, ["shape", "--repo", str(without)])
    doc = json.loads(out)
    assert (doc["test_globs"], doc["test_globs_source"]) == (["tests/**/*.py"], "shapes.yml (service-python)")


# ---------------- validation ----------------

@pytest.mark.parametrize("value", [[], "app/tests/**/*.py", [1], [""], {"a": "b"}, None])
def test_a_value_that_is_not_a_non_empty_list_of_strings_is_refused(tmp_path, value):
    (tmp_path / ".platform-settings.yml").write_text(f"test_globs: {json.dumps(value)}\n")
    with pytest.raises(PlatformError, match="test_globs must be a non-empty list"):
        settings.test_globs(tmp_path)
    with pytest.raises(PlatformError, match="test_globs must be a non-empty list"):
        spec.repo_test_globs(tmp_path, "service-python")


def test_shape_refuses_an_invalid_setting_with_one_line(tmp_path, capsys):
    r = repo(tmp_path / "r", override="app/tests")
    rc, out, err = call(capsys, cplat.main, ["shape", "--repo", str(r)])
    assert rc != 0 and "test_globs must be a non-empty list" in out + err


def test_unset_or_absent_settings_fall_back_to_the_shape(tmp_path):
    assert settings.test_globs(tmp_path) is None
    (tmp_path / ".platform-settings.yml").write_text("failure_summary: off\n")
    assert settings.test_globs(tmp_path) is None
    assert spec.test_globs_source(tmp_path, "service-python") == (["tests/**/*.py"], "shapes.yml (service-python)")
    assert spec.test_globs_source(tmp_path, None) == (spec.DEFAULT_TEST_GLOBS, "default")
