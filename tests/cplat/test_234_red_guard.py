"""Spec 234 acceptance tests: the red check judges guard criteria (AC-234.1, AC-234.2) and names a missing dependency (AC-234.3).

Seam: `quiet.main(["test-fast", "--red", ...])` in a small git repo with a fake `devbox` that runs a real pytest, as in
`test_205_red_check.py` and `test_205_amended_red_check.py` (whose fixtures and constants these tests reuse). A first build
has no `--spec` (the guard criteria come from the `building` spec of the repo); an amended spec passes `--spec`.
Contract: design.md, section "Contract", "Spec marker" and "Red check output".
"""
import json
import re

import pytest

import quiet
from test_205_amended_red_check import LOG_AMENDED, LOG_BUILT, SPEC_ID, world  # noqa: F401  (fixture)

BUILDING_LOG = "- 2026-10-01 created\n- 2026-10-02 approved\n- 2026-10-03 building"

CRITERIA = """- **AC-007.1** Given a rule, when the price crosses it, then an email is sent. (guard)
- **AC-007.2** Given a rule, when a webhook is set, then it is called.
- **AC-007.3** Given a rule, when it is deleted, then no email is sent. (smoke) (guard)
- **AC-007.4** Given a rule, when it is listed, then it is shown. (guard) (smoke)
- **AC-007.5** Given a rule, when it is renamed, then the old name is gone."""


def first_build(world, tests):
    world.spec(criteria=CRITERIA, changelog=BUILDING_LOG, status="building")
    world.put("tests/test_g.py", tests)
    world.commit("spec 007 building")
    return world


def run_red(capsys, *args):
    capsys.readouterr()
    rc = quiet.main(["test-fast", "--red", *args])
    out = capsys.readouterr().out
    lines = out.splitlines()
    rows = {}
    for ln in lines:
        node, sep, rest = ln.partition(": ")
        if sep and "::" in node:
            cls, _, why = rest.partition(" — ")
            rows[node.split("::", 1)[1]] = (cls, why)
    return rc, rows, lines


def red(capsys, *files):
    return run_red(capsys, "--", *files)


def summary(lines):
    return next(ln for ln in lines if ln.startswith("red check: "))


def on_escalation(lines):
    found = [ln for ln in lines if ln.startswith("on escalation:")]
    assert len(found) <= 1
    return found[0] if found else None


# ---------------- AC-234.1: the guard marker, first build ----------------

GUARDS = '''
def test_email():  # AC-007.1
    assert True


def test_deleted():  # AC-007.3
    assert True


def test_listed():  # AC-007.4
    assert True


def test_new_behaviour():  # AC-007.2
    assert 1 == 2
'''


def test_a_passing_guard_test_is_judged_passes_guard_and_counts_toward_exit_0_ac_234_1(world, capsys):  # AC-234.1
    first_build(world, GUARDS)
    rc, rows, lines = red(capsys, "tests/test_g.py")
    assert rows["test_email"] == ("passes (guard: AC-007.1)", "")
    assert rows["test_new_behaviour"][0] == "missing behaviour"
    assert on_escalation(lines) is None
    assert "1 missing behaviour" in summary(lines) and "3 passes (guard)" in summary(lines)
    assert rc == 0


def test_both_orders_of_the_smoke_marker_make_a_guard_ac_234_1(world, capsys):  # AC-234.1
    first_build(world, GUARDS)
    rc, rows, _ = red(capsys, "tests/test_g.py")
    assert rows["test_deleted"] == ("passes (guard: AC-007.3)", "")           # (smoke) (guard)
    assert rows["test_listed"] == ("passes (guard: AC-007.4)", "")            # (guard) (smoke)
    assert rc == 0


def test_a_run_of_guard_passes_alone_exits_0_ac_234_1(world, capsys):  # AC-234.1
    first_build(world, "def test_email():  # AC-007.1\n    assert True\n")
    rc, rows, lines = red(capsys, "tests/test_g.py")
    assert rows["test_email"] == ("passes (guard: AC-007.1)", "") and rc == 0
    assert on_escalation(lines) is None


