"""Spec 267 acceptance tests: `cplat spec mutate` for shape platform (scripts/cplat), skipped and setup-error reports.

Seams as in spec 152: a real git repo under tmp_path with `scripts/cplat/` on main and a feature branch; `spec.repo_shape`
set to platform; `mutation.run_tests` replaced by a check that loads the mutated module and runs the given assertions."""
import os
import re
import subprocess

import pytest

import mutation
import spec
from test_spec import make

BASE = "def is_adult(age):\n    return False\n"
CHANGED = "def is_adult(age):\n    return age >= 18\n"
UNITS = "scripts/cplat/units.py"
SID = "007-price-alerts"


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(spec, "repo_shape", lambda root: "platform")
    (tmp_path / "scripts/cplat").mkdir(parents=True)
    (tmp_path / UNITS).write_text(BASE)
    (tmp_path / "tests/cplat").mkdir(parents=True)
    (tmp_path / "tests/cplat/test_units.py").write_text("def test_ac_007_1(): ...  # AC-007.1\n")
    (tmp_path / "plugins/component").mkdir(parents=True)
    (tmp_path / "plugins/component/prompt.md").write_text("one\n")
    make(tmp_path, plan=False)
    md = spec.find(tmp_path, "007").dir / "spec.md"
    md.write_text(md.read_text().replace("shape: service-python", "shape: platform"))
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "user.email", "t@t")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "feature/007")
    (tmp_path / UNITS).write_text(CHANGED)
    git(tmp_path, "commit", "-qam", "feature")
    return tmp_path


def passing_when(*cases):
    def run(root, files, timeout=None):
        ns: dict = {}
        exec((root / UNITS).read_text(), ns)
        return all(ns["is_adult"](age) == want for age, want in cases)
    return run


# ---------------- AC-267.1 ----------------

def test_strong_tests_kill_every_platform_mutant_ac_267_1(repo, monkeypatch):  # AC-267.1
    monkeypatch.setattr(mutation, "run_tests", passing_when((18, True), (17, False)))
    r = mutation.mutate(repo, "007", base="main")
    assert r["status"] == "done" and r["mutants"] == 3 and r["killed"] == 3 and r["survivors"] == []
    assert (repo / UNITS).read_text() == CHANGED


def test_a_weak_test_leaves_the_boundary_survivor_ac_267_1(repo, monkeypatch):  # AC-267.1
    monkeypatch.setattr(mutation, "run_tests", passing_when((30, True)))
    r = mutation.mutate(repo, "007", base="main")
    assert r["status"] == "done" and r["killed"] < r["mutants"]
    assert f"{UNITS}:2 18 → 19" in r["survivors"]
    assert (repo / UNITS).read_text() == CHANGED


def test_the_default_limits_are_20_mutants_and_90_seconds_ac_267_1():  # AC-267.1
    assert mutation.MAX_MUTANTS == 20 and mutation.BUDGET == 90
    assert mutation.SOURCES["platform"] == "scripts/cplat"


def test_test_files_non_python_and_other_dirs_are_never_mutated_ac_267_1(repo, monkeypatch):  # AC-267.1
    body = "def f(x):\n    return x == 1\n"
    for rel in ("scripts/cplat/test_extra.py", "scripts/cplat/conftest.py", "scripts/cplat/notes.txt",
                "scripts/other/tool.py", "src/app/thing.py", "plugins/component/hook.py"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(body)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "more files")
    assert list(mutation.changed_lines(repo, "main", source="scripts/cplat")) == [UNITS]
    monkeypatch.setattr(mutation, "run_tests", passing_when((30, True)))
    r = mutation.mutate(repo, "007", base="main")
    assert r["mutants"] == 3 and all(s.startswith(f"{UNITS}:") for s in r["survivors"])


