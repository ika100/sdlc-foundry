"""Spec 269 (AC-269.7): the system ship never resumes the land's wait for the person with a suggested answer, and
`dispatch answer --question` takes a number or a correction key only. The routing of the answers is in test_269_dispatch.py."""
import pytest

import appship_sched
import dispatch_answer as da
import dispatch_state as ds

WAITING = "waiting for the person: 1 spec change(s) of 007-price-alerts need approval before the merge"
QS = [{"text": "C1: approve the change of tests/x.py (design)? (suggested: approve)", "suggested": "approve", "key": "C1"}]


@pytest.mark.parametrize("env, expected", [({}, "ask"), ({"CPLAT_HEADLESS": "1"}, "hold")])
def test_the_land_wait_is_never_resumed_with_a_suggested_answer(monkeypatch, env, expected):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert appship_sched.person_only(WAITING, QS)
    assert appship_sched.settle("decision", QS, WAITING, []) == expected


@pytest.mark.parametrize("text", ["C", "x1", "1.5", "c1x", "-1"])
def test_a_question_that_is_no_number_or_key_is_refused(text):
    with pytest.raises(ds.ItemRefused):
        da._question_arg(text)


def test_a_number_and_a_key_are_told_apart():
    assert da._question_arg("2") == (2, None, None)
    assert da._question_arg("C3") == (None, "C3", None)
    assert da._question_arg(None) == (None, None, None)


def test_an_unkeyed_stop_keeps_the_number_path():
    assert da._keyed({"questions": [{"text": "q"}]}, 1, None, {}) is None
