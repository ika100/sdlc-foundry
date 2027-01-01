"""Spec 299 acceptance tests: the prompts around the retired explore commands (AC-299.3, the prompt half of AC-299.4, AC-299.7).

Structure first: which names a prompt carries, the headings of the format; the few wording pins carry `# interface:`. The prompts
are read at test run time, so a missing file fails the test that needs it."""
import re

import pytest

import spec
from support_183 import SPEC_TEXT, add_spec, fake_gh, world as make_world
from system_fixtures import ROOT

PM = "plugins/svc/agents/product-manager.md"
ARCHITECT = "plugins/svc/agents/architect.md"
SPEC_COMMANDS = ("plugins/component/commands/spec.md", "plugins/system/commands/spec.md")
SPEC_REF = "plugins/svc/skills/spec-format/references/spec.md"
DESIGN_REF = "plugins/svc/skills/spec-format/references/design.md"
TRIAGE = "plugins/issue/commands/triage.md"
TOMBSTONES = ("plugins/component/commands/explore.md", "plugins/system/commands/explore.md")
RETIRED = re.compile(r"/(component|system):explore|explore first|DECIDED:|--explored|cplat explore|spec discard")


def text(rel):
    return (ROOT / rel).read_text()


def prompts_with_the_retired_names():
    return sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "plugins").rglob("*.md")
                  if p.relative_to(ROOT).as_posix() not in TOMBSTONES and RETIRED.search(p.read_text()))


@pytest.mark.parametrize("rel", SPEC_COMMANDS)
def test_an_ambiguous_request_is_a_normal_question_with_a_recommended_reading_ac_299_3(rel):  # AC-299.3
    body = text(rel)
    assert "(Recommended)" in body
    # the suggested answer comes first, with alternatives beside it (the question's shape)
    assert "suggested answer first" in body
    assert not RETIRED.search(body)
    assert "explore" not in body.lower()


def test_the_product_manager_names_no_explore_or_decided_block_ac_299_3():  # AC-299.3
    body = text(PM)
    assert not RETIRED.search(body) and "explore" not in body.lower()


def test_the_suggested_answer_is_the_most_likely_reading_with_other_readings_ac_299_3():  # AC-299.3
    body = " ".join(text(PM).split())
    assert "the suggested answer is the most likely reading of the request" in body   # interface: the criterion's words
    assert re.search(r"with (one or two|1-2) other readings as alternatives", body)
    # the question carries a suggested answer, so the prompt that asks it keeps "(Recommended)" first
    assert re.search(r"(?i)suggested answer first", text(SPEC_COMMANDS[0]))


def test_the_spec_format_names_no_decided_block_and_no_explore_mark_ac_299_3():  # AC-299.3
    body = text(SPEC_REF)
    assert "DECIDED:" not in body and not re.search(r"(?m)^explored:", body)


def test_no_prompt_outside_the_two_tombstones_names_a_retired_part_ac_299_3():  # AC-299.3
    assert prompts_with_the_retired_names() == []


def test_the_triage_prompt_names_no_explore_command_and_keeps_the_issue_in_the_queue_ac_299_4():  # AC-299.4
    body = text(TRIAGE)
    assert "needs-exploring" in body or "needs exploring" in body
    assert not RETIRED.search(body) and "explore" not in body.lower()


# ---------------- AC-299.7 (guard): the notes for the architect stay ----------------

NOTES = SPEC_TEXT.replace(
    "## Non-goals", "## Assumptions\n\n- **A1** The export is CSV. (affects AC-001.1) (decided in explore)\n\n"
    "## Notes for the architect\n\n- Use a streaming writer.\n- **AC-001.9** Given a hint, when read, then it is no criterion.\n\n"
    "## Non-goals")


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)
    r = make_world(tmp_path, main_specs=("175-base",))
    fake_gh(tmp_path, monkeypatch, prs={})
    return r


def test_check_accepts_notes_and_a_decided_in_explore_assumption_ac_299_7(repo, capsys):  # AC-299.7 (guard)
    add_spec(repo, "901-notes", NOTES.format(name="901-notes", num="901", title="Notes"))
    capsys.readouterr()
    rc = spec.main(["--repo", str(repo), "check", "901-notes"])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err


def test_notes_are_no_criteria_and_a_changed_note_keeps_the_hash_ac_299_7(repo):  # AC-299.7 (guard)
    d = add_spec(repo, "901-notes", NOTES.format(name="901-notes", num="901", title="Notes"))
    before = spec.read(d)
    assert before.active_acs() == ["AC-901.1"]
    assert "notes for the architect" in spec.sections(before.body)
    (d / "spec.md").write_text((d / "spec.md").read_text().replace("Use a streaming writer.", "Use a buffered writer, then flush."))
    after = spec.read(d)
    assert after.active_acs() == ["AC-901.1"] and after.ac_hash() == before.ac_hash()


def test_the_format_and_the_architect_keep_notes_and_departures_ac_299_7():  # AC-299.7 (guard)
    assert "## Notes for the architect" in text(SPEC_REF)      # interface: the section heading of the format
    assert "Notes for the architect" in text(ARCHITECT)
    assert "Departs from note" in text(ARCHITECT) and "Departs from note" in text(DESIGN_REF)
