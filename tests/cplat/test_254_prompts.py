"""Spec 254 acceptance tests: the spec and ship prompts (AC-254.1, .3, .9, .10, .11, .12 prompt parts and the ship's `STOPPED:` rule).

Structure, not wording: the options of F and their order, where `cplat spec publish` sits against F, and that the "Approve and ship"
path goes from `cplat spec land <id> --detach` to the ship without a `cplat next` round or a further question. A wording pin carries
`# interface: <reason>`.
"""
import re
from pathlib import Path

from changelog_support import changelog_entry

ROOT = Path(__file__).resolve().parents[2]
SPEC = (ROOT / "plugins" / "component" / "commands" / "spec.md").read_text()
SHIP = (ROOT / "plugins" / "component" / "commands" / "ship.md").read_text()


def section(text: str, heading: str) -> str:
    """The text of `## <heading>…` up to the next `## `."""
    m = re.search(rf"^## {re.escape(heading)}.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, f"no section {heading!r}"
    return m.group(1)


def finish() -> str:
    return section(SPEC, "F. Finish")


def ship_path() -> str:
    """What the prompt says to do after `cplat spec land <id> --detach`: F's text from that command to the end of its paragraph or section."""
    f = finish()
    i = f.find("--detach")
    assert i >= 0, "F does not name `cplat spec land <id> --detach`"
    return f[i:]


def option_order(text: str, labels: list[str]) -> list[int]:
    missing = [label for label in labels if label not in text]
    assert not missing, f"F does not offer the options {missing}"
    return [text.index(label) for label in labels]


# ---------------- AC-254.1, AC-254.10: the options of F ----------------

def test_f_offers_the_four_options_in_order_ac_254_1():  # AC-254.1
    f = finish()
    order = option_order(f, ["Approve and ship (Recommended)", "Approve only", "Change an assumption", "I'll review the file first"])
    assert order == sorted(order)


def test_approve_only_runs_todays_path_in_the_foreground_ac_254_13():  # AC-254.13  (guard)
    a = section(SPEC, "A. approve <id>")
    assert "`cplat spec land <spec_id>`" in a  # interface: the foreground land command stays in A
    assert "cplat spec approve <id>" in a and "docs(spec): approve <spec_id>" in a  # interface: approve command and commit subject
    assert "F's hand-over" in a or "hand-over" in a


def test_the_options_are_offered_once_in_f_for_every_spec_ac_254_10():  # AC-254.10
    assert SPEC.count("Approve and ship (Recommended)") == 1
    q = section(SPEC, "Q. Questions loop")
    assert "Approve and ship" not in q and "Approve only" not in q


def test_a_spec_with_open_questions_is_published_as_today_ac_254_10():  # AC-254.10
    b = section(SPEC, "B. New spec")
    step5 = [ln for ln in b.splitlines() if ln.startswith("5.")][0]
    assert "cplat spec publish <spec_id>" in step5  # interface: the publish command named in step 5
    assert "question" in step5[:step5.index("cplat spec publish")].lower()


# ---------------- AC-254.9: no publish before the approval question ----------------

def test_b_commits_then_asks_f_before_it_publishes_ac_254_9():  # AC-254.9
    b = section(SPEC, "B. New spec")
    step5 = [ln for ln in b.splitlines() if ln.startswith("5.")][0]
    assert "docs(spec): <spec_id> — <title>" in step5 and re.search(r"\bF\b", step5)
    if "cplat spec publish" in step5:                 # a publish in step 5 only for the case that questions were asked (AC-254.10)
        assert "question" in step5[:step5.index("cplat spec publish")].lower()
    else:
        assert "cplat spec publish" in section(SPEC, "Q. Questions loop")


def test_f_publishes_only_for_change_and_review_ac_254_9():  # AC-254.9
    f = finish()
    assert "cplat spec publish <spec_id>" in f  # interface: the publish command named in F
    first_publish = f.index("cplat spec publish")
    assert f.index("Approve and ship (Recommended)") < first_publish
    for_approve = f[f.index("Approve and ship"):first_publish]
    assert "--detach" in for_approve                          # an approval reaches the land before any publish of F


def test_f_publishes_a_draft_that_was_never_published_before_change_or_review_ac_254_9():  # AC-254.9
    f = finish()
    assert re.search(r"never published", f)


# ---------------- AC-254.3, AC-254.11, AC-254.12: Approve and ship goes straight to the ship ----------------

def test_approve_and_ship_lands_with_detach_then_follows_ship_md_at_once_ac_254_3():  # AC-254.3
    path = ship_path()
    # interface: the prompt quotes the cplat command line the coordinator runs
    assert "cplat spec land <id> --detach" in finish() or "cplat spec land <spec_id> --detach" in finish()
    assert "commands/ship.md" in path, "the text after --detach does not send the reader to commands/ship.md"
    before_ship = path[:path.index("commands/ship.md")]
    assert "cplat next" not in before_ship and "AskUserQuestion" not in before_ship


def test_approve_and_ship_asks_no_ship_question_and_runs_no_cplat_next_round_ac_254_11():  # AC-254.11
    path = ship_path()
    assert "commands/ship.md" in path
    before_ship = path[:path.index("commands/ship.md")]
    assert "cplat next" not in before_ship and "AskUserQuestion" not in before_ship
    assert not re.search(r"Ship it|Plan, build and land", before_ship)


def test_the_detach_command_is_the_same_with_the_overlap_off_ac_254_12():  # AC-254.12
    f = finish()
    assert "CPLAT_SPEC_LAND_OVERLAP=0" in f
    path = ship_path()
    assert "commands/ship.md" in path
    before_ship = path[:path.index("commands/ship.md")]
    assert "cplat next" not in before_ship and "AskUserQuestion" not in before_ship


# ---------------- the ship's STOPPED: rule ----------------

def test_the_change_has_a_changelog_entry_naming_approve_and_ship():  # house rule: changelog fragment
    found = changelog_entry("Approve and ship", fragment="*254*.md") or changelog_entry("CPLAT_SPEC_LAND_OVERLAP")
    assert found


def stopped_rule() -> str:
    paras = [p for p in re.split(r"\n\s*\n|\n(?=- )", SHIP) if "STOPPED:" in p]
    assert paras, "ship.md does not mention STOPPED:"
    return paras[0]


def test_ship_md_prints_a_stopped_line_and_status_and_ends_with_the_escalate_hand_over_ac_254_7():  # AC-254.7
    rule = stopped_rule()
    assert "`cplat component ship status`" in rule and "`cplat next --json --until dev`" in rule  # interface: the two hand-over commands


def test_a_stopped_line_starts_no_diagnose_agent_and_no_second_escalation_ac_254_7():  # AC-254.7
    rule = stopped_rule()
    assert "shared:diagnose" in rule and re.search(r"\b(no|not|never|without)\b", rule)   # interface: the rule names what it forbids
    marker = "start exactly one `shared:diagnose`"  # interface: the sentence that starts the diagnose agent
    diagnose_para = [p for p in SHIP.split("\n") if marker in p]
    assert diagnose_para, "ship.md has no line that starts the diagnose agent"
    trigger = diagnose_para[0].split("start exactly one")[0]
    assert "STOPPED:" not in trigger
