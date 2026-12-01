"""#1194: the reviewer's git commands are ones an unattended session allows.

A headless ship passes the repo's committed allowlist (`templates/*/.claude/settings.json*`); a `git -C <dir> diff`, a
compound or a variable matched none of its rules, so the reviewer's Bash calls were denied and its review was partial.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import preflight

ROOT = Path(__file__).resolve().parents[2]
REVIEWER = ROOT / "plugins" / "svc" / "agents" / "reviewer.md"
TEMPLATES = sorted(ROOT.glob("templates/*/.claude/settings.json*"))


def allow_rules(path: Path) -> list[str]:
    """The `Bash(...)` rules of the file's `allow` list (read as text: the `.jinja` files are not JSON yet)."""
    text = path.read_text()
    start = text.index('"allow"')
    end = min(i for i in (text.find('"ask"', start), text.find('"deny"', start)) if i > 0)
    return re.findall(r'"(Bash\([^"]*\))"', text[start:end])


def git_commands(prompt: str) -> list[str]:
    """The git commands a prompt shows in backticks, with each `<placeholder>` filled in as the agent would."""
    return [re.sub(r"<[^>]+>", "0a1b2c3", c) for c in re.findall(r"`(git [^`]+)`", prompt)]


def test_the_reviewer_names_git_commands():
    assert git_commands(REVIEWER.read_text())


@pytest.mark.parametrize("settings", TEMPLATES, ids=lambda p: p.parts[-3])
def test_every_git_command_of_the_reviewer_is_allowed_unattended(settings):
    rules = allow_rules(settings)
    for command in git_commands(REVIEWER.read_text()):
        assert any(preflight.matches(r, command) for r in rules), (settings, command)


def test_the_reviewer_shows_plain_commands_only():
    """No `-C`, compound or variable: Claude Code checks each part of a compound and refuses what no rule allows."""
    for command in git_commands(REVIEWER.read_text()):
        assert not re.search(r"\s-C\s|;|&&|\|\||\$", command), command


def test_a_git_c_diff_matches_no_template_rule():
    """The allowlists stay narrow: `git -C` is not added, since `git -C * diff *` would also match a write such as
    `git -C . reset --hard diff`; the reviewer runs from the repo instead."""
    for settings in TEMPLATES:
        assert not any(preflight.matches(r, "git -C /repo diff a..b -- f") for r in allow_rules(settings)), settings


def test_the_rule_has_a_register_entry():
    entries = (ROOT / "docs" / "rules" / "plugins" / "svc" / "agents" / "reviewer.yml").read_text()
    assert '"#1194"' in entries
