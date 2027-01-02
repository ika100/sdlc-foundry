"""Spec 297 acceptance tests: the probe session (`preflight_session`): AC-297.2 (argv and prompt), AC-297.3 (the verdict from the
stream), AC-297.5 (the limits and the usage)."""
import json
import os
import signal
import time
from pathlib import Path

import pytest

from pf207_support import mod
from probe_support import RUN_ARGV, plan_of, stream
from waiting import wait_for, with_prelude

DENIED = "Permission to use Bash with command {c} has been denied."
GUARD = "cd in '/elsewhere' was blocked. For security, Claude Code may only change directories to the allowed working directories for this session"


def ps():
    return mod("preflight_session")


def agent(role, type_=None, commands=None):
    pa = mod("preflight_agents")
    roles = mod("preflight_roles")
    return roles.RoleProbe(role=role, type=type_ or f"svc:{role}", definition=Path(f"/x/{role}.md"), layer="project",
                           commands=commands or {"coder": ["git add src/x.py", "devbox run test"], "reviewer": ["git diff main...HEAD"]}[role]), pa


def two():
    return [agent("coder")[0], agent("reviewer")[0]]


def verdict(lines, *, probes=None, **kw):
    out = ps().Outcome(lines=lines, stderr=kw.pop("stderr", ""), returncode=kw.pop("returncode", 0), timed_out=kw.pop("timed_out", False))
    return ps().verdict(out, probes or two())


def plan(probes=None):
    return plan_of(ps().prompt(probes or two(), "haiku"))


# ---------------- AC-297.2: prompt and argv ----------------

def test_the_prompt_carries_one_plan_line_with_every_agent_and_command_ac_297_2():  # AC-297.2
    p = plan()
    assert p["model"] == "haiku"
    assert [(a["role"], a["type"], a["commands"]) for a in p["agents"]] == [
        ("coder", "svc:coder", ["git add src/x.py", "devbox run test"]), ("reviewer", "svc:reviewer", ["git diff main...HEAD"])]
    text = ps().prompt(two(), "haiku")
    assert "worktree" in text and "PROBE_PLAN" in text
    assert "1. git add src/x.py" in next(a["prompt"] for a in p["agents"] if a["role"] == "coder")
    assert plan_of(ps().prompt(two(), None))["model"] is None


def test_the_argv_keeps_every_flag_of_the_run_and_changes_four_things_ac_297_2():  # AC-297.2
    got = ps().argv(RUN_ARGV, "PROBE PROMPT", "haiku", "11111111-2222-3333-4444-555555555555")
    i = got.index("-p")
    assert got[i + 1] == "PROBE PROMPT"
    assert got[i + 2:i + 6] == ["--max-budget-usd", "0.30", "--session-id", "11111111-2222-3333-4444-555555555555"]
    assert got[got.index("--model") + 1] == "haiku"
    for flag in ("--permission-mode", "--output-format", "--plugin-dir", "--settings", "--add-dir"):
        assert got[got.index(flag) + 1] == RUN_ARGV[RUN_ARGV.index(flag) + 1]
    assert got[got.index("--allowedTools"):] == RUN_ARGV[RUN_ARGV.index("--allowedTools"):]   # the last two flags take every later word
    assert got.index("--max-budget-usd") < got.index("--allowedTools")
    assert got[0] == "claude" and RUN_ARGV[2] not in got
    assert RUN_ARGV[1:2] == ["-p"] and "/component:build 007" == RUN_ARGV[2]                  # the input is not edited


def test_the_argv_sets_inserts_or_drops_the_model_ac_297_2():  # AC-297.2
    without = [a for a in RUN_ARGV if a not in ("--model", "sonnet")]
    assert ps().argv(without, "P", "haiku", "sid")[ps().argv(without, "P", "haiku", "sid").index("--model") + 1] == "haiku"
    dropped = ps().argv(RUN_ARGV, "P", None, "sid")
    assert "--model" not in dropped and "sonnet" not in dropped