def test_only_pytest_collectable_files_are_run_even_when_fixtures_name_the_criterion_ac_267_1(repo, monkeypatch):  # AC-267.1
    (repo / "tests/fixtures").mkdir()
    (repo / "tests/fixtures/notes.md").write_text("see AC-007.1\n")
    (repo / "tests/fixtures/data.json").write_text('{"ac": "AC-007.1"}\n')
    (repo / "tests/cplat/helper_ac.py").write_text("# AC-007.1\n")
    (repo / "tests/cplat/units_test.py").write_text("def test_x(): ...  # AC-007.1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fixtures")
    seen = []
    real = passing_when((18, True), (17, False))

    def run(root, files, timeout=None):
        seen.append(list(files))
        return real(root, files, timeout)
    monkeypatch.setattr(mutation, "run_tests", run)
    mutation.mutate(repo, "007", base="main")
    assert seen
    for files in seen:
        assert files and all(re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", f) for f in files), files
        assert "tests/cplat/test_units.py" in files and "tests/cplat/units_test.py" in files


def test_each_mutant_runs_without_bytecode_and_leaves_no_stale_pyc_ac_267_1(repo, monkeypatch):  # AC-267.1
    cache = repo / "scripts/cplat/__pycache__"
    cache.mkdir()
    (cache / "units.cpython-312.pyc").write_bytes(b"stale")
    calls = []
    real = passing_when((18, True), (17, False))

    class Shim:                       # the real run_tests runs; only its `devbox run test-fast` subprocess is replaced
        def __getattr__(self, name):
            return getattr(subprocess, name)

        def run(self, cmd, **kw):
            if cmd[0] != "devbox":
                return subprocess.run(cmd, **kw)
            root = kw["cwd"]
            env = kw.get("env") or {}
            no_bytecode = env.get("PYTHONDONTWRITEBYTECODE") == "1" or os.environ.get("PYTHONDONTWRITEBYTECODE") == "1"
            calls.append(((root / UNITS).read_text() != CHANGED, no_bytecode, list(cache.glob("units.*.pyc"))))
            (cache / "units.cpython-312.pyc").write_bytes(b"written by this run")   # what an import would leave behind
            return subprocess.CompletedProcess(cmd, 0 if real(root, []) else 1, "", "")
    monkeypatch.setattr(mutation, "subprocess", Shim())
    mutation.mutate(repo, "007", base="main")
    mutant_runs = [c for c in calls if c[0]]
    assert len(mutant_runs) == 3
    assert all(no_bytecode and pycs == [] for _, no_bytecode, pycs in mutant_runs), mutant_runs
    assert not list(cache.glob("units.*.pyc"))                    # removed again after the last restore


# ---------------- AC-267.2 ----------------

def test_a_branch_without_changed_platform_source_is_skipped_and_the_build_goes_on_ac_267_2(repo, monkeypatch):  # AC-267.2
    git(repo, "checkout", "-q", "main")
    git(repo, "checkout", "-qb", "feature/docs")
    (repo / "plugins/component/prompt.md").write_text("two\n")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs/guide.md").write_text("guide\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "prompt only")

    def no_run(root, files, timeout=None):
        raise AssertionError("nothing to mutate, no test run")
    monkeypatch.setattr(mutation, "run_tests", no_run)
    assert mutation.mutate(repo, "007", base="main") == {
        "spec": SID, "status": "skipped", "reason": "no changed source line to mutate"}
    vdir = spec.find(repo, "007").dir
    (vdir / "verification.md").write_text("# Verification\n\n**Result:** pass\n")
    assert spec.main(["--repo", str(repo), "mutate", "007", "--base", "main", "--write"]) == 0
    assert "Skipped: no changed source line to mutate." in (vdir / "verification.md").read_text()


# ---------------- AC-267.3 ----------------

def test_write_puts_the_platform_report_into_verification_md_once_exit_0_ac_267_3(repo, monkeypatch):  # AC-267.3
    monkeypatch.setattr(mutation, "run_tests", passing_when((30, True)))
    vdir = spec.find(repo, "007").dir
    (vdir / "verification.md").write_text("# Verification\n\n**Result:** pass\n")
    for _ in range(2):
        assert spec.main(["--repo", str(repo), "mutate", "007", "--base", "main", "--write"]) == 0
    text = (vdir / "verification.md").read_text()
    assert text.startswith("# Verification") and text.count(mutation.HEADING) == 1
    assert "mutants of the changed code were caught" in text and f"{UNITS}:2 18 → 19" in text


def test_shapes_are_the_sources_and_other_shapes_or_missing_tests_are_skipped_ac_267_3(repo):  # AC-267.3
    assert mutation.SHAPES == tuple(mutation.SOURCES) and "platform" in mutation.SHAPES
    md = spec.find(repo, "007").dir / "spec.md"
    md.write_text(md.read_text().replace("shape: platform", "shape: web-nextjs"))
    assert mutation.mutate(repo, "007", base="main")["reason"] == "no mutation check for shape web-nextjs yet"
    md.write_text(md.read_text().replace("shape: web-nextjs", "shape: platform"))
    (repo / "tests/cplat/test_units.py").write_text("def test_x(): ...\n")
    assert mutation.mutate(repo, "007", base="main") == {
        "spec": SID, "status": "skipped", "reason": "no test names a criterion of the spec"}


def test_red_baseline_is_a_setup_error_that_does_not_stop_the_build_under_write_ac_267_3(repo, monkeypatch):  # AC-267.3
    monkeypatch.setattr(mutation, "run_tests", lambda root, files, timeout=None: False)
    assert issubclass(mutation.SetupError, mutation.PlatformError)
    with pytest.raises(mutation.SetupError):
        mutation.mutate(repo, "007", base="main")
    assert (repo / UNITS).read_text() == CHANGED
    vdir = spec.find(repo, "007").dir
    assert spec.main(["--repo", str(repo), "mutate", "007", "--base", "main", "--write"]) == 0
    text = (vdir / "verification.md").read_text()
    assert text.count(mutation.HEADING) == 1
    assert f"Setup error: the acceptance tests of {SID} fail before any mutation." in text
    assert (repo / UNITS).read_text() == CHANGED


def test_render_shows_a_setup_error_result_ac_267_3():  # AC-267.3
    text = mutation.render({"spec": SID, "status": "error", "reason": f"the acceptance tests of {SID} fail before any mutation"})
    assert text.startswith(mutation.HEADING + "\n")
    assert f"Setup error: the acceptance tests of {SID} fail before any mutation." in text


def test_red_baseline_without_write_still_exits_1_ac_267_3(repo, monkeypatch):  # AC-267.3
    monkeypatch.setattr(mutation, "run_tests", lambda root, files, timeout=None: False)
    setup_error = mutation.SetupError
    try:
        rc = spec.main(["--repo", str(repo), "mutate", "007", "--base", "main"])
    except setup_error:
        rc = 1
    assert rc == 1
    assert not (spec.find(repo, "007").dir / "verification.md").exists()
