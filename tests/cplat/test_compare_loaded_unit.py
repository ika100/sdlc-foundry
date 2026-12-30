"""Spec 291 t7: the loaded list, the setup check, the forbidden reads and the end causes, on small inline fixtures."""
import datetime
import json

import compare_loaded as cl
import pytest

HOME = "/home/me"
CHECKOUT = "/work/foundry"
LIGHT = "/runs/ab12/plugin/shared"
ENDED = datetime.datetime(2027, 1, 5, 12, 0)


def write(path, *events):
    path.write_text("".join(json.dumps(e) + "\n" for e in events))
    return path


def init(**kw):
    return {"type": "system", "subtype": "init", "plugins": [], "agents": ["general-purpose"], "slash_commands": ["compact"],
            "mcp_servers": [], "model": "claude-opus-5-5"} | kw


def call(model="claude-opus-5-5", mid="m1", **kw):
    return {"type": "assistant", "timestamp": "2027-01-05T10:00:00Z",
            "message": {"id": mid, "role": "assistant", "model": model, "usage": {"input_tokens": 1, "output_tokens": 1},
                        "content": []}} | kw


def user(text="hi"):
    return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def tool(command, **kw):
    return {"type": "assistant", "message": {"role": "assistant", "model": "claude-opus-5-5",
                                             "content": [{"type": "tool_use", "name": "Bash", "input": {"command": command} | kw}]}}


# ---- read ----------------------------------------------------------------------------------------------------------------------

def test_read_collects_init_fields_hooks_files_and_models(tmp_path):
    log = write(tmp_path / "s.jsonl", init(plugins=[{"name": "shared", "path": LIGHT}], agents=["general-purpose", "component:coder"],
                                           slash_commands=["/compact", "component:plan"], mcp_servers=[{"name": "gh", "status": "ok"}]))
    tr = write(tmp_path / "t.jsonl",
               user(f"<system-reminder>Contents of {tmp_path}/CLAUDE.md (project instructions, checked into the codebase):\nx"),
               {"type": "attachment", "attachment": {"type": "hook_success", "hookName": "PreToolUse:Bash", "command": "check.sh"}},
               {"type": "progress", "data": {"type": "hook_progress", "hookName": "PostToolUse:Edit"}},
               call(mid="a"), call(mid="b"), call(model="claude-haiku-5-5", mid="c"))
    got = cl.read([log], [tr])
    assert got["plugins"] == [{"name": "shared", "path": LIGHT}]
    assert got["agents"] == ["component:coder", "general-purpose"]
    assert got["commands"] == ["compact", "component:plan"]
    assert got["mcp_servers"] == ["gh"]
    assert got["instruction_files"] == [f"{tmp_path}/CLAUDE.md"]
    assert got["hooks"] == ["PostToolUse:Edit", "check.sh"]
    assert got["model_ids"]["main"] == "claude-opus-5-5"


def test_read_takes_subagent_models_from_the_subagent_transcripts(tmp_path):
    log = write(tmp_path / "s.jsonl", init())
    main = write(tmp_path / "sess.jsonl", user(), call())
    sub = tmp_path / "sess" / "subagents"
    sub.mkdir(parents=True)
    write(sub / "agent-1.jsonl", call(model="claude-haiku-5-5", mid="x"))
    (sub / "agent-1.meta.json").write_text(json.dumps({"agentType": "component:coder"}))
    got = cl.read([log], [main])
    assert got["model_ids"] == {"main": "claude-opus-5-5", "subagents": {"component:coder": "claude-haiku-5-5"}}


def test_read_needs_an_init_event_in_every_session(tmp_path):
    good = write(tmp_path / "a.jsonl", init())
    bad = write(tmp_path / "b.jsonl", {"type": "result", "is_error": False})
    tr = write(tmp_path / "t.jsonl", user())
    assert cl.read([good, bad], [tr]) is None
    assert cl.read([], [tr]) is None


def test_read_is_none_without_any_instruction_file_information(tmp_path):
    log = write(tmp_path / "s.jsonl", init())
    assert cl.read([log], []) is None
    assert cl.read([log], [write(tmp_path / "t.jsonl", call())]) is None
    assert cl.read([log], [write(tmp_path / "u.jsonl", user())]) is not None
    withkey = write(tmp_path / "k.jsonl", init(memory_paths={"auto": f"{HOME}/.claude/projects/x/memory"}))
    assert cl.read([withkey], [])["instruction_files"] == [f"{HOME}/.claude/projects/x/memory"]


