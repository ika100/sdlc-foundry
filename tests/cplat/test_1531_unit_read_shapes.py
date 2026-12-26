"""#1531: a unit's subagents read their worktree as `git -C <worktree> status|diff|log|show`; the run allowlist allows exactly
that path and no write. `sed` stays outside it (its `w`/`e` commands and `-i` flag forms cannot be refused by a rule), so the
coder and diagnose prompts send a refused read to the Read and Grep tools instead."""
from pathlib import Path

import pytest

import denyrules
import preflight
import promptrules

ROOT = Path(__file__).resolve().parents[2]

B = "feature/248-x"
WT = "/Users/x/.local/state/sdlc-foundry/dispatch/acme__shop/worktrees/shop-spec-248"


def allowed(command: str) -> bool:
    allow = preflight.run_allowlist("/component:ship", [B], worktree=Path(WT))
    return any(preflight.matches(r, command) for r in allow) and not any(
        denyrules.refuses(r, command) for r in denyrules.refused_rules("main"))


@pytest.mark.parametrize("command", [f"git -C {WT} status --short", f"git -C {WT} status", f"git -C {WT} diff",
                                     f"git -C {WT} diff --stat HEAD~1", f"git -C {WT} log --oneline -5",
                                     f"git -C {WT} show HEAD:scripts/cplat/fleet.py"])
def test_git_reads_of_the_units_own_worktree_are_allowed(command):
    assert allowed(command)


@pytest.mark.parametrize("command", [
    f"git -C {WT}-other status", f"git -C {WT}/../other status", "git -C /tmp/elsewhere status", f"git -C {WT}x log",
    f"git -C {WT} diff --output=/tmp/x", f"git -C {WT} log -p --output /tmp/x",          # a read that writes a file
    f"git -C {WT} checkout main", f"git -C {WT} reset --hard", f"git -C {WT} commit -m x", f"git -C {WT} push origin main",
    "sed -n 1,95p scripts/cplat/systemrepo.py",                                          # not in the run allowlist (#1531)
    "sed -i s/a/b/ x.py", "sed -n -i s/a/b/ x.py", "sed -n '1w /tmp/x' x.py", "rm -rf src", "cp a b"])
def test_other_paths_writes_and_sed_stay_outside(command):
    assert not allowed(command)


def test_without_a_worktree_no_git_c_rule_is_granted():
    assert not any("git -C" in r for r in preflight.run_allowlist("/component:ship", [B]))


@pytest.mark.parametrize("command", ["/component:build", "/component:ship", "/system:ship"])
def test_the_git_c_rules_pass_the_deny_check(command):
    allow = preflight.run_allowlist(command, [B], worktree=Path(WT))
    refused = denyrules.refused_rules("main")
    assert sum("git -C" in r for r in allow) == 4 * len(preflight.GIT_C_READS)
    for rule in allow:
        assert not any(denyrules.refuses(r, rule[5:-1].replace("*", "x")) for r in refused if rule.startswith("Bash("))
    assert denyrules.problem(refused, "main", [B]) is None


# ---------------- #1594: a subagent in its own agent worktree ----------------

AGENT = f"{WT}/.claude/worktrees/agent-a1b2c3"


@pytest.mark.parametrize("command", [
    "git add src/x.py", "git commit -s -m x", "git mv a.py b.py", "git rm old.py", "mkdir -p src/pkg",   # relative: run where the agent is
    f"git -C {AGENT} status --short", f"git -C {AGENT} diff --stat", f"git -C {AGENT} log --oneline -3",
    f"git -C {AGENT} show HEAD:src/x.py"])
def test_a_subagent_in_an_agent_worktree_runs_the_units_allowlisted_commands(command):
    assert allowed(command)


@pytest.mark.parametrize("command", [
    f"git -C {WT}/.claude/worktrees/../../../x status", f"git -C {AGENT}/../../../x log",
    f"git -C {AGENT} diff --output=/tmp/x", f"git -C {AGENT} checkout main", f"git -C {AGENT} reset --hard",
    f"git -C {WT}/.claude/other/agent-a status", f"git -C {WT}/.claude/agent-a status"])
def test_the_agent_worktree_rules_stay_inside_the_unit_and_read_only(command):
    assert not allowed(command)


CODERS = [f"plugins/{p}/agents/coder.md" for p in ("svc", "svc-go", "svc-java", "svc-ts", "svc-dotnet", "web")]
DIAGNOSE = "plugins/shared/agents/diagnose.md"


def rule_sentences(rel: str) -> list[promptrules.Sentence]:
    return [s for s in promptrules.sentences(rel, (ROOT / rel).read_text(encoding="utf-8")) if s.rule]


@pytest.mark.parametrize("rel", [*CODERS, DIAGNOSE])
def test_each_prompt_has_a_registered_rule_naming_the_refused_forms_and_the_read_tools(rel):
    """Structure: one rule sentence names `git -C` and the Read tool, and its register entry cites the issue."""
    hits = [s for s in rule_sentences(rel) if "`git -C`" in s.text and "Read" in s.text]
    assert len(hits) == 1
    entries = promptrules.load_register(ROOT).entries[rel]
    entry = next(e for e in entries if e.cls != "retired" and " ".join(e.text.split()) in hits[0].text)
    assert entry.cls == "experience" and entry.source == "#1531"
