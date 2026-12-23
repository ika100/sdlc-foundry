"""Unit tests for the mutation check's source roots, test-file filter, bytecode guard and setup-error render (spec 267)."""
import subprocess

import mutation


def _repo(tmp_path):
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "scripts/cplat").mkdir(parents=True)
    (tmp_path / "scripts/cplat/a.py").write_text("x = 1\n")
    git("init", "-q", "-b", "main")
    git("config", "user.name", "t")
    git("config", "user.email", "t@t")
    git("add", "-A")
    git("commit", "-qm", "base")
    git("checkout", "-qb", "f")
    for name in ("a.py", "test_a.py", "a_test.py", "conftest.py"):
        (tmp_path / "scripts/cplat" / name).write_text("y = 2\n")
    git("add", "-A")
    git("commit", "-qm", "change")


def test_test_files_under_a_source_root_are_not_mutated(tmp_path):
    _repo(tmp_path)
    assert list(mutation.changed_lines(tmp_path, "main", source="scripts/cplat")) == ["scripts/cplat/a.py"]


def test_is_test_file_by_basename():
    assert mutation._is_test_file("tests/test_x.py") and mutation._is_test_file("a/x_test.py")
    assert not mutation._is_test_file("tests/fixtures/data.json") and not mutation._is_test_file("a/helper.py")


def test_drop_pyc_removes_only_the_modules_bytecode(tmp_path):
    cache = tmp_path / "__pycache__"
    cache.mkdir()
    (cache / "a.cpython-312.pyc").write_bytes(b"x")
    (cache / "b.cpython-312.pyc").write_bytes(b"x")
    mutation._drop_pyc(tmp_path / "a.py")
    assert [p.name for p in cache.iterdir()] == ["b.cpython-312.pyc"]


def test_render_of_an_error_result():
    assert mutation.render({"spec": "s", "status": "error", "reason": "boom"}) == f"{mutation.HEADING}\n\nSetup error: boom.\n"
