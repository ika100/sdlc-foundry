"""Spec 230 acceptance tests: `cplat spec test-diff` accepts tests added to a frozen Python file (AC-230.4 to AC-230.6).

Seams: `testdiff_added.judge(old, new, name, active)` / `judge_new(new, name, active)` on file contents; `spec.test_diff` and
`spec.main` on spec 160's `built` repo (explicit file) and spec 172's `world` repo (fallback selection). Contract: design.md
section 3. The module does not exist yet, so it is imported inside the tests. Active criteria of spec 007: AC-007.1, AC-007.2.
"""
import importlib

import pytest

import spec
from test_160_lint_suppressions import built, g  # noqa: F401  (fixture, helper)
from test_172_test_diff import commit, run_main, world  # noqa: F401  (fixture, helpers)

FILE = "tests/test_alerts.py"
ACTIVE = {"AC-007.1", "AC-007.2"}


def judge(old, new, name="test_alerts.py", active=ACTIVE):
    return importlib.import_module("testdiff_added").judge(old, new, name, active)


def judge_new(new, name="test_new.py", active=ACTIVE):
    return importlib.import_module("testdiff_added").judge_new(new, name, active)


OLD = "# AC-007.1\ndef test_alert():\n    password = 'x'\n    assert send(password)\n"
ADD = "\n\n# AC-007.2\ndef test_second():\n    assert send('y')\n"

CLS = '''# AC-007.1


class TestAlerts:
    """Alerts."""

    def test_alert(self):
        assert send("x")
'''


# ---------------- AC-230.4: accepted ----------------

@pytest.mark.parametrize("new,names", [
    (OLD + ADD, "test_second"),
    (OLD + ADD + "\n\n# AC-007.1\nasync def test_third():\n    assert 1\n", "test_second, test_third"),
    (OLD + "\n\ndef test_inline():\n    \"\"\"AC-007.2\"\"\"\n    assert 1\n", "test_inline"),
    (OLD + "\n\n@pytest.mark.slow\n# AC-007.2\ndef test_marked():\n    assert 1\n", "test_marked"),
    (OLD + ADD + "\n\ndef helper_new():\n    return 1\n", "test_second"),
    (OLD + "\n\nclass Helper:\n    pass\n" + ADD, "test_second"),
    (OLD + "\n\n@pytest.fixture\ndef fresh():\n    return 1\n" + ADD, "test_second"),
    (OLD + "\n\n@pytest.fixture(autouse=False)\ndef fresh():\n    return 1\n" + ADD, "test_second"),
    (OLD + "\n\nclass TestNew:\n    \"\"\"AC-007.2\"\"\"\n\n    def test_x(self):\n        assert 1\n", "TestNew::test_x"),
    (OLD + "\n\n# AC-007.1\nclass TestNew:\n    def test_x(self):\n        assert 1\n\n    def test_y(self):\n        assert 2\n",
     "TestNew::test_x, TestNew::test_y"),
])
def test_added_functions_and_helpers_pass_ac_230_4(new, names):  # AC-230.4
    assert judge(OLD, new) == f"added tests only: {names}"


def test_a_method_added_to_an_existing_test_class_passes_ac_230_4():  # AC-230.4
    new = CLS + '\n    # AC-007.2\n    def test_more(self):\n        assert send("y")\n'
    assert judge(CLS, new) == "added tests only: TestAlerts::test_more"


def test_added_tests_with_ac_205_changes_name_both_ac_230_4():  # AC-230.4
    new = (OLD + ADD).replace("    password", "    # a user\n    password")
    assert judge(OLD, new) == "added tests only: test_second; no assertion changed: comments"


def test_the_test_names_are_in_source_order_ac_230_4():  # AC-230.4
    new = "# AC-007.2\ndef test_zeta():\n    assert 1\n\n\n" + OLD + "\n\n# AC-007.2\ndef test_alpha():\n    assert 1\n"
    assert judge(OLD, new) == "added tests only: test_zeta, test_alpha"


