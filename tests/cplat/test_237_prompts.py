"""Spec 237 acceptance tests: the diagnosis agent and its rule in the coordinator prompts (AC-237.1, AC-237.2, AC-237.3), the
`/system:release` command (the prompt side of AC-237.4 and AC-237.6) and the recordable part of the measure (AC-237.8).

By structure, as spec 168 and ADR-103 ask: each prompt of A1 points to `shared:diagnose` and names the trigger words; the agent file is
Sonnet and read-only; the register holds an entry (source `#1264`) per changed prompt that quotes it; `cplat platform rules check`
passes. No sentence is pinned. AC-237.8 is read on the first journey after the release (`cplat platform runs journey measure`); what can
be checked now is that the kill rule is written down where the spec says, as spec 216 did for its measure.
"""
import re

import yaml

import rulescheck
from prompts186_support import ROOT, collapsed, entries, prompt, sourced

A1 = ["plugins/component/commands/release.md", "plugins/component/commands/ship.md", "plugins/system/commands/ship.md",
      "plugins/system/commands/release.md", "plugins/instance/commands/promote.md"]
AGENT = "plugins/shared/agents/diagnose.md"
TRIGGERS = ("RED:", "NO RUN:", "ESCALATED:")
REASON = re.compile(r"\b(because|so that|since)\b\s+\S+\s+\S+\s+\S+")


def agent_parts():
    assert (ROOT / AGENT).is_file(), f"{AGENT} is missing"
    text = (ROOT / AGENT).read_text()
    m =re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    assert m, "the agent file has front matter"
    return yaml.safe_load(m.group(1)), m.group(2)


# ---------------- AC-237.1: the coordinator hands a failed step to the agent ----------------

def test_every_prompt_of_the_list_points_to_the_diagnosis_agent_ac_237_1():  # AC-237.1
    for path in A1:
        assert (ROOT / path).is_file(), f"{path} is missing"
        assert "shared:diagnose" in prompt(path), path


def test_every_prompt_names_the_triggers_of_the_diagnosis_ac_237_1():  # AC-237.1
    for path in A1:
        text = prompt(path)
        for word in TRIGGERS:
            assert word in text, (path, word)


def test_the_agent_exists_on_sonnet_ac_237_1():  # AC-237.1
    front, _ = agent_parts()
    assert front["name"] == "diagnose" and front["model"] == "sonnet"
    assert len(str(front["description"])) < 260


def test_the_system_release_command_exists_and_runs_the_two_verbs_ac_237_4():  # AC-237.4
    path = "plugins/system/commands/release.md"
    assert (ROOT / path).is_file(), f"{path} is missing"
    body = collapsed(prompt(path))
    assert re.search(r"cplat system release(?! wait)\b", body), "the start verb"
    assert "cplat system release wait" in body, "the wait verb"  # interface: the verb name the command relays is its contract (AC-237.6)
    assert re.search(r"^description:", prompt(path), re.M)


def test_the_system_release_command_reacts_to_every_result_of_the_wait_ac_237_6():  # AC-237.6
    assert (ROOT / "plugins/system/commands/release.md").is_file(), "plugins/system/commands/release.md is missing"
    text = prompt("plugins/system/commands/release.md")
    for word in ("DONE:", "STOPPED:", "WAIT:", "TIMEOUT:"):
        assert word in text, word
    assert "cplat next --json" in text


# ---------------- AC-237.2: the reply and the read-only rule ----------------

def test_the_agent_cannot_change_anything_ac_237_2():  # AC-237.2
    front, _ = agent_parts()
    tools = {t.strip() for t in str(front["tools"]).split(",")}
    assert tools and not tools & {"Edit", "Write", "NotebookEdit"}
    assert {"Read", "Grep"} <= tools


