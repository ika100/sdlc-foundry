"""Spec 269 acceptance tests: the check at the end of a task (AC-269.3, AC-269.4), the PR gate that passes recorded items (AC-269.6), and
what stays as it was (AC-269.11, guard).

Seams: `cplat spec task-done <spec> <task>`, `cplat spec corrections add <spec> --follows X --reason R`, `cplat component ship pr`
(`ship.main`) and `spec_approved.criteria_changes`, on the world of spec 239 (support_239.py / support_269.py) with specs 008 and 009
approved on `main` and spec 007 being built. The fake `gh` answers `pr view --json state` from `world.set_pr`. Contract: design.md.
"""
import re
import subprocess

import pytest

import core
import ship
import spec_approved
from support_269 import (CRITERION_NEW, CRITERION_OLD, FILE, NEWER_SPEC, OTHER_SPEC, REASON, SPEC, add_main_specs, changelog, edit_spec,
                         git, plan_tasks, world)  # noqa: F401  (fixture)

BODY = "## Summary\n\nPrice alerts.\n"
GATE = "the branch changed approved criteria without a new approval:"


def moved(world, *, replaces=False):
    """Specs 008 and 009 are approved on `main`; the build then changes AC-008.1 of spec 008."""
    add_main_specs(world, 8, 9, replaces=replaces)
    edit_spec(world, OTHER_SPEC, "then an email is sent.", "then an SMS is sent.")
    return world


def base(world) -> str:
    return git(world.root, "merge-base", "HEAD", "origin/main")


def task_done(world, task="t1"):
    return world.cplat("task-done", SPEC, task)


def record(world, follows=NEWER_SPEC, reason=REASON, spec_id=OTHER_SPEC, task="t1"):
    return world.cplat("corrections", "add", spec_id, "--follows", follows, "--reason", reason, "--task", task)


# ---------------- AC-269.3: a criterion change that follows another spec ----------------

def test_an_unrecorded_change_is_reported_at_once_and_the_task_is_not_done_ac_269_3(world):  # AC-269.3
    moved(world)
    rc, out, err = task_done(world)
    assert rc == 1, out + err
    text = out + err
    (line,) = [ln for ln in text.splitlines() if ln.startswith(f"docs/specs/{OTHER_SPEC}/spec.md: the approved criteria of {OTHER_SPEC} changed")]
    assert "changed AC-008.1" in line
    assert f"cplat spec corrections add 008 --follows <spec|PR> --reason '<why>'" in text
    assert not plan_tasks(world)["t1"].get("done")


def test_a_recorded_change_prints_the_pending_line_and_the_build_goes_on_ac_269_3(world):  # AC-269.3
    moved(world)
    rc, out, err = record(world)
    assert rc == 0, out + err
    assert out.splitlines() == [f"C1: {OTHER_SPEC}: criteria change follows {NEWER_SPEC} recorded (AC-008.1)"]
    rc, out, err = task_done(world)
    assert rc == 0, out + err
    assert f"{OTHER_SPEC}: criteria change follows {NEWER_SPEC}: pending the person's approval before the merge" in out.splitlines()
    assert f"{SPEC}: t1 done" in out.splitlines()
    assert plan_tasks(world)["t1"].get("done") is True


def test_a_change_after_the_record_is_reported_again_ac_269_3(world):  # AC-269.3
    moved(world)
    assert record(world)[0] == 0
    edit_spec(world, OTHER_SPEC, "then an SMS is sent.", "then a push message is sent.")
    rc, out, err = task_done(world)
    assert rc == 1 and f"the approved criteria of {OTHER_SPEC} changed" in out + err


def test_a_struck_criterion_that_names_no_replaces_marker_is_a_change_ac_269_3(world):  # AC-269.3
    add_main_specs(world, 8, 9)
    edit_spec(world, OTHER_SPEC, CRITERION_OLD,
              "- ~~**AC-008.1**~~ superseded by AC-009.1 on 2026-12-23: Given a rule, when the price crosses it, then an email is sent.")
    rc, out, err = task_done(world)
    assert rc == 1 and "removed AC-008.1" in out + err
    assert record(world)[0] == 0
    assert task_done(world)[0] == 0