def test_the_probe_model_is_haiku_unless_the_settings_exclude_it_ac_297_2(tmp_path, monkeypatch):  # AC-297.2
    from pf207_support import Env
    env = Env(tmp_path, monkeypatch)
    env.arm()
    assert ps().probe_model(env.repo, "sonnet") == "haiku"
    env.set_layer("user", {"availableModels": ["sonnet"]})
    assert ps().probe_model(env.repo, "sonnet") == "sonnet"


def test_the_limits_are_300_seconds_and_thirty_cents_ac_297_5():  # AC-297.5
    assert ps().LIMIT_S == 300 and ps().LIMIT_USD == 0.30


# ---------------- AC-297.3: the verdict ----------------

def test_a_stream_in_which_every_command_reached_the_shell_passes_ac_297_3():  # AC-297.3
    v = verdict(stream(plan(), repo="/r"))
    assert v.state == "passed" and v.refusals == []
    assert v.worktrees == {"coder": "/r/.claude/worktrees/agent-coder", "reviewer": "/r/.claude/worktrees/agent-reviewer"}


def test_a_command_that_ran_and_failed_is_allowed_ac_297_3():  # AC-297.3
    v = verdict(stream(plan()))                       # the sample commands fail by design: "fatal: expected"
    assert v.state == "passed"


def test_a_denial_in_permission_denials_is_a_refusal_with_the_text_ac_297_3():  # AC-297.3
    text = DENIED.format(c="git add src/x.py")
    v = verdict(stream(plan(), refuse_by_denial={("coder", "git add src/x.py"): text}))
    assert v.state == "refused" and len(v.refusals) == 1
    r = v.refusals[0]
    assert (r.role, r.command, r.kind, r.text) == ("coder", "git add src/x.py", "refused", text)
    assert r.worktree.endswith("agent-coder")


def test_an_error_result_that_reads_as_a_refusal_counts_though_it_is_not_in_the_denials_ac_297_3():  # AC-297.3
    v = verdict(stream(plan(), refuse={("reviewer", "git diff main...HEAD"): "line one\n" + GUARD + "\n\n"}))
    assert v.state == "refused"
    assert [(r.role, r.kind) for r in v.refusals] == [("reviewer", "refused")] and v.refusals[0].text == GUARD


def test_the_refusal_text_is_the_last_non_empty_line_cut_at_200_characters_ac_297_3():  # AC-297.3
    long = "Permission to use Bash has been denied. " + "x" * 400
    v = verdict(stream(plan(), refuse_by_denial={("coder", "devbox run test"): "first\n" + long + "\n"}))
    assert v.refusals[0].text == long[:200]


def test_an_error_that_is_no_refusal_is_no_refusal_ac_297_3():  # AC-297.3
    v = verdict(stream(plan(), refuse={("coder", "devbox run test"): "Exit code 1\nfatal: nothing to commit"}))
    assert v.state == "passed"


def test_an_agent_that_could_not_be_started_is_not_started_ac_297_3():  # AC-297.3
    v = verdict(stream(plan(), not_started={"reviewer"}))
    assert v.state == "refused"
    [r] = v.refusals
    assert (r.role, r.kind, r.command) == ("reviewer", "not-started", "") and "not found" in r.text


def test_a_command_the_agent_did_not_try_counts_as_refused_ac_297_3():  # AC-297.3
    v = verdict(stream(plan(), skip={("coder", "devbox run test")}))
    assert v.state == "refused"
    [r] = v.refusals
    assert (r.role, r.command, r.kind, r.text) == ("coder", "devbox run test", "not-tried", "")


def test_several_refusals_come_in_the_order_of_the_roles_then_the_commands_ac_297_3():  # AC-297.3
    v = verdict(stream(plan(), refuse_by_denial={("reviewer", "git diff main...HEAD"): DENIED.format(c="git diff"),
                                                 ("coder", "devbox run test"): DENIED.format(c="devbox"),
                                                 ("coder", "git add src/x.py"): DENIED.format(c="git add")}))
    assert [(r.role, r.command) for r in v.refusals] == [("coder", "git add src/x.py"), ("coder", "devbox run test"),
                                                        ("reviewer", "git diff main...HEAD")]


# ---------------- AC-297.5: limits, usage, errors ----------------