def test_the_agent_replies_with_a_verdict_a_fix_and_evidence_in_15_lines_ac_237_2():  # AC-237.2
    _, body = agent_parts()
    for word in ("verdict:", "fix:", "evidence", "real failure", "false alarm", "environment"):
        assert word in body, word
    assert re.search(r"\b15\b[^\n]*\blines?\b|\blines?\b[^\n]*\b15\b", body, re.I), "the 15-line limit"


def test_the_agent_is_told_never_to_rerun_or_file_or_push_ac_237_2():  # AC-237.2
    rules = " ".join(str(e["text"]) for e in entries(AGENT)).lower()
    assert rules, f"{AGENT} has no register entries"
    for word in ("edit", "commit", "push", "tag", "merge", "rerun", "issue"):
        assert re.search(rf"\b{word}\b", rules), word


def test_a_false_alarm_never_passes_a_refused_gate_in_any_prompt_ac_237_2():  # AC-237.2
    for path in A1:
        found = sourced(path, "#1264")
        assert found, f"{path} has no new rule entry of source #1264"
        assert any(re.search(r"\bfalse alarm\b", str(e["text"]), re.I)
                   and re.search(r"\b(person|user)\b", str(e["text"]), re.I)
                   and re.search(r"\b(gate|refused)\b", str(e["text"]), re.I) for e in found), path


# ---------------- AC-237.3: register, rules check, size ----------------

def test_every_changed_prompt_has_a_register_entry_of_source_1264_with_a_reason_ac_237_3():  # AC-237.3
    for path in A1:
        found = sourced(path, "#1264")
        assert found, f"{path} has no register entry of source #1264 that quotes it"
        for e in found:
            assert e["class"] == "experience" and REASON.search(str(e["text"])), (path, e["id"])


def test_the_agent_and_the_new_command_have_register_files_ac_237_3():  # AC-237.3
    assert entries(AGENT), "docs/rules/plugins/shared/agents/diagnose.yml holds the agent's rules"
    assert entries("plugins/system/commands/release.md"), "docs/rules/plugins/system/commands/release.yml holds the command's rules"
    hard = [e for e in entries("plugins/system/commands/release.md") if e.get("class") == "hard"]
    assert any(e.get("hard") == "issue-filing-needs-consent" for e in hard)


def test_the_rule_register_checks_and_the_prompts_stay_within_their_size_ac_237_3():  # AC-237.3
    assert (ROOT / AGENT).is_file() and (ROOT / "plugins/system/commands/release.md").is_file()
    result = rulescheck.check(ROOT)
    assert result.ok, [f"{f.file}:{f.line} {f.kind}" for f in result.failures][:5]


# ---------------- AC-237.8: the kill rule is written down ----------------

def test_the_adr_states_the_kill_rule_of_the_measure_ac_237_8():  # AC-237.8
    found = list((ROOT / "docs" / "adr").glob("*-the-coordinator-diagnoses-in-a-subagent.md"))
    assert len(found) == 1, f"one ADR for the diagnosis subagent, found {found}"
    text = collapsed(found[0].read_text())
    assert "ADR-082" in text and "journey 36" in text and "journey measure" in text
    for number in ("18.4", "24.6"):
        assert number in text, number
    assert found[0].name in (ROOT / "docs" / "adr" / "README.md").read_text()


def test_the_changelog_fragment_names_the_command_the_agent_and_the_measure_ac_237_8():  # AC-237.8
    folder = ROOT / "docs" / "changelog.d"
    found = [f.read_text() for f in folder.glob("237-*.added.md")]
    if not found:        # released: a paragraph of docs/CHANGELOG.md
        found = [e for e in (ROOT / "docs" / "CHANGELOG.md").read_text().split("\n\n") if "cplat system release" in e and "/system:release" in e and "diagnose" in e]
    assert len(found) == 1
    body = collapsed(found[0])
    assert "/system:release" in body and "cplat system release" in body and "diagnose" in body and "measure" in body.lower()


def test_the_journey_doc_maps_the_release_row_to_system_release_ac_237_8():  # AC-237.8
    assert "/system:release" in (ROOT / "docs" / "USER-JOURNEY.md").read_text()
