"""#1501: a sentence with no new target is answered from the state, an offered next step is not a request, and no
order to take suggested answers approves a spec.

Structure only, no sentence pins: the rule is registered as an experience of #1501 in both spec prompts and sits in
their new-spec section before `cplat spec new`, so it applies before a spec branch exists; approval stays the hard rule
`user-decides-approval`, recorded as an intentional prose rule (no tool can tell a suggested answer from the person's
words, so the register must not claim an enforcement); the gitops-app CLAUDE.md, which the coordinator loads, carries a
section of its own on the sentence's scope."""
from pathlib import Path

import pytest
import yaml

from structure import headings

ROOT = Path(__file__).resolve().parents[2]
SPEC_PROMPTS = ["plugins/system/commands/spec.md", "plugins/component/commands/spec.md"]


def _register(rel: str) -> list[dict]:
    return yaml.safe_load((ROOT / "docs" / "rules" / rel).with_suffix(".yml").read_text())["rules"]


def _new_spec_section(text: str) -> str:
    start = text.index("## B.")
    return text[start:text.index("\n## ", start + 1)]


@pytest.mark.parametrize("rel", SPEC_PROMPTS)
def test_the_offer_rule_is_an_experience_of_1501_in_the_new_spec_section(rel):
    text = (ROOT / rel).read_text()
    entries = [r for r in _register(rel) if "#1501" in str(r.get("source", ""))]
    assert len(entries) == 1 and entries[0]["class"] == "experience"
    at = text.index(entries[0]["text"])
    assert at < text.index("`cplat spec new")   # before a spec branch exists
    if rel.startswith("plugins/system"):
        assert entries[0]["text"] in _new_spec_section(text)
    else:   # the component prompt routes a new spec in its pre-flight, before B
        assert at < text.index("## B.")


@pytest.mark.parametrize("rel", SPEC_PROMPTS)
def test_approval_stays_a_hard_prose_rule_no_tool_claims_to_enforce(rel):
    hard = [r for r in _register(rel) if r.get("hard") == "user-decides-approval"]
    assert len(hard) == 1 and hard[0]["text"] in (ROOT / rel).read_text()
    register = yaml.safe_load((ROOT / "docs" / "rules" / "register.yml").read_text())
    entry = register["hard"]["user-decides-approval"]
    assert "intentional_prose_rule" in entry and "enforced_by" not in entry


def test_the_gitops_claude_md_has_a_scope_section_under_the_agents_section():
    rel = "templates/gitops-app/CLAUDE.md.jinja"
    found = headings(rel)
    scope = [h for h in found if "sentence" in h.lower()]
    assert len(scope) == 1
    assert found.index("Spec first") < found.index(scope[0]) < found.index("Where your additions go")