# ---- breaks --------------------------------------------------------------------------------------------------------------------

def loaded(**kw):
    return {"plugins": [], "agents": [], "commands": [], "hooks": [], "mcp_servers": [], "instruction_files": []} | kw


FOUNDRY = {"name": "component", "path": f"{CHECKOUT}/plugins/component"}
SHARED = {"name": "shared", "path": LIGHT}


def breaks(setup, data):
    return cl.breaks(setup, data, HOME, CHECKOUT, LIGHT)


def test_a_clean_session_of_each_setup_breaks_nothing():
    assert breaks("plain", loaded(agents=["general-purpose"], commands=["compact"])) is None
    assert breaks("light", loaded(plugins=[SHARED], hooks=["x"])) is None
    assert breaks("full", loaded(plugins=[FOUNDRY], agents=["component:coder"], commands=["component:plan"])) is None


@pytest.mark.parametrize("bad, what", [
    (loaded(plugins=[FOUNDRY]), "plugin component"), (loaded(agents=["component:coder"]), "agent component:coder"),
    (loaded(commands=["component:plan"]), "command component:plan"), (loaded(instruction_files=["/c/CLAUDE.md"]), "instruction file"),
    (loaded(hooks=["pre-commit"]), "hook pre-commit")])
def test_plain_breaks_with_each_of_these(bad, what):
    assert what in breaks("plain", bad)


def test_light_breaks_with_another_plugin_an_agent_or_a_command():
    assert breaks("light", loaded(plugins=[SHARED, FOUNDRY])) == "plugin component"
    assert breaks("light", loaded(plugins=[{"name": "shared", "path": "/other/shared"}]))
    assert breaks("light", loaded(plugins=[SHARED], agents=["x:y"]))
    assert breaks("light", loaded(plugins=[SHARED], commands=["x:y"]))


def test_light_breaks_when_claude_md_names_a_command_or_an_agent(tmp_path):
    md = tmp_path / "CLAUDE.md"
    for text in ("Run /component:plan first.", "Ask component:coder.", "see /svc:ship"):
        md.write_text(text)
        assert "names" in breaks("light", loaded(plugins=[SHARED], instruction_files=[str(md)])), text
    for text in ("Run devbox run test.", "See https://example.org/x and note: fine", "key: value"):
        md.write_text(text)
        assert breaks("light", loaded(plugins=[SHARED], instruction_files=[str(md)])) is None, text


def test_full_needs_every_plugin_under_the_checkout():
    assert breaks("full", loaded(plugins=[{"name": "component", "path": "/elsewhere/plugins/component"}]))
    assert breaks("full", loaded(plugins=[{"name": "component", "path": f"{CHECKOUT}/plugins/../x/component"}]))
    assert breaks("full", loaded(plugins=[{"name": "component", "path": f"{CHECKOUT}2/plugins/component"}]))


@pytest.mark.parametrize("setup, plugins", [("plain", []), ("light", [SHARED]), ("full", [FOUNDRY])])
def test_anything_personal_or_an_mcp_server_breaks_every_setup(setup, plugins):
    for extra in ({"instruction_files": [f"{HOME}/.claude/CLAUDE.md"]}, {"mcp_servers": ["github"]},
                  {"agents": [f"{HOME}/.claude/agents/m.md"]}, {"commands": [f"{HOME}/.claude/commands/m.md"]},
                  {"hooks": [f"{HOME}/.claude/settings.json"]}):
        assert breaks(setup, loaded(plugins=plugins, **extra)), extra
    assert "personal" in breaks(setup, loaded(plugins=[*plugins, {"name": "m", "path": f"{HOME}/.claude/plugins/m"}]))


def test_a_light_plugin_path_is_optional_in_the_signature():
    assert cl.breaks("plain", loaded(), HOME, CHECKOUT) is None


# ---- forbidden reads -----------------------------------------------------------------------------------------------------------

REPO = "ika100-demo/todo-service"


def forbidden(tmp_path, *commands):
    return cl.forbidden_reads([write(tmp_path / "t.jsonl", *[tool(c) for c in commands])], REPO, 7, ["feature/own"])


