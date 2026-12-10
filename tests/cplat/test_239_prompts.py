"""Spec 239 acceptance tests: the build, ship and reviewer prompts carry the unattended `--defer` path and the DEFERRED lines
(AC-239.1, AC-239.2, AC-239.3, AC-239.5).

Structure, not sentences (docs/rules/README.md): what each prompt points to and the markers the build and the reviewer exchange.
Behaviour of the commands is tested in test_239_defer.py and test_239_deferred_cmd.py; the eval gate judges the prose.
"""
import core
from structure import points_to

BUILD = "plugins/component/commands/build.md"
APPROVAL = "plugins/component/references/build-test-approval.md"
TIGHTEN = "plugins/component/references/build-tighten.md"
SHIP = "plugins/component/commands/ship.md"
REVIEWER = "plugins/svc/agents/reviewer.md"


def read(rel):
    return (core.PLATFORM_ROOT / rel).read_text()


def test_the_approval_reference_holds_the_unattended_defer_steps_ac_239_1():  # AC-239.1
    text = read(APPROVAL)
    assert "--defer" in text and "--approve" in text and "approved_test_diffs" in text
    assert points_to(APPROVAL, "cplat spec test-diff")


def steps_after(rel, needle, count=4):
    """The lines of the step that first names `needle` and the lines right after it (the step's own text)."""
    lines = read(rel).splitlines()
    for i, ln in enumerate(lines):
        if needle in ln:
            return "\n".join(lines[i:i + count])
    return ""


def test_the_approval_reference_sends_a_refusal_to_an_escalation_with_the_printed_line_ac_239_3():  # AC-239.3
    assert points_to(APPROVAL, "cplat component ship")
    step = steps_after(APPROVAL, "--defer")
    # the refused `--defer` step leads to `ship escalate` of cause decision, with the line `--defer` printed (`escalate:`)
    assert "escalate:" in step and "decision" in step, step
    escalation = [ln for ln in read(APPROVAL).splitlines() if "ship escalate" in ln or "escalate:" in ln]
    assert escalation and any("decision" in ln or "decision" in steps_after(APPROVAL, ln) for ln in escalation)


def test_the_approval_reference_applies_an_answer_that_names_the_file_ac_239_2():  # AC-239.2
    assert points_to(APPROVAL, "cplat spec test-diff")
    assert points_to(APPROVAL, "cplat component ship") or points_to(APPROVAL, "cplat system ship")
    # one step: a run resumed with an answer that names the file defers that file again (the answer rule)
    steps = [ln for ln in read(APPROVAL).splitlines() if "--defer" in ln and "answer" in ln.lower()]
    assert steps, "a step ties --defer to the answer of the resumed run"
    assert any("file" in ln.lower() for ln in steps)


def test_the_other_prompts_send_a_changed_line_to_the_approval_reference_ac_239_1():  # AC-239.1
    for rel in (BUILD, TIGHTEN, SHIP):
        assert points_to(rel, "plugins/component/references/build-test-approval.md"), rel


def test_the_build_gives_the_reviewer_the_deferred_lines_and_restores_on_looser_ac_239_5():  # AC-239.5
    assert points_to(BUILD, "cplat spec deferred")
    text = read(BUILD)
    assert "--reviewer" in text and "restore" in text and "DEFERRED LOOSER" in text and "--finding" in text
    # the step after `restore`: commit it and escalate with cause decision, naming the file and the finding
    step = steps_after(BUILD, "--finding '<finding>'", 4)
    assert "escalate" in step and "decision" in step and "file" in step and "finding" in step, step


def test_the_reviewer_flags_a_looser_deferred_change_and_lists_the_rest_ac_239_5():  # AC-239.5
    text = read(REVIEWER)
    assert "DEFERRED LOOSER" in text and "NOT MET" in text
    assert "DEFERRED" in text.replace("DEFERRED LOOSER", "")
    assert "Deferred test approvals" in text and "verification.md" in text
