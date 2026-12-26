"""Spec 269 acceptance tests: the person approves (AC-269.8) or rejects (AC-269.9) a pending correction with
`cplat spec corrections approve|reject <spec> C<n>`.

Seams: `spec.main(["corrections", "approve"|"reject", ...])` on the world of spec 239 (support_239.py / support_269.py); the ledger
`<runs state dir>/spec-corrections.json`, the approvals file, the built spec's Changelog, the plan, the ship state and `origin`.
The answer of `cplat dispatch answer` is in test_269_dispatch.py. Contract: design.md.
"""
import json
import re

import cplat
import spec_approved
from support_269 import (APPROVED_LINE, CORRECTED, CRITERION_OLD, FILE, NEWER_SPEC, OLD, OTHER_SPEC, REASON, SPEC, add_main_specs, changelog,
                         correct, corrected_world, edit_spec, git, ledger, plan_tasks, review, subjects, world)  # noqa: F401  (fixture)
from support_239 import BRANCH, OTHER

OTHER_OLD = "# AC-007.2\ndef test_other():\n    assert 1\n"
OTHER_NEW = "# AC-007.2\ndef test_other():\n    assert 2\n"
WHY_NOT = "the test is right, the code is wrong"


def two_corrections(world):
    """C1 is the correction of FILE, C2 the one of OTHER; the person is present."""
    corrected_world(world)
    world.unattended()
    assert review(world, "wrong", "existing", file=OTHER, finding="AC-007.2: the older test expects 1")[0] == 0
    world.write(OTHER_NEW, OTHER)
    world.commit_push("test(007): the other value")
    rc, out, err = correct(world, OTHER, kind="existing", task="t3")
    assert rc == 0, out + err
    world.attended()
    return world


def criterion_world(world):
    add_main_specs(world, 8, 9)
    edit_spec(world, OTHER_SPEC, "then an email is sent.", "then an SMS is sent.")
    rc, out, err = world.cplat("corrections", "add", OTHER_SPEC, "--follows", NEWER_SPEC, "--reason", REASON, "--task", "t1")
    assert rc == 0, out + err
    return world


def build_state(capsys, root):
    capsys.readouterr()
    assert cplat.main(["component", "build", "state", SPEC, "--json", "--repo", str(root)]) == 0
    return json.loads(capsys.readouterr().out)


# ---------------- AC-269.8: approve ----------------

def test_approving_a_test_records_its_content_as_approved_by_the_user_ac_269_8(world):  # AC-269.8
    corrected_world(world)
    rc, out, err = world.cplat("corrections", "approve", SPEC, "C1")
    assert rc == 0, out + err
    assert out.splitlines() == ["C1: approved"]
    assert [e["status"] for e in ledger()] == ["approved"]
    assert re.search(rf"- \d{{4}}-\d{{2}}-\d{{2}} correction C1 approved by the user: {re.escape(FILE)} \(sha256 [0-9a-f]{{64}}\)", changelog(world))
    assert subjects(world)[0] == "docs(spec): approve correction C1 of 007"
    assert "Signed-off-by:" in git(world.root, "log", "-1", "--format=%B")
    rc, out, _ = world.test_diff()
    assert rc == 0 and f"{FILE}: approved by the user: correction C1" in out.splitlines()


def test_approving_a_criterion_change_adds_the_changed_specs_changelog_line_ac_269_8(world):  # AC-269.8
    criterion_world(world)
    rc, out, err = world.cplat("corrections", "approve", SPEC, "C1")
    assert rc == 0 and out.splitlines() == ["C1: approved"], out + err
    assert re.search(APPROVED_LINE.pattern.replace("{follows}", NEWER_SPEC).replace("{built}", SPEC), changelog(world, OTHER_SPEC))
    assert "correction C1 approved by the user" in changelog(world)
    base = git(world.root, "merge-base", "HEAD", "origin/main")
    assert spec_approved.criteria_changes(world.root, base) == []          # the PR gate passes it
    assert [e["status"] for e in ledger()] == ["approved"]


def test_an_approved_item_is_no_longer_pending_and_cannot_be_settled_twice_ac_269_8(world):  # AC-269.8
    corrected_world(world)
    assert world.cplat("corrections", "approve", SPEC, "C1")[0] == 0
    rc, out, err = world.cplat("corrections", "approve", SPEC, "C1")
    assert rc == 1 and "C1" in out + err
    rc, out, err = world.cplat("corrections", "approve", SPEC, "C9")
    assert rc == 1 and "C9" in out + err


def test_only_the_person_approves_ac_269_8(world, monkeypatch):  # AC-269.8
    corrected_world(world)
    before = git(world.root, "rev-parse", "HEAD")
    for how in ("headless", "unit", "system"):
        world.attended()
        if how == "system":
            monkeypatch.setenv("CPLAT_SYSTEM_DIR", str(world.tmp / "system"))
        else:
            world.unattended("CPLAT_HEADLESS" if how == "headless" else "CPLAT_UNIT")
        rc, out, err = world.cplat("corrections", "approve", SPEC, "C1")
        assert rc == 1 and "only the person approves spec changes" in out + err, how
    monkeypatch.delenv("CPLAT_SYSTEM_DIR")
    assert git(world.root, "rev-parse", "HEAD") == before
    assert [e["status"] for e in ledger()] == ["pending"]
    world.unattended()
    rc, out, err = world.cplat("corrections", "reject", SPEC, "C1", "--reason", WHY_NOT)
    assert rc == 1 and "only the person approves spec changes" in out + err
    assert [e["status"] for e in ledger()] == ["pending"]


