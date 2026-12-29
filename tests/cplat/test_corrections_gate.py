"""Spec 269 t5: the end-of-task criteria check and the recorded-item filter of `spec_approved.criteria_changes` (direct calls)."""
import corrections
import corrections_gate
import red_scope
import ship
import spec as specmod
import spec_approved
from support_269 import NEWER_SPEC, OTHER_SPEC, REASON, SPEC, add_main_specs, edit_spec, git, ledger, world  # noqa: F401  (fixture)


def moved(world):
    add_main_specs(world, 8, 9)
    edit_spec(world, OTHER_SPEC, "then an email is sent.", "then an SMS is sent.")


def base(world) -> str:
    return git(world.root, "merge-base", "HEAD", "origin/main")


def record(world):
    root = world.root
    return corrections.record_criterion(root, specmod.find(root, SPEC), specmod.find(root, OTHER_SPEC), NEWER_SPEC, REASON, "t1")


def own_change(world):
    edit_spec(world, SPEC, "then it is called.", "then it is queued.", msg="feat: queue\n\nthe hook must not block")


def test_unrecorded_change_is_refused_with_the_fix_line(world):
    moved(world)
    code, lines = corrections_gate.end_of_task(world.root, SPEC, "t1")
    assert code == 1
    assert lines[0].startswith(f"docs/specs/{OTHER_SPEC}/spec.md: the approved criteria of {OTHER_SPEC} changed")
    assert lines[1] == "  fix: cplat spec corrections add 008 --follows <spec|PR> --reason '<why>' --task t1"


def test_recorded_change_passes_with_a_pending_line(world):
    moved(world)
    record(world)
    assert spec_approved.criteria_changes(world.root, base(world)) == []
    code, lines = corrections_gate.end_of_task(world.root, SPEC, "t1")
    assert code == 0
    assert lines == [f"{OTHER_SPEC}: criteria change follows {NEWER_SPEC}: pending the person's approval before the merge"]


def test_a_further_edit_is_reported_again(world):
    moved(world)
    record(world)
    edit_spec(world, OTHER_SPEC, "then an SMS is sent.", "then a push message is sent.")
    assert len(spec_approved.criteria_changes(world.root, base(world))) == 1
    assert corrections_gate.end_of_task(world.root, SPEC, "t1")[0] == 1


def test_explicit_recorded_argument_wins(world):
    moved(world)
    now = red_scope.criteria(specmod.find(world.root, OTHER_SPEC).body)
    assert spec_approved.criteria_changes(world.root, base(world), recorded={OTHER_SPEC: {"AC-008.1": now["AC-008.1"]}}) == []
    assert len(spec_approved.criteria_changes(world.root, base(world), recorded={})) == 1


def test_own_change_stops_outside_a_ship(world):
    add_main_specs(world, 9)
    own_change(world)
    code, lines = corrections_gate.end_of_task(world.root, SPEC, "t1")
    assert code == 4
    assert lines[0].startswith("ESCALATE: ") and f"the build changed the approved criteria of {SPEC} itself (AC-007.2)" in lines[0]
    assert lines[1].startswith("QUESTION: ") and "the hook must not block" in lines[1] and "(suggested: " in lines[1]
    assert "it is called" in lines[1] and "it is queued" in lines[1]
    assert ledger() == []


def test_own_change_in_a_ship_escalates_with_cause_decision(world):
    add_main_specs(world, 9)
    ship.start(world.root, "7", True)
    own_change(world)
    code, lines = corrections_gate.end_of_task(world.root, SPEC, "t1")
    assert code == 4 and len(lines) == 1 and lines[0].startswith("ESCALATED (cause decision): ") and "AC-007.2" in lines[0]
    st = ship.load_state(world.root)
    assert st["cause"] == "decision" and len(st["questions"]) == 1
    assert ledger() == []


def test_no_change_means_nothing_to_report(world):
    add_main_specs(world, 8, 9)
    assert corrections_gate.end_of_task(world.root, SPEC, "t1") == (0, [])