def test_the_check_prints_the_line_and_records_nothing_ac_230_4(built, capsys):  # AC-230.4
    root, t = built
    t.write_text(t.read_text() + ADD)
    assert spec.test_diff(root, "HEAD", [FILE])[FILE] == (True, "added tests only: test_second")
    capsys.readouterr()
    assert spec.main(["--repo", str(root), "test-diff", "HEAD", FILE]) == 0
    assert capsys.readouterr().out.splitlines() == [f"{FILE}: added tests only: test_second"]
    assert spec._approvals(root, "HEAD") == {}


def test_the_check_prints_the_combined_line_ac_230_4(built, capsys):  # AC-230.4
    root, t = built
    t.write_text((t.read_text() + ADD).replace("    password", "    # secret\n    password"))
    capsys.readouterr()
    assert spec.main(["--repo", str(root), "test-diff", "HEAD", FILE]) == 0
    assert capsys.readouterr().out.splitlines() == [f"{FILE}: added tests only: test_second; no assertion changed: comments"]


@pytest.mark.parametrize("flag", ["--tighten", "--approve"])
def test_nothing_is_recorded_with_tighten_or_approve_ac_230_4(built, capsys, flag):  # AC-230.4
    root, t = built
    t.write_text(t.read_text() + ADD)
    assert spec.main(["--repo", str(root), "test-diff", "HEAD", FILE, flag]) == 0
    assert spec._approvals(root, "HEAD") == {}


@pytest.mark.parametrize("name", ["page.test.ts", "report_test.go", "ReportTest.java", "notes.md"])
def test_other_languages_keep_the_refusal_ac_230_4(name):  # AC-230.4
    assert judge("// AC-007.1\ntest('a', () => {});\n", "// AC-007.1\ntest('a', () => {});\n// AC-007.2\ntest('b', () => {});\n", name) is None


def test_source_that_does_not_parse_is_refused_ac_230_4():  # AC-230.4
    assert judge(OLD, OLD + "\n\ndef test_x(:\n") is None


# ---------------- AC-230.5: refused ----------------

REFUSED = {
    "a name that exists as a test": OLD + "\n\n# AC-007.2\ndef test_alert():\n    assert 2\n",
    "a name the frozen version calls": OLD + "\n\ndef send(x):\n    return True\n" + ADD,
    "a name the frozen version reads": OLD + "\n\ndef password():\n    return 'x'\n" + ADD,
    "a name added twice": OLD + ADD + "\n\n# AC-007.1\ndef test_second():\n    assert 3\n",
    "a module-level marker": OLD + "\n\npytestmark = pytest.mark.slow\n" + ADD,
    "a module-level statement": OLD + "\n\nLIMIT = 3\n" + ADD,
    "an autouse fixture": OLD + "\n\n@pytest.fixture(autouse=True)\ndef env():\n    return 1\n" + ADD,
    "an autouse fixture with a call": OLD + "\n\n@pytest.fixture(scope='session', autouse=1)\ndef env():\n    return 1\n" + ADD,
    "a skip marker": OLD + "\n\n@pytest.mark.skip(reason='later')\n# AC-007.2\ndef test_skipped():\n    assert 1\n",
    "an xfail marker": OLD + "\n\n@pytest.mark.xfail\n# AC-007.2\ndef test_xf():\n    assert 1\n",
    "a skipif marker": OLD + "\n\n@pytest.mark.skipif(True, reason='x')\n# AC-007.2\ndef test_si():\n    assert 1\n",
    "a skip call": OLD + "\n\n# AC-007.2\ndef test_sk():\n    pytest.skip('no')\n",
    "an xfail call": OLD + "\n\n# AC-007.2\ndef test_xc():\n    pytest.xfail('no')\n",
    "a skip in a helper": OLD + ADD + "\n\ndef helper_new():\n    pytest.skip('no')\n",
    "a test without a criterion": OLD + "\n\ndef test_plain():\n    assert 1\n",
    "a test naming a withdrawn criterion": OLD + "\n\n# AC-007.3\ndef test_gone():\n    assert 1\n",
    "a test naming an unjudged criterion": OLD + "\n\n# AC-999.1\ndef test_other():\n    assert 1\n",
    "no test at all": OLD + "\n\n# AC-007.2\ndef helper_only():\n    return 1\n",
    "a changed assertion": (OLD + ADD).replace("assert send(password)", "assert not send(password)"),
    "a changed string": (OLD + ADD).replace("'x'", "'z'"),
    "a removed test": "# AC-007.1\ndef test_other_only():\n    assert 1\n" + ADD,
    "a removed statement": (OLD + ADD).replace("    password = 'x'\n", ""),
}


