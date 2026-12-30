"""Unit tests of `corrections_settle` (spec 269 t4): approve and reject called directly, on the worlds of support_269."""
import json
import re

import pytest

import buildcmd
import corrections
import corrections_settle as cs
import spec as specmod
import spec_approved
from core import PlatformError
from support_269 import (CORRECTED, CRITERION_OLD, FILE, FINDING, NEWER_SPEC, OLD, OTHER_SPEC, REASON, SPEC, add_main_specs,
                         changelog, edit_spec, git, ledger, plan_tasks, subjects, world)  # noqa: F401  (fixture)
from support_239 import BRANCH

WHY = "the test is right, the code is wrong"


def corrected_world(world):
    """A recorded test correction C1 (the module under test needs no CLI); the person is present."""
    world.unattended()
    world.write(CORRECTED)
    world.commit_push("test(007): correct the expected value")
    corrections.record_test(world.root, world.red, FILE, OLD, CORRECTED.encode(), "design", REASON, None, FINDING, "t2")
    world.attended()
    return world


def criterion_world(world):
    add_main_specs(world, 8, 9)
    edit_spec(world, OTHER_SPEC, "then an email is sent.", "then an SMS is sent.")
    corrections.record_criterion(world.root, specmod.find(world.root, SPEC), specmod.find(world.root, OTHER_SPEC), NEWER_SPEC,
                                 REASON, "t1")
    return world


def test_approve_a_test(world):
    corrected_world(world)
    assert cs.approve(world.root, SPEC, "C1") == ["C1: approved"]
    assert [e["status"] for e in ledger()] == ["approved"]
    assert re.search(rf"correction C1 approved by the user: {re.escape(FILE)} \(sha256 [0-9a-f]{{64}}\)", changelog(world))
    assert subjects(world)[0] == "docs(spec): approve correction C1 of 007"
    assert "Signed-off-by:" in git(world.root, "log", "-1", "--format=%B")
    assert world.approvals()[world.red][FILE]["kind"] == "approved"


def test_approve_a_criterion_change(world):
    criterion_world(world)
    assert cs.approve(world.root, SPEC, "C1") == ["C1: approved"]
    assert f"approved: AC-008.1 follow {NEWER_SPEC} (spec {SPEC})" in changelog(world, OTHER_SPEC)
    assert "correction C1 approved by the user" in changelog(world)
    base = git(world.root, "merge-base", "HEAD", "origin/main")
    assert spec_approved.criteria_changes(world.root, base) == []


def test_reject_a_test_puts_it_back_and_reopens_the_task(world):
    corrected_world(world)
    assert world.cplat("task-done", SPEC, "t2")[0] == 0
    (line,) = cs.reject(world.root, SPEC, "C1", WHY)
    assert re.fullmatch(rf"C1: rejected; {re.escape(FILE)} is back to its approved content in [0-9a-f]{{7}}; task t2 is built again", line)
    assert (world.root / FILE).read_text() == OLD
    assert world.origin_file(BRANCH) == OLD
    assert subjects(world)[0] == f"test(007): reject correction C1 of {FILE}"
    assert not plan_tasks(world)["t2"].get("done")
    assert [(e["status"], e["settle_reason"]) for e in ledger()] == [("rejected", WHY)]
    assert FILE not in world.approvals().get(world.red, {})


def test_reject_a_criterion_change(world):
    criterion_world(world)
    cs.reject(world.root, SPEC, "C1", WHY)
    text = (world.root / "docs" / "specs" / OTHER_SPEC / "spec.md").read_text()
    assert CRITERION_OLD in text and "an SMS is sent" not in text
    base = git(world.root, "merge-base", "HEAD", "origin/main")
    assert spec_approved.criteria_changes(world.root, base) == []


def test_unattended_refuses_and_changes_nothing(world):
    corrected_world(world)
    world.unattended()
    head = git(world.root, "rev-parse", "HEAD")
    for call in (lambda: cs.approve(world.root, SPEC, "C1"), lambda: cs.reject(world.root, SPEC, "C1", WHY)):
        with pytest.raises(PlatformError, match="only the person approves spec changes"):
            call()
    assert git(world.root, "rev-parse", "HEAD") == head and [e["status"] for e in ledger()] == ["pending"]


def test_no_pending_id_and_wrong_branch(world):
    corrected_world(world)
    with pytest.raises(PlatformError, match="C9"):
        cs.approve(world.root, SPEC, "C9")
    cs.approve(world.root, SPEC, "C1")
    with pytest.raises(PlatformError, match="C1"):
        cs.approve(world.root, SPEC, "C1")


def test_ship_state_goes_back_to_build_with_the_rebuild(world):
    corrected_world(world)
    path = world.root / ".git" / "cplat-ship.json"
    path.write_text(json.dumps({"spec": SPEC, "phase": "land", "branch": BRANCH}))
    cs.reject(world.root, SPEC, "C1", WHY)
    st = json.loads(path.read_text())
    assert st["phase"] == "build"
    rebuild = {"task": "t2", "cid": "C1", "file": FILE, "reason": WHY}
    assert st["corrections_rebuild"]["tasks"] == [rebuild]
    assert buildcmd._rebuilds(world.root) == [rebuild]


def test_reopen_only_removes_done_true():
    text = "---\ntasks:\n  - id: t1\n    done: true\n    title: x\n  - {id: t2, done: true}\n  - id: t3\n---\nbody\n"
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        plan = Path(d) / "plan.md"
        plan.write_text(text)
        assert cs._reopen(plan, "t1") and cs._reopen(plan, "t2") and not cs._reopen(plan, "t3")
        assert plan.read_text() == "---\ntasks:\n  - id: t1\n    title: x\n  - {id: t2}\n  - id: t3\n---\nbody\n"
