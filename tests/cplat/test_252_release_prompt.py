"""Spec 252 acceptance tests: `/system:release` never waits for or reruns a background follow-up PR (AC-252.7).

Structure, not wording: the prompt's rule R3 is a register entry (docs/rules/README.md); it must name `cplat pr wait` next to
`cplat component release`, the register text must be quoted in the prompt, and the prompt keeps the `DONE:` result and the
hand-over with `cplat next --json`.
"""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROMPT = ROOT / "plugins" / "system" / "commands" / "release.md"
REGISTER = ROOT / "docs" / "rules" / "plugins" / "system" / "commands" / "release.yml"


def rules() -> dict[str, dict]:
    return {r["id"]: r for r in yaml.safe_load(REGISTER.read_text())["rules"]}


def commands(text: str) -> set[str]:
    return set(re.findall(r"`(cplat [a-z]+ [a-z]+)", text))


def test_rule_r3_names_cplat_pr_wait_as_an_action_the_coordinator_never_takes_ac_252_7():  # AC-252.7
    r3 = rules()["R3"]
    found = commands(r3["text"])
    assert "cplat component release" in found
    assert "cplat pr wait" in found                        # interface: the command a follow-up PR's background waiter runs
    assert r3["class"] == "experience"


def test_the_prompt_quotes_the_register_text_of_r3_ac_252_7():  # AC-252.7
    text = " ".join(PROMPT.read_text().split())
    assert " ".join(rules()["R3"]["text"].split()) in text


def test_the_prompt_still_prints_the_done_result_and_hands_over_with_cplat_next_ac_252_7():  # AC-252.7
    text = PROMPT.read_text()
    assert re.search(r"`DONE:`.*print the result", text)           # interface: the result words of `cplat system release wait`
    assert "`cplat next --json`" in text                            # interface: the hand-over command
    assert re.search(r"hand-over", text)
    # the hand-over is the last rule of the prompt: nothing waits for the follow-up PRs before it
    rules_part = text.split("## Rules", 1)[1]
    assert rules_part.index("shared:diagnose") < rules_part.index("cplat next --json")