def test_a_guard_test_that_does_not_pass_prints_its_class_and_exception_and_exits_1_ac_234_1(world, capsys):  # AC-234.1
    first_build(world, '''
def test_assertion():  # AC-007.1
    assert 1 == 2


def test_error():  # AC-007.3
    {}["k"]


def test_new_behaviour():  # AC-007.2
    assert 1 == 2
''')
    rc, rows, _ = red(capsys, "tests/test_g.py")
    cls, why = rows["test_assertion"]
    assert cls == "missing behaviour (guard: AC-007.1 must pass)" and why.startswith("AssertionError")
    cls, why = rows["test_error"]
    assert cls == "test error (guard: AC-007.3 must pass)" and why.startswith("KeyError")
    assert rows["test_new_behaviour"][0] == "missing behaviour"
    assert rc == 1


def test_a_test_that_also_traces_to_an_unmarked_criterion_is_judged_by_it_ac_234_1(world, capsys):  # AC-234.1
    first_build(world, '''
def test_fails():  # AC-007.1, AC-007.2
    assert 1 == 2


def test_passes():  # AC-007.1, AC-007.2
    assert True
''')
    rc, rows, lines = red(capsys, "tests/test_g.py")
    assert rows["test_fails"][0] == "missing behaviour"
    assert rows["test_passes"] == ("passes", "")
    assert rc == 1
    assert (on_escalation(lines) or "no escalation line").endswith("; if AC-007.2 keeps existing behaviour, mark it (guard) in the spec")


def test_a_test_that_traces_to_no_criterion_is_judged_as_before_ac_234_1(world, capsys):  # AC-234.1
    first_build(world, "def test_other():  # AC-007.2\n    assert 1 == 2\n")
    world.put("tests/test_free.py", "def test_free():\n    assert True\n")           # a file that names no criterion
    rc, rows, lines = red(capsys, "tests/test_g.py", "tests/test_free.py")
    assert rows["test_free"] == ("passes", "") and rows["test_other"][0] == "missing behaviour"
    assert rc == 1
    reason = on_escalation(lines) or "no escalation line"
    assert "tests/test_free.py::test_free (passes)" in reason and "keeps existing behaviour" not in reason   # it traces to no criterion


# ---------------- AC-234.1: an amended spec ----------------

def amended(world, guard, tests):
    built = ("- **AC-007.1** Given a rule, when the price crosses it, then an email is sent.\n"
             "- **AC-007.2** Given a rule, when a webhook is set, then it is called.")
    changed = ("- **AC-007.1** Given a rule, when the price crosses it, then an email is sent.\n"
               f"- **AC-007.2** Given a rule, when a webhook is set, then it is called within 5 seconds.{' (guard)' if guard else ''}\n"
               "- **AC-007.4** Given a rule, when it fires twice, then one email is sent.")
    world.spec(criteria=built, changelog=LOG_BUILT, status="done")
    world.put("tests/test_a.py", tests)
    world.commit("spec 007 done")
    world.spec(criteria=changed, changelog=LOG_AMENDED, status="approved", assumption="Email and webhook.")
    world.commit("amend spec 007")
    return world


AMENDED_TESTS = '''
def test_email():  # AC-007.1
    assert True


def test_webhook():  # AC-007.2
    assert True


def test_twice():  # AC-007.4
    assert 1 == 2
'''


def test_a_guard_test_of_a_changed_criterion_passes_at_red_time_in_an_amended_spec_ac_234_1(world, capsys):  # AC-234.1
    amended(world, True, AMENDED_TESTS)
    rc, rows, lines = run_red(capsys, "--spec", SPEC_ID, "--", "tests/test_a.py")
    assert rows["test_webhook"] == ("passes (guard: AC-007.2)", "")
    assert rows["test_twice"][0] == "missing behaviour"
    assert rows["test_email"][0].startswith("passes (not judged")
    assert on_escalation(lines) is None
    assert rc == 0


def test_a_failing_guard_test_of_an_amended_spec_goes_back_like_a_test_error_ac_234_1(world, capsys):  # AC-234.1
    amended(world, True, AMENDED_TESTS.replace("def test_webhook():  # AC-007.2\n    assert True",
                                               "def test_webhook():  # AC-007.2\n    assert 1 == 2"))
    rc, rows, _ = run_red(capsys, "--spec", SPEC_ID, "--", "tests/test_a.py")
    assert rows["test_webhook"][0] == "missing behaviour (guard: AC-007.2 must pass)"
    assert rc == 1


# ---------------- AC-234.2: the reason names the (guard) fix ----------------

