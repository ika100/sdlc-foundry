"""#1209: an escalation caused by a command the run's allowlist denied is `platform`, not `environment`, and the coder
undoes a stray change with Edit instead of the `git checkout`/`git restore` an unattended run refuses.

Journey 33: a headless coder's `git checkout tests/conftest.py` was denied, the unit escalated, and its coordinator stated
cause `environment`, so the platform's own allowlist defect was neither filed nor counted as one.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import escalation_rules as er
import preflight
import ship
from test_autoissue import PLATFORM_REPO, tr, clk, ai  # noqa: F401  (fixtures)
from test_runs import mem, store  # noqa: F401  (fixtures)
from test_ship import git, repo  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = sorted(ROOT.glob("templates/*/.claude/settings.json*"))

DENIED = [
    "t1 coder: git checkout tests/conftest.py: Permission to use Bash has been denied",
    "my own cd and git -C calls into that worktree were also blocked and need your approval",
    "the allowlist denies git restore, so t1 stayed uncommitted",
    "git checkout -- tests/conftest.py refused in the headless session",
]


@pytest.mark.parametrize("reason", DENIED)
@pytest.mark.parametrize("stated", [None, "unknown", "environment"])
def test_a_denied_command_is_platform(reason, stated):
    res = er.resolve(stated, reason)
    assert (res.cause, res.source, res.rule) == ("platform", "rule", "permission-denied")
    assert er.message(res) == "classified as platform by rule permission-denied"


@pytest.mark.parametrize("stated", ["code", "decision", "platform"])
def test_another_stated_cause_stays(stated):
    res = er.resolve(stated, DENIED[0])
    assert (res.cause, res.source) == (stated, "given")


@pytest.mark.parametrize("reason", [
    "remote: Permission to me/app.git denied to bot",       # a token GitHub refuses: environment
    "waiting for approval to create the branch",             # the AC-088.16 rule is unchanged
    "the cluster is unreachable",
])
def test_other_reasons_are_no_denial(reason):
    assert er.denial("environment", reason) is None
    assert er.resolve("environment", reason).cause == "environment"


def test_ship_escalate_records_and_files_a_denial_as_platform(repo, tr, capsys):
    ship.start(repo, "7", True)
    capsys.readouterr()
    assert ship.main(["--repo", str(repo), "escalate", DENIED[1], "--cause", "environment"]) == 0
    out = capsys.readouterr().out
    assert "classified as platform by rule permission-denied" in out
    assert ship.load_state(repo)["cause"] == "platform"
    assert len(tr.created()) == 1 and tr.created()[0][1] == PLATFORM_REPO


def allow_rules(path: Path) -> list[str]:
    text = path.read_text()
    start = text.index('"allow"')
    end = min(i for i in (text.find('"ask"', start), text.find('"deny"', start)) if i > 0)
    return re.findall(r'"(Bash\([^"]*\))"', text[start:end])


@pytest.mark.parametrize("settings", TEMPLATES, ids=lambda p: p.parts[-3])
def test_no_template_allows_a_restore_that_can_discard_work(settings):
    """`git checkout -- *` and `git restore *` would also match `git checkout -- .` and `git restore --source=main .`,
    which throw away a coder's uncommitted work, so the allowlists keep them out and the coder edits the file back."""
    rules = allow_rules(settings)
    for command in ("git checkout -- .", "git checkout -- tests/conftest.py", "git restore .",
                    "git restore --source=main --worktree ."):
        assert not any(preflight.matches(r, command) for r in rules), (settings, command)


def test_the_coder_brief_has_a_register_entry():
    entries = (ROOT / "docs" / "rules" / "plugins" / "component" / "commands" / "build.yml").read_text()
    assert '"#1209"' in entries