def test_follows_names_a_spec_on_main_or_a_merged_pr_ac_269_3(world):  # AC-269.3
    moved(world)
    for follows, message in (("012-not-there", "012-not-there: not an approved spec on main"),
                             ("#12", "#12: pull request is not merged")):
        world.set_pr("OPEN")
        rc, out, err = record(world, follows=follows)
        assert rc == 1 and message in out + err, out + err
    rc, out, err = world.cplat("corrections", SPEC)                      # nothing was recorded
    assert "no spec corrections" in out
    world.set_pr("MERGED")
    assert record(world, follows="#12")[0] == 0


def test_a_spec_that_is_only_a_draft_on_main_is_not_followed_ac_269_3(world):  # AC-269.3
    from support_269 import main_moves, other_spec_text
    main_moves(world, {"docs/specs/009-newer-rules/spec.md": other_spec_text(9, "draft")})
    add_main_specs(world, 8)
    edit_spec(world, OTHER_SPEC, "then an email is sent.", "then an SMS is sent.")
    rc, out, err = record(world)
    assert rc == 1 and f"{NEWER_SPEC}: not an approved spec on main" in out + err


def test_a_spec_without_a_criteria_change_is_not_recorded_ac_269_3(world):  # AC-269.3
    add_main_specs(world, 8, 9)
    rc, out, err = record(world)
    assert rc == 1 and f"{OTHER_SPEC}: its approved criteria did not change on this branch" in out + err


def test_add_needs_follows_and_a_reason_ac_269_3(world):  # AC-269.3
    moved(world)
    assert world.cplat("corrections", "add", OTHER_SPEC, "--reason", REASON)[0] == 2
    assert world.cplat("corrections", "add", OTHER_SPEC, "--follows", NEWER_SPEC)[0] == 2
    assert "no spec corrections" in world.cplat("corrections", SPEC)[1]              # neither call recorded anything
    assert record(world)[0] == 0


# ---------------- AC-269.4: a change to what this spec delivers stops the build ----------------

def own_change(world):
    edit_spec(world, SPEC, "then it is called.", "then it is queued.", msg="feat(alerts): queue the webhook\n\nthe hook must not block the request")


def test_a_change_to_the_specs_own_criteria_stops_the_build_with_one_question_ac_269_4(world):  # AC-269.4
    add_main_specs(world, 9)
    own_change(world)
    rc, out, err = task_done(world)
    assert rc == 4, out + err
    lines = out.splitlines()
    (reason,) = [ln for ln in lines if ln.startswith("ESCALATE: ")]
    assert f"the build changed the approved criteria of {SPEC} itself (AC-007.2)" in reason
    (question,) = [ln for ln in lines if ln.startswith("QUESTION: ")]
    for needle in ("AC-007.2", "it is called", "it is queued", "the hook must not block the request", "(suggested: "):
        assert needle in question, needle
    assert not plan_tasks(world)["t1"].get("done")


def test_in_a_ship_the_stop_escalates_with_cause_decision_and_records_no_correction_ac_269_4(world):  # AC-269.4
    add_main_specs(world, 9)
    ship.start(world.root, "7", True)
    own_change(world)
    rc, out, err = task_done(world)
    assert rc == 4, out + err
    (line,) = [ln for ln in out.splitlines() if ln.startswith("ESCALATED (cause decision): ")]
    assert "AC-007.2" in line
    st = ship.load_state(world.root)
    assert st["escalated"]["cause"] == "decision" and len(st["questions"]) == 1
    assert "AC-007.2" in st["questions"][0]["text"]
    assert "no spec corrections" in world.cplat("corrections", SPEC)[1]
    assert not plan_tasks(world)["t1"].get("done")


