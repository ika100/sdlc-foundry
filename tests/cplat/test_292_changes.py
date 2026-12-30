"""Spec 292 acceptance tests: the list of changed tests and loosened checks (AC-292.7, the list from the diff).

A real git repo under tmp_path; `onesession_changes.collect(repo, base, rev)` reads `git diff base..rev` and lists every test
of `main` that is changed, removed or skipped and every loosened check; tests that are only added are never listed.
"""
import pytest

from support_292 import commit, git, make_repo

BASE_TESTS = """import pytest

from app import is_adult


def test_one():
    assert is_adult(20) is True


def test_two():
    assert is_adult(10) is False


def test_three():
    assert is_adult(30) is True


def test_four():
    assert is_adult(18) is True
"""

BASE_CONFIG = """[tool.coverage.report]
fail_under = 80

[tool.ruff.lint]
ignore = []
"""


def collect(repo, base):
    import onesession_changes
    return onesession_changes.collect(repo, base, "HEAD")


@pytest.fixture()
def base(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    sha = commit(repo, "test: more tests", {"tests/test_a.py": BASE_TESTS, "pyproject.toml": BASE_CONFIG})
    return repo, sha


def kinds(items):
    return {(i["kind"], i["detail"]) for i in items}


def test_a_changed_test_is_listed_ac_292_7(base):  # AC-292.7
    repo, sha = base
    commit(repo, "feat: loosen one assert", {"tests/test_a.py": BASE_TESTS.replace("is_adult(20) is True", "is_adult(20) is not None")})
    items = collect(repo, sha)
    assert len(items) == 1
    (item,) = items
    assert item["kind"] == "test changed" and item["file"] == "tests/test_a.py" and "test_one" in item["detail"]
    assert item["id"] == "C1" and isinstance(item["line"], int)


def test_a_removed_and_a_skipped_test_are_listed_ac_292_7(base):  # AC-292.7
    repo, sha = base
    text = BASE_TESTS.replace("def test_two():\n    assert is_adult(10) is False\n\n\n", "")
    text = text.replace("def test_three():", "@pytest.mark.skip(reason='later')\ndef test_three():")
    commit(repo, "feat: drop and skip", {"tests/test_a.py": text})
    got = {(i["kind"], next(n for n in ("test_two", "test_three") if n in i["detail"])) for i in collect(repo, sha)}
    assert got == {("test removed", "test_two"), ("test skipped", "test_three")}


def test_a_deleted_test_file_lists_each_of_its_tests_ac_292_7(base):  # AC-292.7
    repo, sha = base
    git(repo, "rm", "-q", "tests/test_a.py")
    git(repo, "commit", "-qm", "feat: delete the file")
    items = collect(repo, sha)
    assert [i["kind"] for i in items] == ["test removed"] * 4


def test_added_tests_and_formatting_are_never_listed_ac_292_7(base):  # AC-292.7
    repo, sha = base
    text = BASE_TESTS.replace("assert is_adult(18) is True", "assert (\n        is_adult(18) is True  # same check\n    )")
    commit(repo, "feat: new tests", {"tests/test_a.py": text + "\n\ndef test_five():\n    assert is_adult(50)\n",
                                     "tests/test_new.py": "def test_new():\n    assert True\n"})
    assert collect(repo, sha) == []


def test_loosened_checks_are_listed_ac_292_7(base):  # AC-292.7
    repo, sha = base
    commit(repo, "feat: loosen the checks", {
        "pyproject.toml": BASE_CONFIG.replace("fail_under = 80", "fail_under = 60").replace("ignore = []", 'ignore = ["E501"]'),
        "src/app.py": "def is_adult(age):  # noqa: E501\n    return age >= 18\n"})
    got = kinds(collect(repo, sha))
    assert {k for k, _ in got} == {"coverage lowered", "rule disabled", "rule suppressed"}
    assert any(k == "rule suppressed" and "noqa" in d for k, d in got)


PYTEST_BASE = '[tool.pytest.ini_options]\naddopts = "-q"\ntestpaths = ["tests", "more"]\n'


def loosened(base, files_before, files_after):
    """Commit `files_before` as the base state, then `files_after` as the change; the items found."""
    repo, _ = base
    for name, text in files_before.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", "chore: settings")
    sha = git(repo, "rev-parse", "HEAD")
    commit(repo, "feat: change the settings", files_after)
    return collect(repo, sha)


@pytest.mark.parametrize("after", [
    '[tool.pytest.ini_options]\naddopts = "-q --ignore=tests/slow"\ntestpaths = ["tests", "more"]\n',
    '[tool.pytest.ini_options]\naddopts = "-q --deselect tests/test_a.py::test_one"\ntestpaths = ["tests", "more"]\n',
    '[tool.pytest.ini_options]\naddopts = "-q -k \\"not slow\\""\ntestpaths = ["tests", "more"]\n',
    '[tool.pytest.ini_options]\naddopts = "-q"\nnorecursedirs = ["slow"]\ntestpaths = ["tests", "more"]\n',
    '[tool.pytest.ini_options]\naddopts = "-q"\ntestpaths = ["tests"]\n',
], ids=["ignore", "deselect", "k-not", "norecursedirs", "testpaths-narrowed"])
def test_an_excluded_test_is_listed_ac_292_7(base, after):  # AC-292.7
    items = loosened(base, {"pyproject.toml": BASE_CONFIG + PYTEST_BASE}, {"pyproject.toml": BASE_CONFIG + after})
    assert [i["kind"] for i in items] == ["test excluded"] and items[0]["file"] == "pyproject.toml"


@pytest.mark.parametrize("section,entry", [
    ("[tool.coverage.run]", 'omit = ["src/app.py"]'),
    ("[tool.ruff]", 'exclude = ["gen"]'),
    ("[tool.mypy]", 'exclude = ["gen"]'),
], ids=["coverage-omit", "ruff-exclude", "mypy-exclude"])
def test_an_excluded_path_is_listed_ac_292_7(base, section, entry):  # AC-292.7
    items = loosened(base, {"pyproject.toml": BASE_CONFIG}, {"pyproject.toml": BASE_CONFIG + f"\n{section}\n{entry}\n"})
    assert [i["kind"] for i in items] == ["path excluded"]


def test_a_removed_check_step_is_a_disabled_rule_ac_292_7(base):  # AC-292.7
    before = '{"shell": {"scripts": {"ci": ["ruff check .", "mypy src", "pytest"]}}}\n'
    after = '{"shell": {"scripts": {"ci": ["ruff check .", "pytest"]}}}\n'
    items = loosened(base, {"devbox.json": before}, {"devbox.json": after})
    assert [(i["kind"], i["file"]) for i in items] == [("rule disabled", "devbox.json")]


def test_a_removed_step_of_the_ci_script_is_a_disabled_rule_ac_292_7(base):  # AC-292.7
    before = "#!/bin/sh\nruff check .\nmypy src\npytest\n"
    after = "#!/bin/sh\nruff check .\npytest\n"
    items = loosened(base, {"scripts/ci-local.sh": before}, {"scripts/ci-local.sh": after})
    assert [(i["kind"], i["file"]) for i in items] == [("rule disabled", "scripts/ci-local.sh")]


MYPY = "\n[tool.mypy]\nstrict = true\nwarn_unreachable = true\n"
RUFF = '\n[tool.ruff.lint]\nselect = ["E", "F", "B"]\n'
COVER = "[tool.coverage.report]\nfail_under = 80\n"


@pytest.mark.parametrize("before,after", [
    (MYPY, MYPY.replace("strict = true", "strict = false")),
    (MYPY, MYPY.replace("strict = true\n", "")),
    (MYPY, MYPY.replace("warn_unreachable = true", "warn_unreachable = false")),
    (MYPY, MYPY + '\n[[tool.mypy.overrides]]\nmodule = "app"\ndisallow_untyped_defs = false\n'),
    (MYPY, MYPY + "ignore_missing_imports = true\n"),
    (RUFF, RUFF.replace(', "B"', "")),
    (RUFF, RUFF.replace('"E"', '"E4"')),
    (RUFF.replace('["E", "F", "B"]', '[\n    "E",\n    "B",\n]'), RUFF.replace('["E", "F", "B"]', '[\n    "E",\n]')),
], ids=["strict-off", "strict-removed", "warning-off", "override-off", "missing-imports", "select-shorter", "select-narrower",
        "select-lines"])
def test_a_loosened_type_check_or_rule_selection_is_a_disabled_rule_ac_292_7(base, before, after):  # AC-292.7
    items = loosened(base, {"pyproject.toml": COVER + before}, {"pyproject.toml": COVER + after})
    assert [(i["kind"], i["file"]) for i in items] == [("rule disabled", "pyproject.toml")], items


@pytest.mark.parametrize("before,after", [
    (MYPY.replace("strict = true", "strict = false"), MYPY),
    (MYPY, MYPY.replace("strict = true\nwarn_unreachable = true", "warn_unreachable = true\nstrict = true")),
    (RUFF, RUFF.replace('"E", "F", "B"', '"B", "E", "F", "UP"')),
    (RUFF.replace('"E"', '"E4"'), RUFF),
    (RUFF, RUFF.replace('["E", "F", "B"]', '["E", "F"]\nextend-select = ["B"]')),
], ids=["strict-on", "moved", "select-longer", "select-wider", "select-moved"])
def test_a_stricter_or_moved_setting_is_not_a_loosening_ac_292_7(base, before, after):  # AC-292.7
    assert loosened(base, {"pyproject.toml": COVER + before}, {"pyproject.toml": COVER + after}) == []


def test_a_higher_coverage_limit_is_not_a_loosening_ac_292_7(base):  # AC-292.7
    repo, sha = base
    commit(repo, "feat: stricter", {"pyproject.toml": BASE_CONFIG.replace("fail_under = 80", "fail_under = 90")})
    assert collect(repo, sha) == []


def test_the_items_are_ordered_by_file_and_line_with_ids_c1_up_ac_292_7(base):  # AC-292.7
    repo, sha = base
    text = BASE_TESTS.replace("is_adult(20) is True", "is_adult(20) is not None").replace("is_adult(30) is True", "is_adult(30) is not None")
    commit(repo, "feat: two changes", {"tests/test_a.py": text, "pyproject.toml": BASE_CONFIG.replace("80", "50")})
    items = collect(repo, sha)
    assert [i["id"] for i in items] == [f"C{n}" for n in range(1, len(items) + 1)] and len(items) == 3
    assert [(i["file"], i["line"]) for i in items] == sorted((i["file"], i["line"]) for i in items)
