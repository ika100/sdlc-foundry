"""Spec 275, unit level: `testdiff_defer.judge_recorded` applies a one-to-one retag that a spec on the default branch records
or the answer settles, then judges by the unchanged rules of spec 239; `judge` (used by `--correct`) is untouched; a refusal
records what the spec need needs and its escalate line asks the retag question.

Seams: `judge_recorded`, `judge`, `defer` and `escalate_hint` of `testdiff_defer` in the world of spec 239 / 269."""
import hashlib

import testdiff_defer as td
from support_239 import ANSWER, CHANGED_VALUE, FILE, KEPT, OLD, SPEC, WHY, world  # noqa: F401  (fixture)
from test_275_defer import RETAG, RETAG_STRIKE, spec_009_on_main, strike_on_main
from support_269 import NEWER_SPEC

PAIR = "AC-007.1 -> AC-009.1"


def judged(world, new, answer=None, old=OLD):
    return td.judge_recorded(world.root, old, new, FILE, answer)


def test_a_retag_a_strike_line_records_is_applied(world):
    strike_on_main(world)
    assert judged(world, RETAG_STRIKE) == (True, "assertions kept",
                                          [{"from": "AC-007.1", "to": "AC-007.4", "by": "spec", "spec": SPEC}])


def test_a_retag_a_marker_records_is_applied(world):
    spec_009_on_main(world)
    assert judged(world, RETAG) == (True, "assertions kept",
                                    [{"from": "AC-007.1", "to": "AC-009.1", "by": "spec", "spec": NEWER_SPEC}])


def test_a_retag_with_a_helper_fix_is_judged_after_the_pairs_are_applied(world):
    spec_009_on_main(world)
    ok, rule, retag = judged(world, KEPT.replace("AC-007.1", "AC-009.1"))
    assert (ok, rule) == (True, "assertions kept") and retag[0]["by"] == "spec"


def test_an_unrecorded_retag_with_an_affirmative_answer_is_accepted_under_rule_answer(world):
    assert judged(world, RETAG, ANSWER) == (True, "answer",
                                            [{"from": "AC-007.1", "to": "AC-009.1", "by": "answer", "spec": None}])


def test_an_unrecorded_retag_without_an_answer_is_refused(world):
    ok, why, retag = judged(world, RETAG, None)
    assert not ok and retag == []
    assert why == f"criterion ids changed: ['AC-007.1', 'AC-009.1'] (no spec or answer records {PAIR})"


def test_a_rejecting_answer_is_no_answer(world):
    assert td.answer_for(world.root, FILE) is None
    world.ship_state(answer=f"no, do not apply the retag of {FILE}")
    assert td.answer_for(world.root, FILE) is None
    assert not judged(world, RETAG, td.answer_for(world.root, FILE))[0]


def test_a_merged_id_is_refused_even_with_an_answer(world):
    merged = OLD.replace("AC-007.1", "AC-009.1").replace("AC-007.2", "AC-009.1")
    ok, why, _ = judged(world, merged, ANSWER)
    assert not ok and why == "criterion ids changed: ['AC-007.1', 'AC-007.2', 'AC-009.1']"


def test_a_removed_test_and_an_added_skip_are_refused_alongside_a_recorded_retag(world):
    spec_009_on_main(world)
    assert judged(world, RETAG.replace("def test_hook():", "def test_hooks():"))[1] == "test removed or renamed: test_hook"
    assert judged(world, RETAG.replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():"))[1:] == ("adds a skip", [])


def test_judge_is_unchanged_and_still_refuses_a_retag_as_correct_does(world):
    spec_009_on_main(world)
    assert td.judge(OLD, RETAG, FILE, "correction") == (False, "criterion ids changed: ['AC-007.1', 'AC-009.1']")


def test_a_refusal_records_the_sha_the_proposal_and_the_spec(world):
    world.unattended()
    world.with_run()
    world.write(RETAG)
    (_, ok, text), = td.defer(world.root, world.red, [FILE], "t2", WHY)
    assert not ok
    (item,) = world.run_items("deferred_test_refusals")
    assert item["sha256"] == hashlib.sha256(RETAG.encode()).hexdigest()
    assert item["proposed"] == WHY and item["spec"] == SPEC and item["diff"].startswith("+")
    assert "--question 'Apply the retag " + PAIR + f" to {FILE} as a deferred approval" in text
    assert "(suggested: yes, apply the retag as a deferred approval)" in text


def test_the_retag_question_is_asked_only_for_the_missing_record(world):
    other = td.escalate_hint(FILE, "criterion ids changed: ['AC-007.1']", WHY, "s", "cd" * 32, "3")
    assert f"--question 'Approve this change of {FILE}, lines 3 (" in other and "sha256 " + "cd" * 6 + ")? (suggested: approve)'" in other
