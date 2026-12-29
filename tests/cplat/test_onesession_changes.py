"""Unit tests of onesession_changes: each kind of item, and what is never listed."""
import onesession_changes as oc
from support_292 import commit, make_repo

TESTS = '''class TestA:
    """Doc."""

    def test_m(self):
        """Doc."""
        assert 1 == 1


def test_f():
    assert 2 == 2
'''


def start(tmp_path, monkeypatch, files):
    repo = make_repo(tmp_path, monkeypatch)
    return repo, commit(repo, "test: base", files)


def kinds(repo, base):
    return [(i["kind"], i["file"]) for i in oc.collect(repo, base, "HEAD")]


def test_a_changed_method_is_listed(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"tests/test_a.py": TESTS})
    commit(repo, "feat: x", {"tests/test_a.py": TESTS.replace("1 == 1", "1 >= 1")})
    items = oc.collect(repo, base, "HEAD")
    assert [(i["kind"], "TestA.test_m" in i["detail"]) for i in items] == [("test changed", True)]


def test_docstring_and_comment_edits_list_nothing(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"tests/test_a.py": TESTS})
    text = TESTS.replace('"""Doc."""', '"""Other."""').replace("assert 2 == 2", "assert 2 == 2  # note")
    commit(repo, "feat: x", {"tests/test_a.py": text})
    assert kinds(repo, base) == []


def test_a_method_that_gains_xfail_is_skipped(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"tests/test_a.py": "import pytest\n\n\ndef test_f():\n    assert 2 == 2\n"})
    commit(repo, "feat: x", {"tests/test_a.py": "import pytest\n\n\n@pytest.mark.xfail\ndef test_f():\n    assert 2 == 2\n"})
    assert kinds(repo, base) == [("test skipped", "tests/test_a.py")]


def test_a_skip_call_in_the_body_is_skipped(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"tests/test_a.py": "import pytest\n\n\ndef test_f():\n    assert 2 == 2\n"})
    commit(repo, "feat: x", {"tests/test_a.py": "import pytest\n\n\ndef test_f():\n    pytest.skip('no')\n    assert 2 == 2\n"})
    assert kinds(repo, base) == [("test skipped", "tests/test_a.py")]


def test_a_removed_method_is_listed(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"tests/test_a.py": TESTS})
    commit(repo, "feat: x", {"tests/test_a.py": TESTS.split("\n\n\ndef test_f")[0] + "\n"})
    items = oc.collect(repo, base, "HEAD")
    assert [(i["kind"], "test_f" in i["detail"]) for i in items] == [("test removed", True)]


def test_a_new_test_is_not_listed(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"tests/test_a.py": TESTS})
    commit(repo, "feat: x", {"tests/test_a.py": TESTS + "\n\ndef test_new():\n    assert True\n"})
    assert oc.collect(repo, base, "HEAD") == []


def test_a_lower_coverage_limit_in_ci_script_is_listed(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"scripts/ci-local.sh": "pytest --cov-fail-under=80\n"})
    commit(repo, "feat: x", {"scripts/ci-local.sh": "pytest --cov-fail-under=70\n"})
    assert kinds(repo, base) == [("coverage lowered", "scripts/ci-local.sh")]


def test_a_removed_coverage_limit_is_listed(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"pyproject.toml": "[tool.coverage.report]\nfail_under = 85\n"})
    commit(repo, "feat: x", {"pyproject.toml": "[tool.coverage.report]\n"})
    assert kinds(repo, base) == [("coverage lowered", "pyproject.toml")]


def test_entries_of_a_multi_line_list_are_found(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"pyproject.toml": "[tool.ruff.lint]\nignore = [\n    \"E1\",\n]\n"})
    commit(repo, "feat: x", {"pyproject.toml": "[tool.ruff.lint]\nignore = [\n    \"E1\",\n    \"E501\",\n]\n"})
    assert kinds(repo, base) == [("rule disabled", "pyproject.toml")]


def test_a_moved_line_is_not_a_change(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"pyproject.toml": "[a]\nomit = [\"x\"]\n[b]\ny = 1\n"})
    commit(repo, "feat: x", {"pyproject.toml": "[b]\ny = 1\n[a]\nomit = [\"x\"]\n"})
    assert kinds(repo, base) == []


def test_a_suppression_that_was_there_is_not_listed(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"src/m.py": "x = 1  # noqa: E501\n"})
    commit(repo, "feat: x", {"src/m.py": "y = 0\nx = 1  # noqa: E501\n"})
    assert oc.collect(repo, base, "HEAD") == []


def test_a_new_suppression_is_listed_with_its_line(tmp_path, monkeypatch):
    repo, base = start(tmp_path, monkeypatch, {"src/m.py": "x = 1\n"})
    commit(repo, "feat: x", {"src/m.py": "x = 1\ny = f(  # type: ignore\n)\n"})
    (item,) = oc.collect(repo, base, "HEAD")
    assert (item["kind"], item["line"], item["id"]) == ("rule suppressed", 2, "C1")