def test_a_passing_test_of_an_unmarked_criterion_escalates_with_the_guard_hint_ac_234_2(world, capsys):  # AC-234.2
    first_build(world, '''
def test_new_behaviour():  # AC-007.2
    assert True


def test_still_missing():  # AC-007.5
    assert 1 == 2
''')
    rc, rows, lines = red(capsys, "tests/test_g.py")
    assert rows["test_new_behaviour"] == ("passes", "")
    assert rc == 1
    reason = on_escalation(lines)
    assert reason is not None and lines.index(reason) > lines.index(summary(lines))      # after the summary
    assert reason.startswith("on escalation: wrong failures after 2 tester rounds: ")
    assert "tests/test_g.py::test_new_behaviour (passes)" in reason
    assert "test_still_missing" not in reason                                          # it counts toward exit 0
    assert reason.endswith("; if AC-007.2 keeps existing behaviour, mark it (guard) in the spec")


def test_the_hint_names_every_unmarked_criterion_sorted_ac_234_2(world, capsys):  # AC-234.2
    first_build(world, '''
def test_a():  # AC-007.5, AC-007.2
    assert True


def test_b():  # AC-007.1
    assert 1 == 2
''')
    rc, rows, lines = red(capsys, "tests/test_g.py")
    assert rc == 1
    assert (on_escalation(lines) or "no escalation line").endswith("; if AC-007.2, AC-007.5 keeps existing behaviour, mark it (guard) in the spec")


def test_a_failing_row_alone_gets_no_guard_hint_ac_234_2(world, capsys):  # AC-234.2
    first_build(world, "def test_err():  # AC-007.2\n    {}['k']\n")
    rc, rows, lines = red(capsys, "tests/test_g.py")
    reason = on_escalation(lines)
    assert rc == 1 and reason is not None
    assert "tests/test_g.py::test_err (test error: KeyError" in reason
    assert "(guard)" not in reason


def test_an_amended_spec_gets_the_same_line_ac_234_2(world, capsys):  # AC-234.2
    amended(world, False, AMENDED_TESTS)
    rc, rows, lines = run_red(capsys, "--spec", SPEC_ID, "--", "tests/test_a.py")
    assert rows["test_webhook"][0] == "passes"
    assert rc == 1
    assert (on_escalation(lines) or "no escalation line").endswith("; if AC-007.2 keeps existing behaviour, mark it (guard) in the spec")


def test_a_regression_prints_no_escalation_line_ac_234_2(world, capsys):  # AC-234.2
    amended(world, False, AMENDED_TESTS.replace("def test_email():  # AC-007.1\n    assert True",
                                                "def test_email():  # AC-007.1\n    assert 1 == 2"))
    rc, rows, lines = run_red(capsys, "--spec", SPEC_ID, "--", "tests/test_a.py")
    assert rows["test_email"][0] == "regression" and rc == 1
    assert on_escalation(lines) is None
    assert record(world).get("missing") == []


# ---------------- AC-234.3: missing dependencies ----------------

def missing_line(kind, name):
    return f"test error (missing dependency: {kind} {name})"


def record(world):
    return json.loads((world.root / ".git" / "cplat-red-check.json").read_text())


def test_a_missing_package_is_a_test_error_naming_the_dependency_ac_234_3(world, capsys):  # AC-234.3
    world.put("tests/test_red.py", "def test_a():\n    import testcontainers_234  # noqa: F401\n")
    world.put("tests/test_top.py", "import testcontainers_234.postgres\n\n\ndef test_b():\n    assert True\n")
    why = "testcontainers_234 is not installed: add it to the dev dependencies"
    rc, rows, _ = red(capsys, "tests/test_red.py")
    assert rows["test_a"] == (missing_line("package", "testcontainers_234"), why) and rc == 1
    rc, rows, _ = red(capsys, "tests/test_top.py")                                     # at collection too
    assert rows["test_b"] == (missing_line("package", "testcontainers_234"), why) and rc == 1


def test_a_missing_package_raised_in_non_test_code_is_named_too_ac_234_3(world, capsys):  # AC-234.3
    world.put("pkg/store.py", "import testcontainers_234  # noqa: F401\n")
    world.put("tests/test_red.py", "def test_a():\n    import pkg.store  # noqa: F401\n")
    rc, rows, _ = red(capsys, "tests/test_red.py")
    assert rows["test_a"][0] == missing_line("package", "testcontainers_234") and rc == 1


def test_an_undefined_fixture_is_a_missing_dependency_ac_234_3(world, capsys):  # AC-234.3
    world.put("tests/test_red.py", "def test_a(no_such_fixture_234):\n    assert no_such_fixture_234\n")
    rc, rows, _ = red(capsys, "tests/test_red.py")
    assert rows["test_a"][0] == missing_line("fixture", "no_such_fixture_234") and rc == 1