def test_the_item_can_be_settled_from_the_other_checkout_only_on_its_branch_ac_269_8(world):  # AC-269.8
    corrected_world(world)
    git(world.root, "checkout", "-q", "-b", "somewhere-else")
    from support_269 import write_ledger
    write_ledger([dict(e, worktree="/nonexistent") for e in ledger()])
    rc, out, err = world.cplat("corrections", "approve", SPEC, "C1")
    assert rc == 1 and BRANCH in out + err and [e["status"] for e in ledger()] == ["pending"]


# ---------------- AC-269.9: reject ----------------

def test_rejecting_a_test_puts_the_frozen_content_back_and_reopens_the_task_ac_269_9(world):  # AC-269.9
    corrected_world(world)
    assert world.cplat("task-done", SPEC, "t2")[0] == 0
    rc, out, err = world.cplat("corrections", "reject", SPEC, "C1", "--reason", WHY_NOT)
    assert rc == 0, out + err
    assert re.fullmatch(rf"C1: rejected; {re.escape(FILE)} is back to its approved content in [0-9a-f]{{7}}; task t2 is built again",
                        out.strip()), out
    assert (world.root / FILE).read_text() == OLD
    assert world.origin_file(BRANCH) == OLD                                  # pushed to the PR branch
    assert subjects(world)[0] == f"test(007): reject correction C1 of {FILE}"
    assert not plan_tasks(world)["t2"].get("done")
    assert [(e["status"], e["settle_reason"]) for e in ledger()] == [("rejected", WHY_NOT)]
    assert FILE not in world.approvals().get(world.red, {})
    assert re.search(rf"correction C1 rejected by the user: {re.escape(WHY_NOT)}", changelog(world))
    assert world.test_diff()[0] == 0                                         # the frozen content again


def test_a_rejection_sends_the_build_back_with_the_persons_reason_ac_269_9(world, capsys):  # AC-269.9
    corrected_world(world)
    world.ship_state()
    assert world.cplat("corrections", "reject", SPEC, "C1", "--reason", WHY_NOT)[0] == 0
    st = json.loads((world.root / ".git" / "cplat-ship.json").read_text())
    assert st["phase"] == "build"
    assert st["corrections_rebuild"]["tasks"] == [{"task": "t2", "cid": "C1", "file": FILE, "reason": WHY_NOT}]
    assert build_state(capsys, world.root)["rebuilds"] == [{"task": "t2", "cid": "C1", "file": FILE, "reason": WHY_NOT}]


def test_a_reject_needs_a_reason_ac_269_9(world):  # AC-269.9
    corrected_world(world)
    assert world.cplat("corrections", "reject", SPEC, "C1")[0] == 2
    assert [e["status"] for e in ledger()] == ["pending"]


def test_approved_items_stay_approved_when_another_is_rejected_ac_269_9(world):  # AC-269.9
    two_corrections(world)
    assert world.cplat("corrections", "approve", SPEC, "C2")[0] == 0
    assert world.cplat("corrections", "reject", SPEC, "C1", "--reason", WHY_NOT)[0] == 0
    assert {e["id"]: e["status"] for e in ledger()} == {"C1": "rejected", "C2": "approved"}
    assert (world.root / OTHER).read_text() == OTHER_NEW
    assert (world.root / FILE).read_text() == OLD
    rc, out, _ = world.test_diff()
    assert f"{OTHER}: approved by the user: correction C2" in out.splitlines()


def test_a_second_correction_of_a_rejected_file_is_refused_and_escalates_ac_269_9(world):  # AC-269.9
    corrected_world(world)
    assert world.cplat("corrections", "reject", SPEC, "C1", "--reason", WHY_NOT)[0] == 0
    world.unattended()
    assert review(world, "wrong", "design")[0] == 0
    world.write(CORRECTED)
    rc, out, _ = correct(world)
    lines = out.splitlines()
    assert rc == 1
    assert lines[0] == f"{FILE}: correction C1 of this file was rejected ({WHY_NOT}); no second correction is recorded"
    assert lines[1].startswith(f"  escalate: cplat component ship escalate '{FILE}: the rebuild after the rejected correction C1 cannot pass' "
                               "--cause decision --question ")
    assert [e["status"] for e in ledger()] == ["rejected"]


def test_rejecting_a_criterion_change_puts_the_approved_text_back_ac_269_9(world):  # AC-269.9
    criterion_world(world)
    assert world.cplat("task-done", SPEC, "t1")[0] == 0
    rc, out, err = world.cplat("corrections", "reject", SPEC, "C1", "--reason", WHY_NOT)
    assert rc == 0, out + err
    text = (world.root / "docs" / "specs" / OTHER_SPEC / "spec.md").read_text()
    assert CRITERION_OLD in text and "an SMS is sent" not in text
    base = git(world.root, "merge-base", "HEAD", "origin/main")
    assert spec_approved.criteria_changes(world.root, base) == []
    assert not plan_tasks(world)["t1"].get("done")
    assert [e["status"] for e in ledger()] == ["rejected"]
    assert "an SMS is sent" not in git(world.bare, "show", f"{BRANCH}:docs/specs/{OTHER_SPEC}/spec.md")
