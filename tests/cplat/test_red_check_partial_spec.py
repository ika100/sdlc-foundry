"""The red check of a spec delivered over several PRs judges only the criteria its verification.md has not yet marked `met`.

Seams: `quiet.main(["test-fast", "--red", "--spec", <spec>, "--", ...])` in the small git repo of `test_205_amended_red_check.py`
(shape service-python, fake `devbox` running a real pytest); `cplat.main(["component", "build", "tests", <spec>, "--red"])`.
"""
import json

import pytest

import quiet
from test_205_amended_red_check import SPEC_ID, SPEC_REL, World, git, red, world  # noqa: F401  (world is a fixture)
from test_205_build_red_check import FILES, build_tests, pytest_repo

CRITERIA = """- **AC-007.1** Given a rule, when the price crosses it, then an email is sent.
- **AC-007.2** Given a rule, when a webhook is set, then it is called."""
LOG = "- 2026-10-01 created\n- 2026-10-02 approved\n- 2026-10-03 building"
VERIFICATION = """# Verification

| AC | Verdict | Evidence |
|---|---|---|
| AC-007.1 | {first} | tests/test_alerts.py |
| AC-007.2 | pending (PR 2) | |
"""
TESTS = '''def test_email_is_sent():  # AC-007.1
    assert {first}


def test_webhook_is_called():  # AC-007.2
    assert {second}
'''
FILE = "tests/test_alerts.py"


def deliver(world, first="met", verification=True, first_ok=True, second_ok=False):
    world.spec(criteria=CRITERIA, changelog=LOG, status="building")
    world.put(FILE, TESTS.format(first="True" if first_ok else "1 == 2", second="True" if second_ok else "1 == 2"))
    if verification:
        world.put(f"docs/specs/{SPEC_ID}/verification.md", VERIFICATION.format(first=first))
    world.commit("spec 007, PR 2")


def test_a_criterion_met_by_an_earlier_pr_is_not_judged(world, capsys):
    deliver(world)
    rc, rows, lines, err = red(capsys, SPEC_ID, FILE)
    assert lines[0].startswith("red check: judging the tests of AC-007.2 ") and "AC-007.1 met" in lines[0]
    assert rows["test_email_is_sent"] == ("passes (not judged: AC-007.1 unchanged)", "")
    assert rows["test_webhook_is_called"][0] == "missing behaviour"
    assert rc == 0, "\n".join(lines) + err


def test_a_met_criterion_whose_test_fails_is_a_regression(world, capsys):
    deliver(world, first_ok=False)
    rc, rows, lines, _ = red(capsys, SPEC_ID, FILE)
    assert rows["test_email_is_sent"][0] == "regression"
    assert rc == 1


def test_without_a_verification_every_test_is_judged(world, capsys):
    deliver(world, verification=False, second_ok=True)
    rc, rows, lines, _ = red(capsys, SPEC_ID, FILE)
    assert not lines[0].startswith("red check: ")
    assert rows["test_email_is_sent"] == ("passes", "") and rows["test_webhook_is_called"] == ("passes", "")
    assert rc == 1


def test_with_no_criterion_met_every_test_is_judged(world, capsys):
    deliver(world, first="not met", second_ok=True)
    rc, rows, lines, _ = red(capsys, SPEC_ID, FILE)
    assert rows["test_email_is_sent"] == ("passes", "")
    assert rc == 1


def test_build_tests_adds_the_spec_when_partly_delivered(tmp_path, capsys):
    root = pytest_repo(tmp_path)
    (root / "docs" / "specs" / SPEC_ID / "verification.md").write_text(
        "| AC | Verdict | Evidence |\n|---|---|---|\n| AC-007.1 | met | x |\n| AC-007.2 | pending (PR 2) | |\n")
    rc, out, err = build_tests(capsys, root, "--red", "--json")
    assert rc == 0, err
    doc = json.loads(out)
    assert doc["command"] == " ".join(["cplat", "quiet", "test-fast", "--red", "--spec", SPEC_ID, "--", *FILES])


def test_build_tests_keeps_the_line_without_a_verification(tmp_path, capsys):
    root = pytest_repo(tmp_path)
    rc, out, err = build_tests(capsys, root, "--red", "--json")
    assert rc == 0, err
    assert "--spec" not in json.loads(out)["command"]