def test_a_fixture_that_a_repo_file_defines_is_no_missing_dependency_ac_234_3(world, capsys):  # AC-234.3
    world.put("tests/test_defines.py", "import pytest\n\n\n@pytest.fixture()\ndef shared_234():\n    return 1\n")
    world.put("tests/test_red.py", "def test_a(shared_234):\n    assert shared_234\n")
    rc, rows, _ = red(capsys, "tests/test_red.py")                  # the defining file is not part of this run
    assert rows["test_a"][0] == "test error" and rc == 1
    assert record(world).get("missing") == []                       # a fixture the repo defines is no missing dependency


def test_a_missing_executable_started_by_a_test_is_named_ac_234_3(world, capsys):  # AC-234.3
    world.put("tests/test_red.py", "import subprocess\n\n\ndef test_a():\n    subprocess.run(['no_such_prog_234', '--version'], check=True)\n")
    rc, rows, _ = red(capsys, "tests/test_red.py")
    cls, why = rows["test_a"]
    assert cls == missing_line("executable", "no_such_prog_234") and why.startswith("FileNotFoundError") and rc == 1


def test_a_missing_executable_started_by_non_test_code_is_no_missing_behaviour_ac_234_3(world, capsys):  # AC-234.3
    world.put("pkg/runner.py", "import subprocess\n\n\ndef start():\n    subprocess.run(['no_such_prog_234'], check=True)\n")
    world.put("tests/test_red.py", "import pkg.runner\n\n\ndef test_a():\n    pkg.runner.start()\n")
    rc, rows, _ = red(capsys, "tests/test_red.py")
    assert rows["test_a"][0] == missing_line("executable", "no_such_prog_234") and rc == 1


def test_a_missing_file_without_a_process_start_stays_a_plain_test_error_ac_234_3(world, capsys):  # AC-234.3
    world.put("tests/test_red.py", "def test_a():\n    open('no_dir_234/x.txt')\n")
    rc, rows, _ = red(capsys, "tests/test_red.py")
    cls, why = rows["test_a"]
    assert cls == "test error" and why.startswith("FileNotFoundError") and rc == 1
    assert record(world).get("missing") == []


def test_the_summary_counts_missing_dependencies_as_test_errors_and_the_record_lists_them_ac_234_3(world, capsys):  # AC-234.3
    world.put("tests/test_red.py", "def test_a():\n    import testcontainers_234  # noqa: F401\n\n\n"
                                   "def test_b(no_such_fixture_234):\n    assert 1\n\n\ndef test_c():\n    assert 1 == 2\n")
    rc, rows, lines = red(capsys, "tests/test_red.py")
    assert re.search(r"\b2 test error\b", summary(lines)) and "1 missing behaviour" in summary(lines)
    missing = sorted(record(world).get("missing") or [], key=lambda m: m["node"])
    assert missing == [
        {"node": "tests/test_red.py::test_a", "kind": "package", "name": "testcontainers_234"},
        {"node": "tests/test_red.py::test_b", "kind": "fixture", "name": "no_such_fixture_234"}]
    assert rc == 1


def test_a_check_without_a_missing_dependency_records_an_empty_list_ac_234_3(world, capsys):  # AC-234.3
    world.put("tests/test_red.py", "def test_a():\n    assert 1 == 2\n")
    assert red(capsys, "tests/test_red.py")[0] == 0
    assert record(world).get("missing") == []


def test_a_missing_dependency_of_a_guard_test_is_still_a_missing_dependency_ac_234_3(world, capsys):  # AC-234.3
    first_build(world, "def test_g():  # AC-007.1\n    import testcontainers_234  # noqa: F401\n")
    rc, rows, _ = red(capsys, "tests/test_g.py")
    assert rows["test_g"][0] == missing_line("package", "testcontainers_234") and rc == 1


def test_a_missing_dependency_is_never_a_regression_in_an_amended_spec_ac_234_3(world, capsys):  # AC-234.3
    amended(world, False, AMENDED_TESTS.replace("def test_email():  # AC-007.1\n    assert True",
                                                "def test_email():  # AC-007.1\n    import testcontainers_234  # noqa: F401"))
    rc, rows, _ = run_red(capsys, "--spec", SPEC_ID, "--", "tests/test_a.py")
    assert rows["test_email"][0] == missing_line("package", "testcontainers_234")
    assert rc == 1
