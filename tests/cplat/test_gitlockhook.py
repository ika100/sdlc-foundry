"""The gitlock hook clears a stale empty index.lock before an unattended agent's own git write (#1832)."""
from __future__ import annotations

import subprocess

import pytest

import gitlock
import gitlockhook

UNIT = {"CPLAT_UNIT": "u1"}


def _repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def _event(repo, command="git add -A", tool="Bash"):
    return {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(repo)}


@pytest.fixture
def idle(monkeypatch):
    monkeypatch.setattr(gitlock, "git_active_in", lambda cwd: False)
    monkeypatch.setattr(gitlock, "lock_held", lambda p: False)


def test_a_stale_lock_is_removed_and_said(tmp_path, idle, capsys):
    repo = _repo(tmp_path)
    lock = repo / ".git" / "index.lock"
    lock.write_text("")
    assert gitlockhook.handle(_event(repo, "git add -A && git commit -s -m x"), UNIT)
    assert not lock.exists()
    assert "removed the stale empty" in capsys.readouterr().err


def test_a_lock_held_by_a_live_git_stays(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path)
    lock = repo / ".git" / "index.lock"
    lock.write_text("")
    monkeypatch.setattr(gitlock, "git_active_in", lambda cwd: True)
    assert not gitlockhook.handle(_event(repo), UNIT)
    assert lock.exists()
    assert "held by a live git process" in capsys.readouterr().err


def test_a_non_empty_lock_stays(tmp_path, idle, capsys):
    repo = _repo(tmp_path)
    lock = repo / ".git" / "index.lock"
    lock.write_text("x")
    assert not gitlockhook.handle(_event(repo), UNIT)
    assert lock.exists()
    assert "not empty" in capsys.readouterr().err


@pytest.mark.parametrize("event_kw,env", [
    ({"command": "git status"}, UNIT),
    ({"command": "ls"}, UNIT),
    ({"tool": "Write"}, UNIT),
    ({}, {}),
], ids=["read-only git", "no git", "other tool", "attended"])
def test_other_calls_are_left_alone(tmp_path, idle, event_kw, env):
    repo = _repo(tmp_path)
    lock = repo / ".git" / "index.lock"
    lock.write_text("")
    assert not gitlockhook.handle(_event(repo, **event_kw), env)
    assert lock.exists()


@pytest.mark.parametrize("cmd", ["git -C /x commit -s -m y", "cd a; git add f", "(git add .)"])
def test_write_commands_are_recognised(cmd):
    assert gitlockhook.writes_index(cmd)
