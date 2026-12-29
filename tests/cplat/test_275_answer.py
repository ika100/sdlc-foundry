"""Spec 275 acceptance tests: the person answers each file question of a spec's frozen-test need once, with
`cplat dispatch answer <item> --question <file> --answer ...` (AC-275.6).

Seam: the dispatcher world of spec 167 (dispatch_world.py, support_266.stopped_spec): spec 7 ended escalated with cause `decision`;
the test seeds the run records of the stop with refused files (`deferred_test_refusals` items that carry `sha256`). Contract:
design.md, section `cplat dispatch answer <item> --question <file>`.
"""
import re

import pytest

import runs
from dispatch_world import SLUG, world  # noqa: F401  (fixture)
from support_266 import stopped_spec

A = "tests/test_alerts.py"
B = "tests/test_hooks.py"
STOP = "frozen acceptance test change refused (assertion lines changed)"


def refusal(file, sha, spec_id):
    return {"file": file, "task": "t2", "reason": "assertion lines changed (no answer names this file)", "at": "2026-11-10T11:00:00Z",
            "sha256": sha * 64, "proposed": "the fixture", "diff": "+1/-1 lines", "spec": spec_id}


@pytest.fixture(autouse=True)
def person(monkeypatch):
    for var in ("CPLAT_HEADLESS", "CPLAT_UNIT", "CPLAT_SYSTEM_DIR"):
        monkeypatch.delenv(var, raising=False)


def two_questions(world):
    sid = stopped_spec(world, reason=f"{A}: {STOP}")
    rid = runs.start("ship", repo=SLUG, spec=sid)
    runs.phase(rid, "build")
    runs.finish(rid, "escalated", escalation={"reason": f"{A}: {STOP}", "cause": "decision"},
                fields={"deferred_test_refusals": [refusal(A, "a", sid), refusal(B, "b", sid)]})
    return sid, world.worktree("spec-007") / "docs" / "specs" / sid / "spec.md"


def answer(world, file, text="yes, apply it"):
    return world.run("answer", "spec-7", "--question", file, "--answer", text)


def lines_of(path):
    return re.findall(r'^- \d{4}-\d\d-\d\d answer to the stop of spec-007\.1 approved by the user: "(.*)"$', path.read_text(), re.M)


def test_an_answer_to_one_file_is_recorded_once_and_the_item_waits_for_the_others_ac_275_6(world):  # AC-275.6
    sid, spec_md = two_questions(world)
    r = answer(world, A)
    assert r.rc == 0, r
    assert f"answered {A}: 1 of 2 questions of spec 007 answered; it waits for the others" in r.lines
    assert lines_of(spec_md) == [f"yes, apply it ({A})"]
    assert any("Undo: git -C" in ln for ln in r.lines)


def test_the_last_answer_resumes_the_item_ac_275_6(world):  # AC-275.6
    sid, spec_md = two_questions(world)
    assert answer(world, A).rc == 0
    r = answer(world, B, "yes, the same")
    assert r.rc == 0, r
    assert f"answered {B}: spec 007; it goes on from build" in r.lines
    assert lines_of(spec_md) == [f"yes, apply it ({A})", f"yes, the same ({B})"]


def test_an_answered_file_is_found_by_the_answer_records_and_trusted_ac_275_6(world):  # AC-275.6
    """A unit that meets the file later reads the answer by AC-275.2 / AC-239.2: its commit is in the ledger."""
    import answer_records
    sid, spec_md = two_questions(world)
    assert answer(world, A).rc == 0
    assert [e["file"] for e in answer_records.entries(SLUG, sid)] == [A]
    assert set(answer_records.answered(SLUG, sid)) == {A}
    worktree = world.worktree("spec-007")
    assert any(A in text for text in answer_records.trusted_answers(worktree, sid))


def test_a_file_that_is_no_open_question_is_refused_ac_275_6(world):  # AC-275.6
    sid, spec_md = two_questions(world)
    r = answer(world, "tests/test_other.py")
    assert r.rc == 1, r
    assert f"spec 007 has no open question tests/test_other.py (it asks {A}, {B})" in r.out + r.err
    assert lines_of(spec_md) == []

