"""Unit tests of testdiff_correct (spec 269): the review store, the review checks and the order of the `--correct` checks."""
import json

import pytest

import testdiff_correct as tc
from support_269 import CORRECTED, FILE, FINDING, REASON, entry, review, world, write_ledger  # noqa: F401  (fixture)


@pytest.mark.parametrize("verdict, kind, finding, by, text", [
    (None, None, FINDING, "reviewer", "--verdict"),
    ("maybe", None, FINDING, "reviewer", "--verdict"),
    ("right", None, None, "reviewer", "--finding"),
    ("right", None, FINDING, None, "--finding"),
    ("wrong", "design", FINDING, "svc:coder", "neither the task's coder nor the test's tester"),
    ("wrong", None, FINDING, "reviewer", "--kind"),
    ("wrong", "typo", FINDING, "reviewer", "--kind"),
    ("wrong", "design", "no id here", "reviewer", "criterion id"),
])
def test_check_review_refuses_a_malformed_call(verdict, kind, finding, by, text):
    assert text in (tc.check_review(verdict, kind, finding, by) or "")


def test_check_review_accepts_right_without_a_kind():
    assert tc.check_review("right", None, "AC-007.1: fine", "reviewer") is None
    assert tc.check_review("wrong", "existing", FINDING, "reviewer") is None


def test_the_newest_review_wins_and_is_kept_per_file(world):
    tc.record_review(world.root, world.red, FILE, "wrong", "design", FINDING, "reviewer", "t2")
    tc.record_review(world.root, world.red, FILE, "right", None, "AC-007.1: ok", "reviewer", "t2")
    assert tc.review_for(world.root, world.red, FILE)["verdict"] == "right"
    assert tc.review_for(world.root, world.red, "other.py") is None
    assert json.loads((world.root / ".git" / tc.REVIEWS).read_text())


def test_a_rejected_file_is_refused_with_its_escalate_line_and_nothing_is_recorded(world):
    world.unattended()
    assert review(world, "wrong", "design")[0] == 0
    write_ledger([entry(status="rejected", settle_reason="the test was right")])
    world.write(CORRECTED)
    code, lines = tc.correct(world.root, world.red, FILE, "t2", "design", REASON, None)
    assert code == 1
    assert lines[0] == f"{FILE}: correction C1 of this file was rejected (the test was right); no second correction is recorded"
    assert lines[1].startswith(f"  escalate: cplat component ship escalate '{FILE}: the rebuild after the rejected correction C1 cannot pass'")
    assert "--cause decision" in lines[1] and "(suggested: build the code to the frozen test)" in lines[1]


def test_the_task_comes_from_the_review_record_when_not_given(world):
    world.unattended()
    assert review(world, "wrong", "design", task="t4")[0] == 0
    world.write(CORRECTED)
    code, lines = tc.correct(world.root, world.red, FILE, None, "design", REASON, None)
    assert code == 0 and "correction recorded (design)" in lines[0]


def test_no_task_anywhere_is_an_exit_2(world):
    world.unattended()
    code, _ = tc.correct(world.root, world.red, FILE, None, "design", REASON, None)
    assert code == 2