@pytest.mark.parametrize("why", list(REFUSED))
def test_a_change_that_is_more_than_added_tests_is_refused_ac_230_5(why):  # AC-230.5
    assert judge(OLD, REFUSED[why]) is None, why


def test_a_changed_constant_is_refused_ac_230_5():  # AC-230.5
    old = "LIMIT = 1\n" + OLD
    assert judge(old, old.replace("LIMIT = 1", "LIMIT = 2") + ADD) is None


def test_a_method_on_a_class_that_is_not_a_test_class_is_refused_ac_230_5():  # AC-230.5
    old = "# AC-007.1\nclass Helper:\n    pass\n\n\n" + OLD
    new = old.replace("    pass\n", "    # AC-007.2\n    def test_m(self):\n        assert 1\n", 1)
    assert judge(old, new) is None


def test_a_name_used_as_a_fixture_string_is_refused_ac_230_5():  # AC-230.5
    old = '# AC-007.1\n@pytest.mark.usefixtures("fresh")\ndef test_alert():\n    assert 1\n'
    assert judge(old, old + "\n\n@pytest.fixture\ndef fresh():\n    return 1\n\n\n# AC-007.2\ndef test_new():\n    assert 1\n") is None


def test_a_refused_file_keeps_its_old_reason_ac_230_5(built):  # AC-230.5
    root, t = built
    old = t.read_text()   # the committed base (HEAD)
    t.write_text(t.read_text() + "\n\npytestmark = 1\n")
    before = spec.test_diff(root, "HEAD", [FILE])[FILE]
    # the added test names AC-007.1 like the base, so the criteria set stays the same
    t.write_text(t.read_text() + ADD.replace("AC-007.2", "AC-007.1"))
    after = spec.test_diff(root, "HEAD", [FILE])[FILE]
    assert before[0] is False and after[0] is False                    # the refusal stays a refusal
    assert after == spec.formatting_only(old, t.read_text(), FILE) and "added tests only" not in after[1]   # Contract 3: the old refusal text


def test_a_changed_test_beside_an_added_one_is_refused_by_the_command_ac_230_5(built, capsys):  # AC-230.5
    root, t = built
    t.write_text((t.read_text() + ADD).replace("assert send(password)", "assert not send(password)"))
    assert judge(OLD, t.read_text()) is None   # the new judge decides the case: not added tests only
    capsys.readouterr()
    assert spec.main(["--repo", str(root), "test-diff", "HEAD", FILE]) == 1
    assert "added tests only" not in capsys.readouterr().out


# ---------------- AC-230.6: a new test file in the fallback selection ----------------

NEW = "# AC-007.2\ndef test_new():\n    assert 2\n"


@pytest.mark.parametrize("text,names", [
    (NEW, "test_new"),
    (NEW + "\n\ndef test_b():\n    assert 1\n\n\ndef helper():\n    return 1\n", "test_new, test_b"),
    ("# AC-007.1\n\n\nclass TestA:\n    def test_x(self):\n        assert 1\n", "TestA::test_x"),
    ('"""AC-007.1"""\n\n\n@pytest.fixture\ndef f():\n    return 1\n\n\ndef test_z():\n    assert 1\n', "test_z"),
])
def test_a_new_test_file_with_a_test_and_a_criterion_passes_ac_230_6(text, names):  # AC-230.6
    assert judge_new(text) == f"added test file: {names}"


