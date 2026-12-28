"""#1282: a stop whose reason asks a person to choose or act is recorded as cause `decision`."""
import dispatch_units as du
import pytest

ALERT = "CodeQL alert 40 is still open; the coordinator must dismiss it as 'used in tests'"


@pytest.mark.parametrize("cause", ["environment", "unknown", None, ""])
def test_a_reason_asking_a_person_to_act_is_a_decision(cause):
    assert du._cause_for(ALERT, cause) == "decision"


@pytest.mark.parametrize("reason", ["the user needs to approve the plan", "needs your decision on the store", "please renew the token"])
def test_other_questions_for_a_person_are_decisions(reason):
    assert du._cause_for(reason, "environment") == "decision"


def test_an_environment_fault_stays_environment():
    assert du._cause_for("the headless process could not be started: no such file", "environment") == "environment"


@pytest.mark.parametrize("cause", ["code", "platform"])
def test_a_specific_cause_is_kept(cause):
    assert du._cause_for(ALERT, cause) == cause
