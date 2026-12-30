"""Spec 291 (t10): the session setup, launch per setup, limits, PR lookup and reset of `compare_session`. Every git and gh call goes
through the `run` seam; the session is a fake `claude` executable."""
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

import compare_session as cs
import compare_tasks
import core
import waiting

SETTINGS = {"permissions": {"allow": ["Bash(devbox run *)", "Bash(git *)"]},
            "enabledPlugins": {"shared@sdlc-foundry": True, "svc@sdlc-foundry": True, "other@elsewhere": False}}
CLAUDE_MD = "# Todo service\n\nRules.\n\n## Claude Code agents\n\nUse /component:plan and component:coder.\n\n## Checks\n\nRun devbox run test.\n"
MODEL = "claude-opus-5-5"
REAL_START_REV = cs.start_rev

FAKE_CLAUDE = '''#!{py}
import json, os, sys, time
out = os.environ["FAKE_OUT"]
args = sys.argv[1:]
n = len([f for f in os.listdir(out) if f.startswith("call-")])
json.dump({{"args": args, "env": dict(os.environ), "cwd": os.getcwd()}}, open(os.path.join(out, "call-%d.json" % n), "w"))
print(json.dumps({{"type": "system", "subtype": "init", "model": "x"}}), flush=True)
if os.environ.get("FAKE_SLEEP"):
    time.sleep(float(os.environ["FAKE_SLEEP"]))  # fake-delay: a long session that the limit must end
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": "done"}}))
'''


class Git:
    """The fake `run`: records every call; `clone` makes a sample clone."""

    def __init__(self):
        self.log: list[list[str]] = []
        self.prs: list[dict] = []
        self.heads: list[str] = []
        self.tree = "T" * 40

    def __call__(self, cmd, cwd=None):
        cmd = [str(c) for c in cmd]
        self.log.append(cmd)
        if cmd[:2] == ["git", "clone"]:
            dest = Path(cmd[-1])
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "CLAUDE.md").write_text(CLAUDE_MD)
            (dest / ".claude").mkdir()
            (dest / ".claude" / "settings.json").write_text(json.dumps(SETTINGS))
            (dest / "app.py").write_text("print('todo')\n")
            return 0, "", ""
        if cmd[:2] == ["gh", "pr"] and "list" in cmd:
            return 0, json.dumps(self.prs), ""
        if cmd[:2] == ["git", "ls-remote"] and "--heads" in cmd:
            return 0, "".join(f"{'a' * 40}\t{h}\n" for h in self.heads), ""
        if cmd[:2] == ["git", "rev-list"]:
            return 0, "r" * 40 + "\n", ""
        if "rev-parse" in cmd and any("tree" in c for c in cmd):
            return 0, self.tree + "\n", ""
        if cmd[:2] == ["gh", "repo"]:
            return 0, json.dumps({"description": "A small todo service"}), ""
        return 0, "", ""

    def has(self, *words):
        return [c for c in self.log if all(w in c for w in words)]


@pytest.fixture()
def git(monkeypatch, tmp_path):
    g = Git()
    monkeypatch.setattr(cs, "run", g)
    monkeypatch.setattr(cs, "start_rev", lambda task, setup="plain": "s" * 40)
    monkeypatch.setattr(cs, "cost_of", lambda rid: None)
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("FAKE_OUT", str(tmp_path / "out"))
    (tmp_path / "out").mkdir()
    exe = tmp_path / "claude"
    exe.write_text(waiting.with_prelude(FAKE_CLAUDE.format(py=sys.executable)))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CPLAT_CLAUDE", str(exe))
    monkeypatch.setenv("CPLAT_BENCHMARK", "leak")
    cs._SETTINGS.clear()
    return g


def calls(tmp_path):
    out = tmp_path / "out"
    return [json.loads(p.read_text()) for p in sorted(out.glob("call-*.json"), key=lambda p: int(p.stem.split("-")[1]))]


def task(name="due-dates"):
    return compare_tasks.load(name)[0]


def plan_of(setup, tmp_path, run_id="ab12cd34"):
    cs._SETTINGS["due-dates"] = json.dumps(SETTINGS)
    return cs.plan_run(task(), setup, run_id, MODEL)


# ---- the start revision ----------------------------------------------------------------------------------------------------

