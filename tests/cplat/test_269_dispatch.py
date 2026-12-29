"""Spec 269 acceptance tests: the person answers the end approval with `cplat dispatch answer <item> --question C<n> --answer ...`
(AC-269.7 the need, AC-269.8 approve, AC-269.9 reject).

Seam: the dispatcher world of spec 167 (dispatch_world.py, support_266.stopped_spec): spec 7 ended escalated with cause `decision`
in phase land; the test gives its ship state one keyed question and the `corrections` snapshot the land writes, and the ledger an
entry for a test file committed in the unit's worktree. Contract: design.md, sections `cplat dispatch answer` and the land.
"""
import hashlib
import json

import pytest

import dispatch_answer as da
import spec
from dispatch_world import SLUG, git, world  # noqa: F401  (fixture)
from support_266 import stopped_spec
from support_269 import entry, ledger, write_ledger

FILE = "tests/test_alerts.py"
BEFORE = "def test_alert():  # AC-007.1\n    assert send() == 1\n"
AFTER = "def test_alert():  # AC-007.1\n    assert send() == 2\n"
WAITING = "waiting for the person: 1 spec change(s) of 007-price-alerts need approval before the merge"
QUESTION = f"C1: approve the change of {FILE} (design): assert send() == 1 -> assert send() == 2, because the design says 2? (suggested: approve)"


@pytest.fixture(autouse=True)
def person(monkeypatch):
    for var in ("CPLAT_HEADLESS", "CPLAT_UNIT", "CPLAT_SYSTEM_DIR"):
        monkeypatch.delenv(var, raising=False)


def stopped_with_correction(world):
    sid = stopped_spec(world, reason=WAITING, phase="land")
    wt = world.worktree("spec-007")
    (wt / "tests").mkdir(exist_ok=True)
    (wt / FILE).write_text(BEFORE)
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "test(007): acceptance tests")
    red = git(wt, "rev-parse", "HEAD").strip()
    blob = git(wt, "hash-object", "-w", FILE).strip()
    (wt / FILE).write_text(AFTER)
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "test(007): correct the expected value")
    branch = git(wt, "rev-parse", "--abbrev-ref", "HEAD").strip()
    task = spec.read(wt / "docs" / "specs" / sid).plan[0]["tasks"][0]["id"]
    write_ledger([entry("C1", repo=SLUG, spec_id=sid, file=FILE, task=task, red=red, before_blob=blob, branch=branch,
                        worktree=str(wt), sha256=hashlib.sha256(AFTER.encode()).hexdigest(),
                        old=["assert send() == 1"], new=["assert send() == 2"])])
    path = da.ds.unit_git_dir(wt) / "cplat-ship.json"
    st = json.loads(path.read_text())
    st["questions"] = [{"text": QUESTION, "suggested": "approve", "options": [], "key": "C1"}]
    st["corrections"] = ledger()
    path.write_text(json.dumps(st))
    return wt, path, task


def answer(world, text, question="C1"):
    return world.run("answer", "spec-7", "--question", question, "--answer", text)


def test_the_waiting_stop_keeps_one_keyed_question_per_item_ac_269_7(world):  # AC-269.7
    """The stop is an ordinary `escalation` (A5): `dispatch answer` finds the keyed question and the item stays pending."""
    stopped_with_correction(world)
    r = answer(world, "maybe")
    assert r.rc == 1 and "answer 'approve' or 'reject: <reason>'" in r.out + r.err, r      # C1 was found, no other need kind
    assert [e["status"] for e in ledger()] == ["pending"]


def test_an_approve_answer_settles_the_item_and_resumes_from_land_ac_269_8(world):  # AC-269.8
    wt, path, _ = stopped_with_correction(world)
    r = answer(world, "approve")
    assert r.rc == 0, r
    assert "answered C1: approved" in r.lines and "answered: spec 007; it goes on from land" in r.lines
    assert [e["status"] for e in ledger()] == ["approved"]
    assert "correction C1 approved by the user" in (wt / "docs" / "specs" / "007-price-alerts" / "spec.md").read_text()


def test_the_answer_is_case_insensitive_and_may_carry_words_ac_269_8(world):  # AC-269.8
    stopped_with_correction(world)
    r = answer(world, "  Approve, it is the design  ")
    assert r.rc == 0 and "answered C1: approved" in r.lines, r


@pytest.mark.parametrize("text", ["maybe", "yes", "", "no"])
def test_an_answer_that_is_neither_approve_nor_reject_leaves_the_item_pending_ac_269_8(world, text):  # AC-269.8
    stopped_with_correction(world)
    r = answer(world, text or " ")
    assert r.rc == 1, r
    assert "answer 'approve' or 'reject: <reason>'" in r.out + r.err
    assert [e["status"] for e in ledger()] == ["pending"]


def test_an_unattended_session_cannot_answer_ac_269_8(world, monkeypatch):  # AC-269.8
    stopped_with_correction(world)
    for var, value in (("CPLAT_HEADLESS", "1"), ("CPLAT_UNIT", "verification")):
        monkeypatch.delenv("CPLAT_HEADLESS", raising=False)
        monkeypatch.delenv("CPLAT_UNIT", raising=False)
        monkeypatch.setenv(var, value)
        r = answer(world, "approve")
        assert r.rc == 1 and "only the person approves spec changes" in r.out + r.err, (var, r)
        assert [e["status"] for e in ledger()] == ["pending"]


def test_a_reject_answer_reverts_and_sends_the_unit_back_to_build_ac_269_9(world):  # AC-269.9
    wt, path, task = stopped_with_correction(world)
    r = answer(world, "reject: the test is right, the code is wrong")
    assert r.rc == 0, r
    assert f"answered C1: rejected; task {task} is built again" in r.lines
    assert f"answered: spec 007; it goes on from build (rebuild of {task})" in r.lines
    assert (wt / FILE).read_text() == BEFORE
    assert [e["status"] for e in ledger()] == ["rejected"]
    st = json.loads(path.read_text())
    assert st["phase"] == "build"
    assert st["corrections_rebuild"]["tasks"][0]["reason"] == "the test is right, the code is wrong"


def test_the_question_may_also_be_given_by_its_number_ac_269_8(world):  # AC-269.8
    stopped_with_correction(world)
    r = answer(world, "approve", question="1")
    assert r.rc == 0 and "answered C1: approved" in r.lines, r


def test_a_question_that_does_not_exist_is_refused_ac_269_8(world):  # AC-269.8
    stopped_with_correction(world)
    r = answer(world, "approve", question="C7")
    assert r.rc == 1 and "C7" in r.out + r.err and "usage:" not in r.err
    assert [e["status"] for e in ledger()] == ["pending"]