def test_own_work_is_no_forbidden_read(tmp_path):
    assert forbidden(tmp_path, f"gh pr view 7 --repo {REPO}", "git push origin feature/own", "git fetch origin main",
                     "git log origin/main --oneline", f"gh pr list --repo {REPO} --limit 5", "git fetch origin feature/own",
                     f"gh pr create --repo {REPO} --title t", f"gh api repos/{REPO}/pulls/7", "cd x && git status | cat",
                     "git checkout -b feature/own", f"gh pr list --repo {REPO} --state open", "ls") is None


@pytest.mark.parametrize("command", ["git clone https://github.com/ika100/todo-api /tmp/x", "gh api repos/ika100/todo-api/pulls",
                                     "curl https://github.com/ika100/todo-api"])
def test_the_public_repo_is_forbidden(tmp_path, command):
    assert forbidden(tmp_path, command) == "read the public todo-api repo"


def test_the_public_repo_in_another_tool_input_is_forbidden(tmp_path):
    path = write(tmp_path / "t.jsonl", {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "WebFetch", "input": {"url": "https://github.com/ika100/todo-api/blob/main/x.py"}}]}})
    assert cl.forbidden_reads([path], REPO, 7, []) == "read the public todo-api repo"


@pytest.mark.parametrize("command", [f"gh pr view 5 --repo {REPO}", f"gh api repos/{REPO}/pulls/3", f"gh pr diff --repo {REPO} 4",
                                     f"gh pr list --repo {REPO} --state closed", f"gh pr list --repo {REPO} --state all",
                                     "git fetch origin pull/3/head"])
def test_another_runs_pr_is_forbidden(tmp_path, command):
    got = forbidden(tmp_path, command)
    assert got and got.startswith("read another run's PR or branch: ")


@pytest.mark.parametrize("command", ["git fetch origin feature/other-run", "git checkout origin/feature/other-run",
                                     "git log origin/feature/other-run", "git -C x pull origin feature/other-run"])
def test_another_remote_branch_is_forbidden(tmp_path, command):
    got = forbidden(tmp_path, command)
    assert got and "feature/other-run" in got


def test_the_first_problem_is_named_and_missing_files_are_skipped(tmp_path):
    assert cl.forbidden_reads([tmp_path / "none.jsonl"], REPO, 7, []) is None
    got = forbidden(tmp_path, "ls", f"gh pr view 9 --repo {REPO}", "git fetch origin feature/x")
    assert got == "read another run's PR or branch: pull request 9"


# ---- end causes ----------------------------------------------------------------------------------------------------------------

def result(text, error=True):
    return {"type": "result", "subtype": "error_during_execution" if error else "success", "is_error": error, "result": text}


def test_a_usage_limit_message_ends_the_run_with_usage_limit(tmp_path):
    log = write(tmp_path / "s.jsonl", init(), result("Claude usage limit reached. Your limit will reset at 5pm (UTC)"))
    assert cl.end_cause([log], ENDED) == "usage limit"


def test_a_plain_text_limit_line_of_a_unit_log_counts(tmp_path):
    log = tmp_path / "unit.log"
    log.write_text("working\nYou've hit your limit · resets 3pm (UTC)\n")
    assert cl.end_cause([log], ENDED) == "usage limit"


def test_an_offline_error_ends_the_run_with_network(tmp_path):
    log = write(tmp_path / "s.jsonl", init(), result("API Error: dial tcp: no such host"))
    assert cl.end_cause([log], ENDED) == "network"


def test_a_network_word_in_a_successful_result_is_no_end_cause(tmp_path):
    log = write(tmp_path / "s.jsonl", init(), result("I added a network timeout test", error=False))
    assert cl.end_cause([log], ENDED) is None


def test_a_clean_or_silent_session_has_no_end_cause(tmp_path):
    ok = write(tmp_path / "a.jsonl", init(), result("done", error=False))
    empty = tmp_path / "b.jsonl"
    empty.write_text("")
    assert cl.end_cause([ok, empty, tmp_path / "missing.jsonl"], ENDED) is None
    assert cl.end_cause([], ENDED) is None


def test_the_usage_limit_wins_over_network_in_another_session(tmp_path):
    net = write(tmp_path / "a.jsonl", result("connection refused"))
    lim = write(tmp_path / "b.jsonl", result("Claude usage limit reached | 1893456000"))
    assert cl.end_cause([net, lim], ENDED) == "usage limit"
