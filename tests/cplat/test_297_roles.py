"""Spec 297 acceptance tests: AC-297.1, the commands per role (`preflight_roles`) and the `probe:` lines in the run output."""
from pathlib import Path

import pytest

from pf207_support import mod
from probe_support import Probe
from units131_support import SPEC_ID, git, make_repo

ROLE_TYPES = {"coder": "svc:coder", "tester": "svc:tester", "reviewer": "svc:reviewer", "security": "shared:security",
              "quality": "shared:quality", "deployment": "svc:deployment"}
READ_ONLY = ["git diff main...HEAD", "git log --oneline main..HEAD"]


def agents(*roles, bash=True):
    pa = mod("preflight_agents")
    return [pa.Agent(role=r, type=ROLE_TYPES[r], path=Path(f"/x/{r}.md"), layer="project", bash=bash, model=None) for r in roles]


def probes(repo, *roles, base="main", bash=True):
    return mod("preflight_roles").role_commands(repo, [SPEC_ID], agents(*roles, bash=bash), base)


def named(repo, *roles):
    return {p.role: p.commands for p in probes(repo, *roles)}


def plan_with_scripts(repo, scripts):
    f = repo / "docs" / "specs" / SPEC_ID / "plan.md"
    f.write_text(f.read_text() + "\nRun " + " and ".join(f"`devbox run {s}`" for s in scripts) + ".\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "plan scripts")


@pytest.fixture()
def repo(tmp_path):
    return make_repo(tmp_path)


def test_the_coder_gets_the_commands_of_ac_207_2_ac_297_1(repo):  # AC-297.1
    rules = mod("preflight_rules")
    assert named(repo, "coder")["coder"] == rules.coder_commands(repo, [SPEC_ID])
    assert named(repo, "coder")["coder"][:3] == [rules.RESET, rules.ADD, rules.COMMIT]


def test_the_tester_gets_add_commit_and_the_devbox_scripts_ac_297_1(repo):  # AC-297.1
    assert named(repo, "tester")["tester"] == ["git add src/x.py", 'git commit -s -m "<subject>"', "devbox run test"]
    plan_with_scripts(repo, ["lint", "e2e"])
    got = named(repo, "tester", "coder")
    assert got["tester"] == ["git add src/x.py", 'git commit -s -m "<subject>"', "devbox run lint", "devbox run e2e"]
    assert got["coder"][-2:] == ["devbox run lint", "devbox run e2e"]


@pytest.mark.parametrize("role", ["reviewer", "security", "quality"])
def test_the_read_only_roles_get_the_diff_and_the_log_against_the_base_ac_297_1(repo, role):  # AC-297.1
    assert named(repo, role)[role] == READ_ONLY
    other = probes(repo, role, base="develop")[0]
    assert other.commands == ["git diff develop...HEAD", "git log --oneline develop..HEAD"]


def test_agents_keep_their_order_and_their_definition_ac_297_1(repo):  # AC-297.1
    got = probes(repo, "coder", "tester", "reviewer", "security", "quality")
    assert [p.role for p in got] == ["coder", "tester", "reviewer", "security", "quality"]
    assert got[2].type == "svc:reviewer" and got[2].definition == Path("/x/reviewer.md") and got[2].layer == "project"


def test_the_deployment_agent_and_an_agent_without_the_shell_get_no_commands_ac_297_1(repo):  # AC-297.1
    assert [p.role for p in probes(repo, "coder", "deployment")] == ["coder"]
    assert probes(repo, "coder", "tester", bash=False) == []


def test_the_probe_line_format_ac_297_1(repo):  # AC-297.1
    rules = mod("preflight_rules")
    out = mod("preflight_roles").lines(probes(repo, "coder", "reviewer"))
    assert out == [f"probe: coder: {'; '.join(rules.coder_commands(repo, [SPEC_ID]))}",
                   f"probe: reviewer: {'; '.join(READ_ONLY)}"]


def test_the_step_prints_one_probe_line_per_agent_under_preflight_ac_297_1(tmp_path, monkeypatch, capsys):  # AC-297.1
    p = Probe(tmp_path, monkeypatch)
    assert p.step() is None
    out = capsys.readouterr().out.splitlines()
    got = [ln for ln in out if ln.startswith("probe: ")]
    assert [ln.split(":")[1].strip() for ln in got] == ["coder", "tester", "reviewer", "security", "quality"]
    assert got == mod("preflight_roles").lines(mod("preflight_roles").role_commands(
        p.repo, [SPEC_ID], [a for a in p.agents() if a.role != "deployment"], "main"))
    assert "probe: reviewer: git diff main...HEAD; git log --oneline main..HEAD" in got
    assert out.index(got[-1]) < out.index(next(ln for ln in out if ln.startswith("preflight: probe passed")))


def test_the_probe_commands_reach_the_session_as_listed_ac_297_1(tmp_path, monkeypatch):  # AC-297.1
    p = Probe(tmp_path, monkeypatch)
    assert p.step() is None
    plan = p.plan()
    assert [a["role"] for a in plan["agents"]] == ["coder", "tester", "reviewer", "security", "quality"]
    by_role = {a["role"]: a["commands"] for a in plan["agents"]}
    assert by_role["reviewer"] == READ_ONLY and by_role["tester"][:2] == ["git add src/x.py", 'git commit -s -m "<subject>"']