def test_a_correction_cannot_be_recorded_for_the_spec_being_built_ac_269_4(world):  # AC-269.4
    add_main_specs(world, 9)
    own_change(world)
    rc, out, err = record(world, spec_id=SPEC)
    assert rc == 1
    assert f"{SPEC}: a change to the criteria of the spec being built is not a correction: it stops the build" in out + err
    assert "no spec corrections" in world.cplat("corrections", SPEC)[1]


# ---------------- AC-269.6: the PR opens when every changed criterion is a recorded item ----------------

@pytest.fixture()
def pr_world(world, monkeypatch):
    ship.start(world.root, "7", True)
    ship.set_phase(world.root, "pr")
    real = ship.run

    def fake_run(cmd, **kw):
        if cmd[:3] == ["devbox", "run", "ci"] or cmd[:2] == ["git", "push"]:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return real(cmd, **kw)
    monkeypatch.setattr(ship, "run", fake_run)
    world.set_pr(None)
    (world.root / ".pr-body.md").write_text(BODY)
    return world


def ship_pr(w):
    return ship.main(["--repo", str(w.root), "pr", "--title", "feat(alerts): price alerts", "--body-file", str(w.root / ".pr-body.md")])


def test_ship_pr_refuses_an_unrecorded_change_with_the_new_hint_ac_269_6(pr_world):  # AC-269.6
    moved(pr_world)
    with pytest.raises(core.PlatformError) as e:
        ship_pr(pr_world)
    msg = str(e.value)
    assert msg.startswith(GATE) and f"docs/specs/{OTHER_SPEC}/spec.md" in msg
    assert "cplat spec corrections add <spec> --follows <spec|PR> --reason '<why>'" in msg
    assert "/component:spec --amend" in msg
    assert not pr_world.gh_creates()


def test_ship_pr_opens_when_the_change_is_a_recorded_item_and_lists_it_ac_269_6(pr_world):  # AC-269.6
    moved(pr_world)
    assert record(pr_world)[0] == 0
    assert ship_pr(pr_world) == 0
    (create,) = pr_world.gh_creates()
    body = next(c["body_file_text"] for c in pr_world.gh_calls() if c["args"][:2] == ["pr", "create"])
    assert "## Spec changes awaiting approval" in body and "C1" in body and "AC-008.1" in body and REASON in body
    assert "an email is sent" in body and "an SMS is sent" in body
    assert create


# ---------------- AC-269.11 (guard): what stays as before ----------------

def test_an_unrecorded_criteria_change_is_still_refused_ac_269_11(world):  # AC-269.11
    moved(world)
    (line,) = spec_approved.criteria_changes(world.root, base(world))
    assert line.startswith(f"docs/specs/{OTHER_SPEC}/spec.md: the approved criteria of {OTHER_SPEC} changed without a new approval")


def test_a_removal_that_a_replaces_marker_named_at_approval_still_passes_ac_269_11(world):  # AC-269.11
    add_main_specs(world, 8, 9, replaces=True)
    edit_spec(world, OTHER_SPEC, CRITERION_OLD,
              "- ~~**AC-008.1**~~ superseded by AC-009.9 on 2026-12-23: Given a rule, when the price crosses it, then an email is sent.")
    assert spec_approved.criteria_changes(world.root, base(world)) == []


def test_approve_is_still_refused_in_an_unattended_session_ac_269_11(world):  # AC-269.11
    world.unattended()
    world.write((world.root / FILE).read_text() + "\n# note\n")
    rc, out, err = world.test_diff("--approve", FILE, "--reason", "my own approval")
    assert rc != 0 and world.approvals() == {}


def test_a_deferred_approval_neither_blocks_nor_joins_the_approval_ac_269_11(world):  # AC-269.11
    from support_239 import KEPT
    world.unattended()
    world.write(KEPT)
    assert world.defer(FILE)[0] == 0
    assert world.test_diff()[0] == 0
    from support_269 import ledger
    assert ledger() == []                                                # a deferred approval is no correction
    assert world.entry()["status"] == "pending" and not re.search("correction C", changelog(world))
