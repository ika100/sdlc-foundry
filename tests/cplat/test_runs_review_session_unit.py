"""Spec 287, t2: the reviewer session on a copy of the run's transcripts (unit tests with the fake `claude`)."""
import json
from pathlib import Path

import pytest

import runs_usage
from review_world import OTHER, SID, Reviewer, seed_transcripts, session_mod

STEPS = [{"name": "build", "started_at": "2026-10-24T10:00:00Z", "ended_at": "2026-10-24T10:30:00Z"}]


def entry(**over):
    base = {"run_id": "r1", "kind": "benchmark", "mode": "headless", "outcome": "failed", "sessions": [SID], "steps": STEPS,
            "facts": {"grade": "1 failing"}}
    base.update(over)
    return base


@pytest.fixture()
def world(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr(runs_usage, "projects_root", lambda: projects)
    monkeypatch.setenv("GH_TOKEN", "ghp_abcdefghijklmnopqrstuvwxyz0123456789")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "outer")
    monkeypatch.setenv("CPLAT_RUN_ID", "outer-run")
    seed_transcripts(projects)
    return Reviewer(tmp_path, monkeypatch)


def test_valid_answer_is_accepted(world):
    got = session_mod.review_session(entry(), "haiku")
    assert isinstance(got, session_mod.Accepted)
    assert (got.klass, got.evidence, got.tokens, got.cost_usd) == ("wrong-result", f"{SID} unphased", 15, 0.02)


def test_command_and_environment(world):
    session_mod.review_session(entry(), "haiku")
    (seen,) = world.calls
    argv = seen["argv"]
    assert argv[argv.index("--tools") + 1] == "Read,Grep,Glob"
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert "--strict-mcp-config" in argv and argv[argv.index("--model") + 1] == "haiku"
    assert not {"GH_TOKEN", "GITHUB_TOKEN", "CLAUDE_CODE_SESSION_ID", "CPLAT_RUN_ID"} & set(seen["env"])
    prompt = argv[argv.index("-p") + 1]
    assert SID in prompt and "build: 2026-10-24T10:00:00Z" in prompt and "platform-defect" in prompt
    assert prompt.rstrip().endswith("}")        # the reply schema comes last


def test_copy_holds_only_transcripts_and_is_removed(world):
    session_mod.review_session(entry(), "haiku")
    (seen,) = world.calls
    files = seen["files"]
    assert f"{SID}.jsonl" in files and any("/subagents/" in f for f in files)
    assert all(f.startswith(SID) and (f.endswith(".jsonl") or f.endswith(".meta.json")) for f in files)
    assert not Path(seen["cwd"]).exists()


@pytest.mark.parametrize("over", [{"sessions": []}, {"sessions": ["cccccccc-0000-0000-0000-000000000000"]}])
def test_nothing_to_read_starts_no_process(world, over):
    got = session_mod.review_session(entry(**over), "haiku")
    assert isinstance(got, session_mod.Unreviewable) and world.calls == []


@pytest.mark.parametrize("answer, message", [
    ({"klass": "nonsense"}, 'class "nonsense" is not a cause class'),
    ({"session": OTHER}, f"session {OTHER} is not one of the run's sessions"),
    ({"step": "deploy"}, 'step "deploy" is not a phase or stage of the run'),
    ({"step": ""}, "no evidence pointer"),
    ({"finding": ""}, "no finding"),
])
def test_bad_answers_are_rejected(world, answer, message):
    world.answer(**answer)
    got = session_mod.review_session(entry(), "haiku")
    assert got == session_mod.Rejected(message)


def test_reply_without_object_is_rejected(world):
    world.reply("I could not decide.")
    assert session_mod.review_session(entry(), "haiku") == session_mod.Rejected("the answer holds no review object")


def test_finding_is_redacted_then_cut(world):
    world.answer(finding="GH_TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123456789 and Authorization: Bearer abcdefgh12345678 " + "x" * 400)
    got = session_mod.review_session(entry(), "haiku")
    assert isinstance(got, session_mod.Accepted) and len(got.finding) <= 300
    assert "ghp_" not in got.finding and "abcdefgh12345678" not in got.finding


def test_rejection_never_echoes_a_secret(world):
    world.answer(klass="Bearer abcdefgh12345678")
    got = session_mod.review_session(entry(), "haiku")
    assert isinstance(got, session_mod.Rejected) and "abcdefgh12345678" not in got.why


def test_timeout_and_login_and_crash_fail(world):
    world.hang = True
    assert session_mod.review_session(entry(), "haiku", timeout_s=600) == session_mod.Failed("reviewer timed out after 10 min")
    world.hang = False
    world.fail_with("login")
    got = session_mod.review_session(entry(), "haiku")
    assert isinstance(got, session_mod.Failed) and got.why.startswith("no Claude credential: ")
    world.fail_with("crash")
    got = session_mod.review_session(entry(), "haiku")
    assert got.why.startswith("reviewer failed: ") and "boom" in got.why


def test_claude_not_installed(world, monkeypatch, tmp_path):
    monkeypatch.setenv("CPLAT_CLAUDE", str(tmp_path / "missing" / "claude"))
    assert session_mod.review_session(entry(), "haiku") == session_mod.Failed("claude is not installed")


def test_result_is_json_object(world):
    world.reply(json.dumps({"class": "slow", "session": SID, "step": "build", "finding": "ok"}))
    assert session_mod.review_session(entry(), "haiku").klass == "slow"