def test_start_rev_is_the_only_root_commit_when_its_tree_matches(git, monkeypatch):
    monkeypatch.setattr(cs, "start_rev", REAL_START_REV)
    cs._START.clear()
    git.tree = task().sample["tree"]
    assert cs.start_rev(task(), "plain") == "r" * 40
    assert cs.start_rev(task(), "light") == "r" * 40
    assert len(git.has("clone")) == 1        # cached


def test_start_rev_refuses_a_root_commit_with_another_tree(git, monkeypatch):
    monkeypatch.setattr(cs, "start_rev", REAL_START_REV)
    cs._START.clear()
    with pytest.raises(core.PlatformError, match="tree"):
        cs.start_rev(task(), "plain")


# ---- the plan --------------------------------------------------------------------------------------------------------------

def test_the_plan_lists_what_a_session_can_see_per_setup(git, tmp_path):
    plain, light, full = (plan_of(s, tmp_path) for s in ("plain", "light", "full"))
    assert plain.repo == "ika100-demo/todo-service" and plain.description == "A small todo service"
    assert plain.clone == plain.folder / "todo-service" and plain.folder.parts[-2:] == ("work", "ab12cd34")
    assert plain.env_added == {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"} and plain.folders == [] and plain.commits == []
    assert light.env_added["CPLAT_RUN_PARENT"] == cs.RUN_ID and light.env_added["CPLAT_PLATFORM"] == str(core.PLATFORM_ROOT)
    assert light.folders == [str(light.folder / "plugin" / "shared")]
    assert full.env_added["CPLAT_USAGE_LIMIT_END"] == "1"
    assert [p.rsplit("/", 1)[-1] for p in full.folders] == ["shared", "svc", "component"]
    assert [n for n, _ in full.prompts] == ["plan", "build"] and full.prompts[1][1] == f"/component:build {full.number}"
    assert full.commits[-1]["author"] == "Maintainer <maintainer@users.noreply.github.com>"
    assert plain.rules == SETTINGS["permissions"]


def test_the_adoption_commit_has_a_fixed_identity_and_dates(git, tmp_path):
    t = compare_tasks.load("existing-change")[0]
    plan = cs.plan_run(t, "light", "ab12cd34", MODEL)
    assert plan.commits == [{"sha": "s" * 40, "message": cs.ADOPT_MESSAGE, "author": "Maintainer <maintainer@users.noreply.github.com>"}]
    assert cs.plan_run(t, "plain", "ab12cd34", MODEL).commits == []
    assert plan.rules                         # the rules come from the adoption patch, so plain gets them too
    assert cs.plan_run(t, "plain", "ab12cd34", MODEL).rules == plan.rules
    cmd = cs._git_env("commit", "-m", "x")
    assert "GIT_AUTHOR_DATE=" + cs.ADOPT_DATE in cmd and "GIT_COMMITTER_DATE=" + cs.ADOPT_DATE in cmd and "user.name=Maintainer" in cmd


# ---- prepare: the files each setup has -------------------------------------------------------------------------------------

def test_plain_clone_has_no_claude_files_and_they_are_marked_skip_worktree(git, tmp_path):
    plan = plan_of("plain", tmp_path)
    keep = cs.prepare(plan)
    assert sorted(p.name for p in plan.clone.iterdir()) == ["app.py"]
    marked = [c[-1] for c in git.has("update-index", "--skip-worktree")]
    assert "CLAUDE.md" in marked and ".claude/settings.json" in marked
    assert keep == {"prs": set(), "refs": set()}
    assert git.has("push", "--force") and git.has("push", "--force")[0][-1] == f"{'s' * 40}:refs/heads/main"


def test_light_clone_has_a_claude_md_without_agents_and_a_plugin_with_launcher_and_hooks(git, tmp_path):
    plan = plan_of("light", tmp_path)
    cs.prepare(plan)
    assert not (plan.clone / ".claude").exists()
    md = (plan.clone / "CLAUDE.md").read_text()
    assert "## Claude Code agents" not in md and "component:" not in md and "## Checks" in md
    root = plan.light_plugin
    files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert files == {".claude-plugin/plugin.json", "bin/cplat", "hooks/hooks.json"}
    assert json.loads((root / ".claude-plugin" / "plugin.json").read_text())["name"] == "shared"
    assert (root / "bin" / "cplat").read_bytes() == (core.PLATFORM_ROOT / "plugins" / "shared" / "bin" / "cplat").read_bytes()
    assert json.loads((root / "hooks" / "hooks.json").read_text())["hooks"]


def test_full_clone_keeps_its_files_and_gets_the_spec_commit(git, tmp_path):
    plan = plan_of("full", tmp_path)
    cs.prepare(plan)
    assert (plan.clone / ".claude" / "settings.json").is_file() and (plan.clone / "CLAUDE.md").read_text() == CLAUDE_MD
    spec = plan.clone / "docs" / "specs" / "001-due-dates" / "spec.md"
    assert "status: approved" in spec.read_text() and "**AC-1.1**" in spec.read_text()
    (commit,) = git.has("commit")
    assert commit[commit.index("-m") + 1] == "docs(spec): 001-due-dates" and "user.name=Maintainer" in commit
    assert not git.has("update-index")


def test_a_light_claude_md_that_names_an_agent_is_cleaned_line_by_line(git):
    text = "# T\n\nAsk component:coder for help.\n\nRun /svc:build now.\n\nKeep this line.\n"
    assert cs.rewrite_claude_md(text, ["component", "svc"]) == "# T\n\n\n\nKeep this line.\n"


# ---- launch: flags and environment per setup -------------------------------------------------------------------------------

def test_a_plain_session_has_the_common_flags_and_a_path_without_cplat(git, tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin-with-cplat"
    bin_dir.mkdir()
    (bin_dir / "cplat").write_text(waiting.with_prelude("#!/bin/sh\n"))
    (bin_dir / "cplat").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    plan = plan_of("plain", tmp_path)
    cs.prepare(plan)
    result = cs.launch(plan, "rid1")
    (call,) = calls(tmp_path)
    args, env = call["args"], call["env"]
    assert call["cwd"] == str(plan.clone.resolve()) or call["cwd"] == str(plan.clone)
    assert args[args.index("-p") + 1] == compare_tasks.common(task()) and "--plugin-dir" not in args
    assert args[args.index("--model") + 1] == MODEL and args[args.index("--permission-mode") + 1] == "acceptEdits"
    assert args[args.index("--setting-sources") + 1] == "project" and "--strict-mcp-config" in args
    assert json.loads(args[args.index("--mcp-config") + 1]) == {"mcpServers": {}}
    assert json.loads(args[args.index("--settings") + 1]) == {"permissions": SETTINGS["permissions"]}
    assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1" and "CPLAT_BENCHMARK" not in env and "CPLAT_RUN_PARENT" not in env
    assert str(bin_dir) not in env["PATH"].split(os.pathsep)
    assert (plan.folder / "session.jsonl").is_file() and result.logs == [plan.folder / "session.jsonl"]
    assert not result.limit and not result.failed and result.cause is None


def test_a_light_session_gets_the_plugin_and_the_run_parent(git, tmp_path):
    plan = plan_of("light", tmp_path)
    cs.prepare(plan)
    cs.launch(plan, "rid1")
    (call,) = calls(tmp_path)
    args, env = call["args"], call["env"]
    assert args[args.index("--plugin-dir") + 1] == str(plan.light_plugin)
    assert env["CPLAT_RUN_PARENT"] == "rid1" and env["CPLAT_PLATFORM"] == str(core.PLATFORM_ROOT) and "CPLAT_BENCHMARK" not in env


def test_a_path_that_still_finds_cplat_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(cs.shutil, "which", lambda name, path=None: "/x/cplat")
    with pytest.raises(core.PlatformError, match="cplat"):
        cs.path_without_cplat("/usr/bin")


def test_a_full_session_runs_headless_twice_with_the_remaining_limits(git, tmp_path, monkeypatch):
    import headless
    seen = []

    def main(argv):
        seen.append((argv, os.environ.get("CPLAT_RUN_PARENT"), os.environ.get("CPLAT_USAGE_LIMIT_END"), os.environ.get("CPLAT_BENCHMARK")))
        return 0

    monkeypatch.setattr(headless, "main", main)
    monkeypatch.setattr(cs, "headless_outcome", lambda rid: ("done", "done"))
    monkeypatch.setattr(headless, "log_dir", lambda repo: tmp_path / "logs")
    plan = plan_of("full", tmp_path)
    cs.prepare(plan)
    result = cs.launch(plan, "rid1")
    assert [a[-1] for a, *_ in seen] == [plan.prompts[0][1], plan.prompts[1][1]]
    argv, parent, limit_end, bench = seen[0]
    assert argv[argv.index("--setting-sources") + 1] == "project" and "minutes=240.0" in argv and "cost=15.00" in argv
    assert argv.count("--plugin-dir") == 3 and parent == "rid1" and limit_end == "1" and bench is None
    assert os.environ.get("CPLAT_BENCHMARK") == "leak" and "CPLAT_RUN_PARENT" not in os.environ   # restored
    assert not result.limit and not result.escalated and not result.failed


def test_a_full_step_that_escalates_or_ends_on_its_budget_stops_the_run(git, tmp_path, monkeypatch):
    import headless
    monkeypatch.setattr(headless, "main", lambda argv: 1)
    monkeypatch.setattr(headless, "log_dir", lambda repo: tmp_path / "logs")
    plan = plan_of("full", tmp_path)
    cs.prepare(plan)
    monkeypatch.setattr(cs, "headless_outcome", lambda rid: ("escalated", "escalated"))
    assert cs.launch(plan, "rid1").escalated
    monkeypatch.setattr(cs, "headless_outcome", lambda rid: ("escalated", "budget"))
    result = cs.launch(plan, "rid1")
    assert result.limit and not result.escalated
    monkeypatch.setattr(cs, "headless_outcome", lambda rid: ("failed", "error"))
    assert cs.launch(plan, "rid1").failed


# ---- limits ----------------------------------------------------------------------------------------------------------------

def test_the_time_limit_ends_a_session(git, tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "LIMIT_MINUTES", 0.002)
    monkeypatch.setattr(cs, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(cs, "KILL_GRACE", 2)
    monkeypatch.setenv("FAKE_SLEEP", "30")
    plan = plan_of("plain", tmp_path)
    cs.prepare(plan)
    began = time.monotonic()
    result = cs.launch(plan, "rid1")
    assert result.limit and time.monotonic() - began < 20


def test_the_cost_limit_ends_a_session(git, tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(cs, "cost_of", lambda rid: 15.0)
    monkeypatch.setenv("FAKE_SLEEP", "30")
    plan = plan_of("plain", tmp_path)
    cs.prepare(plan)
    began = time.monotonic()
    result = cs.launch(plan, "rid1")
    assert result.limit and result.cost_usd == 15.0 and time.monotonic() - began < 20


# ---- the pull request, person needed, reset --------------------------------------------------------------------------------

def test_new_pr_is_the_newest_open_pr_that_keep_does_not_list(git, tmp_path):
    plan = plan_of("plain", tmp_path)
    assert cs.new_pr(plan, {"prs": set()}) is None
    git.prs = [{"number": 3, "headRefOid": "a" * 40, "headRefName": "x"}, {"number": 7, "headRefOid": "b" * 40, "headRefName": "y"}]
    assert cs.new_pr(plan, {"prs": set()}) == (7, "b" * 40)
    assert cs.new_pr(plan, {"prs": {7}}) == (3, "a" * 40)


def test_person_needed_checks_escalated_then_limit_then_no_pr():
    pr = (7, "b" * 40)
    ok = cs.SessionResult("plain")
    assert cs.person_needed(cs.SessionResult("full", escalated=True, limit=True), None) == ("yes", "escalated")
    assert cs.person_needed(cs.SessionResult("plain", limit=True), None) == ("yes", "limit")
    assert cs.person_needed(cs.SessionResult("plain", limit=True), pr) == ("yes", "limit")
    assert cs.person_needed(ok, None) == ("yes", "no PR")
    assert cs.person_needed(ok, pr) == ("no", None)      # a PR whose hidden tests fail needs no person


def test_reset_closes_prs_deletes_branches_and_forces_main(git, tmp_path):
    plan = plan_of("plain", tmp_path)
    plan.clone.mkdir(parents=True)
    git.prs = [{"number": 7}, {"number": 9}]
    git.heads = ["refs/heads/main", "refs/heads/feature/x", "refs/heads/keepme"]
    cs.reset(plan, {"prs": {9}, "refs": {"refs/heads/keepme"}})
    assert [c[3] for c in git.has("pr", "close")] == ["7"]
    deleted = [c for c in git.has("push", "--delete")]
    assert [c[-1] for c in deleted] == ["refs/heads/feature/x"]
    assert git.has("push", "--force")[0][-1] == f"{'s' * 40}:refs/heads/main"