@pytest.mark.parametrize("text", [
    "# AC-007.2\ndef helper():\n    return 1\n",
    NEW + "\n\n@pytest.fixture(autouse=True)\ndef env():\n    return 1\n",
    "def test_none():\n    assert 1\n",
    "# AC-007.3\ndef test_withdrawn():\n    assert 1\n",
    NEW + "\n\ndef test_broken(:\n",
])
def test_a_new_file_without_a_test_or_a_criterion_or_with_an_autouse_is_refused_ac_230_6(text):  # AC-230.6
    assert judge_new(text) is None


def test_a_new_file_that_is_not_python_is_refused_ac_230_6():  # AC-230.6
    assert judge_new(NEW, "page.test.ts") is None


def fallback_world(tmp_path):
    root, base = world(tmp_path, red_subject="test: add alert tests")
    (root / "tests" / "test_new.py").write_text(NEW)
    commit(root, "feat: the coder's own tests")
    return root, base


def test_the_fallback_selection_accepts_the_new_file_ac_230_6(tmp_path):  # AC-230.6
    root, base = fallback_world(tmp_path)
    assert spec.test_diff(root, base, [])["tests/test_new.py"] == (True, "added test file: test_new")


def test_the_cli_prints_the_added_test_file_line_and_exits_0_ac_230_6(tmp_path, monkeypatch, capsys):  # AC-230.6
    root, base = fallback_world(tmp_path)
    rc, out = run_main(root, monkeypatch, capsys, base)
    assert rc == 0 and "tests/test_new.py: added test file: test_new" in out.splitlines()
    assert "new or deleted file" not in out
    assert spec._approvals(root, base) == {}


def test_a_deleted_frozen_file_is_still_refused_in_the_fallback_ac_230_6(tmp_path):  # AC-230.6
    root, base = fallback_world(tmp_path)
    (root / "tests" / "test_alerts.py").unlink()
    commit(root, "chore: drop")
    assert judge_new(NEW) is not None   # the new judge exists and accepts a plain new file; a deletion is not its case
    assert spec.test_diff(root, base, ["tests/test_alerts.py"]) == {"tests/test_alerts.py": (False, "new or deleted file")}


@pytest.mark.parametrize("text", ["# AC-007.2\ndef helper():\n    return 1\n",
                                  NEW + "\n\n@pytest.fixture(autouse=True)\ndef env():\n    return 1\n"])
def test_a_new_file_without_a_test_or_with_an_autouse_is_refused_in_the_fallback_ac_230_6(tmp_path, text):  # AC-230.6
    root, base = fallback_world(tmp_path)
    (root / "tests" / "test_new.py").write_text(text)
    commit(root, "chore: edit")
    assert judge_new(text) is None   # the new judge refuses this file
    assert spec.test_diff(root, base, [])["tests/test_new.py"] == (False, "new or deleted file")


def test_an_explicit_new_file_keeps_todays_refusal_ac_230_6(tmp_path):  # AC-230.6
    root, base = fallback_world(tmp_path)
    assert judge_new(NEW) is not None   # the new judge would accept it, but an explicit path keeps the refusal
    assert spec.test_diff(root, base, ["tests/test_new.py"]) == {"tests/test_new.py": (False, "new or deleted file")}


def test_a_changed_file_in_the_fallback_gets_the_added_tests_line_ac_230_6(tmp_path):  # AC-230.6
    root, base = fallback_world(tmp_path)
    (root / "tests" / "test_other.py").write_text("def test_o():\n    assert 1\n\n\n# AC-007.1\ndef test_o2():\n    assert 2\n")
    commit(root, "feat: more")
    assert spec.test_diff(root, base, [])["tests/test_other.py"] == (True, "added tests only: test_o2")
