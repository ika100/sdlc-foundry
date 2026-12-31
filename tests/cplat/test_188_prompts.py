"""Spec 188 acceptance test that outlives the explore commands: the notes section of the spec format (AC-188.5).
The explore commands are retired (spec 299); the prompts are read at test run time, so a missing file fails the test."""
import core

ROOT = core.PLATFORM_ROOT
ARCHITECT = "plugins/svc/agents/architect.md"
SPEC_REF = "plugins/svc/skills/spec-format/references/spec.md"
DESIGN_REF = "plugins/svc/skills/spec-format/references/design.md"


def text(rel):
    return (ROOT / rel).read_text()


def test_the_spec_format_and_the_architect_know_notes_and_departures_ac_188_5():  # AC-188.5
    assert "## Notes for the architect" in text(SPEC_REF)                       # interface: the section heading of the format
    assert "Notes for the architect" in text(ARCHITECT)
    assert "Departs from note" in text(ARCHITECT) and "Departs from note" in text(DESIGN_REF)