def test_the_budget_stop_and_the_timeout_are_the_limit_state_ac_297_5():  # AC-297.5
    assert verdict(stream(plan(), subtype="error_max_budget_usd")).state == "limit"
    assert verdict([], timed_out=True, returncode=None).state == "limit"


def test_the_usage_comes_from_the_result_message_ac_297_5():  # AC-297.5
    u = verdict(stream(plan(), cost=0.12)).usage
    assert u["cost_usd"] == 0.12 and u["input_tokens"] == 100 and u["output_tokens"] == 20
    assert {"cache_read_input_tokens", "cache_creation_input_tokens"} <= set(u)
    assert verdict([], returncode=1).usage["cost_usd"] == 0


def test_no_agent_call_and_a_network_error_is_offline_ac_297_5():  # AC-297.5
    v = verdict([], returncode=1, stderr="error connecting to api.anthropic.com: getaddrinfo ENOTFOUND")
    assert v.state == "offline" and "ENOTFOUND" in v.error


def test_no_agent_call_and_another_error_is_a_session_error_ac_297_5():  # AC-297.5
    v = verdict([], returncode=1, stderr="Invalid API key\n")
    assert v.state == "error" and v.error == "Invalid API key"


def test_a_missing_claude_executable_is_a_session_error_ac_297_5(tmp_path):  # AC-297.5
    out = ps().REAL_RUN([str(tmp_path / "no-such-claude"), "-p", "x"], tmp_path, dict(os.environ))
    assert out.returncode == 127 and out.lines == [] and "not installed" in out.stderr


def test_the_session_is_killed_with_its_children_at_the_limit_ac_297_5(tmp_path, monkeypatch):  # AC-297.5
    monkeypatch.setattr(ps(), "LIMIT_S", 1)
    pidfile = tmp_path / "child.pid"
    script = tmp_path / "fake-claude.sh"
    script.write_text(
        with_prelude(
            f"#!/bin/sh\nsleep 60 & # fake-delay: a child that outlives the limit, so the kill of the process group is observable\necho $! > {pidfile}\nwait\n"
        )
    )
    script.chmod(0o755)
    start = time.monotonic()
    out = ps().REAL_RUN([str(script)], tmp_path, dict(os.environ))
    assert out.timed_out and time.monotonic() - start < 30
    pid = int(pidfile.read_text())

    def gone() -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        return False

    try:
        wait_for(gone, timeout=5, what="the child of the probe session to end")
    except AssertionError:
        os.kill(pid, signal.SIGKILL)
        pytest.fail("the child of the probe session is still alive")


def test_the_session_is_read_line_by_line_and_a_clean_exit_is_not_a_timeout_ac_297_5(tmp_path):  # AC-297.5
    script = tmp_path / "fake-claude.sh"
    script.write_text(with_prelude("#!/bin/sh\necho '{\"type\": \"result\"}'\necho oops >&2\nexit 0\n"))
    script.chmod(0o755)
    out = ps().REAL_RUN([str(script)], tmp_path, dict(os.environ))
    assert out.lines == ['{"type": "result"}'] and "oops" in out.stderr and out.returncode == 0 and not out.timed_out


# ---------------- the agents' worktrees are known from their start, whatever they reply ----------------

def started(call, agent_id):
    return json.dumps({"type": "system", "subtype": "task_started", "task_id": agent_id, "tool_use_id": call})


def call(call_id, type_):
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": call_id, "name": "Agent", "input": {"subagent_type": type_}}]}})


def reply(call_id, text):
    return json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": call_id, "content": [{"type": "text", "text": text}]}]}})


def test_the_worktrees_of_agents_started_in_the_background_are_known():
    lines = [call("t1", "svc:coder"), started("t1", "a1"), reply("t1", "Async agent launched successfully.\nagentId: a1")]
    assert verdict(lines).copies == ["agent-a1"]
    assert verdict(lines, timed_out=True, returncode=None).copies == ["agent-a1"]      # no agent has replied yet


def test_an_indented_report_still_names_the_folder():
    lines = [call("t1", "svc:coder"), started("t1", "a1"), reply("t1", "The report follows:\n  cwd: /r/agent-a1\n  done")]
    assert verdict(lines).worktrees == {"coder": "/r/agent-a1"}
