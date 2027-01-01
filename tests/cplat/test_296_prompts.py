"""Spec 296 acceptance tests: a coder that judges a frozen test wrong leaves it unchanged and reports one line per file,
`frozen test: <file>:<ranges>: <reason>` (AC-296.7); the build quotes those lines in an escalation of the task and hands a person's
rejection to the task's next coder (AC-296.5).

Structure, not sentences (docs/rules/README.md): the markers the coder, the build and the person exchange. The eval gate judges the prose.
"""
import pytest

import core

CODERS = [f"plugins/{name}/agents/coder.md" for name in ("svc", "svc-java", "svc-go", "svc-ts", "svc-dotnet", "web")]
APPROVAL = "plugins/component/references/build-test-approval.md"
REPORT_LINE = "frozen test: <file>:<ranges>: <reason>"


def read(rel):
    return (core.PLATFORM_ROOT / rel).read_text()


@pytest.mark.parametrize("rel", CODERS)
def test_a_coder_reports_a_frozen_test_it_judges_wrong_in_one_line_per_file_ac_296_7(rel):  # AC-296.7
    text = read(rel)
    assert REPORT_LINE in text, rel
    assert "report a needed test change once as an open question" not in text, rel  # interface: the old instruction the criterion replaces
    assert "Never edit, skip or weaken them" in text, rel                # the hard rule stays word for word (register R3)


def test_an_escalation_of_the_task_names_the_coders_lines_ac_296_7():  # AC-296.7
    text = read(APPROVAL)
    assert "frozen test:" in text
    lines = [ln for ln in text.splitlines() if "frozen test:" in ln]
    told = [ln for ln in lines if "escalat" in ln or "question" in ln]
    # an escalation of the task is told to quote the file, the ranges and the reason of those lines
    assert any(all(word in ln for word in ("file", "ranges", "reason")) for ln in told), lines


def test_the_approval_reference_knows_the_persons_answer_and_rejection_ac_296_5():  # AC-296.5
    text = read(APPROVAL)
    assert "rejected by the person" in text  # interface: the --defer line the build reads to hand the reason on
    assert "reject:" in text
    handover = [ln for ln in text.splitlines() if "rejected by the person" in ln or "reject:" in ln]  # interface: the --defer line the build reads
    assert any("coder" in ln and "<reason>" in ln for ln in handover), handover   # the reason goes to the task's next coder


def test_the_approval_reference_names_the_third_way_to_approve_ac_296_3():  # AC-296.3
    first = next(ln for ln in read(APPROVAL).splitlines() if ln.startswith("**Hard rule:**"))
    assert "--approve" in first and "answering a correction" in first and "frozen-test question" in first
