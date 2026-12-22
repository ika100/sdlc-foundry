"""A stale empty git index.lock no longer stops a build: core.run removes it and runs the git call once more (#1155)."""
from __future__ import annotations

import os
import subprocess
import time

import pytest

import core
import gitlock
from core import PlatformError


def _repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a").write_text("a")
    return tmp_path


def _lock(git_dir, age, content=""):
    lock = git_dir / "index.lock"
    lock.write_text(content)
    t = time.time() - age
    os.utime(lock, (t, t))
    return lock


def test_a_stale_empty_lock_is_removed_and_the_call_runs_again(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path)
    lock = _lock(repo / ".git", 120)
    monkeypatch.setattr(gitlock, "lock_held", lambda p: False)
    core.run(["git", "add", "-A"], cwd=repo)
    assert not lock.exists()
    assert "a" in core.run(["git", "ls-files"], cwd=repo).stdout
    assert capsys.readouterr().err.count("removed the stale empty") == 1


@pytest.mark.parametrize("age,content,held", [(1, "", False), (120, "x", False), (120, "", True)],
                         ids=["fresh", "non-empty", "held"])
def test_a_fresh_non_empty_or_held_lock_stays(tmp_path, monkeypatch, age, content, held):
    repo = _repo(tmp_path)
    lock = _lock(repo / ".git", age, content)
    monkeypatch.setattr(gitlock, "lock_held", lambda p: held)
    with pytest.raises(PlatformError, match="exit 128"):
        core.run(["git", "add", "-A"], cwd=repo)
    assert lock.exists() and lock.read_text() == content


def test_a_lock_that_comes_back_is_retried_only_once(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    lock = _lock(repo / ".git", 120)
    calls = []

    def held(p):
        calls.append(p)
        return False

    real_remove = gitlock.remove

    def remove_and_recreate(p, cmd):
        real_remove(p, cmd)
        _lock(repo / ".git", 120)

    monkeypatch.setattr(gitlock, "lock_held", held)
    monkeypatch.setattr(gitlock, "remove", remove_and_recreate)
    with pytest.raises(PlatformError, match="exit 128"):
        core.run(["git", "add", "-A"], cwd=repo)
    assert len(calls) == 1 and lock.exists()


def test_a_linked_worktree_lock_is_cleared(tmp_path, monkeypatch):
    """The builds stopped on `.git/worktrees/<name>/index.lock` of a task worktree."""
    repo = _repo(tmp_path / "main")
    core.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init"], cwd=repo)
    wt = tmp_path / "wt"
    core.run(["git", "worktree", "add", "-q", "-b", "t3", str(wt)], cwd=repo)
    lock = _lock(repo / ".git" / "worktrees" / "wt", 120)
    monkeypatch.setattr(gitlock, "lock_held", lambda p: False)
    (wt / "b").write_text("b")
    core.run(["git", "-C", str(wt), "add", "b"])
    assert not lock.exists()


def test_without_lsof_a_running_git_process_counts_as_holding(tmp_path, monkeypatch):
    lock = _lock(tmp_path, 120)
    monkeypatch.setattr(gitlock.shutil, "which", lambda name: None)
    monkeypatch.setattr(gitlock, "_git_running", lambda: True)
    assert gitlock.lock_held(lock)
    monkeypatch.setattr(gitlock, "_git_running", lambda: False)
    assert not gitlock.lock_held(lock)


@pytest.mark.skipif(not __import__("shutil").which("lsof"), reason="needs lsof")
def test_lsof_sees_an_open_lock(tmp_path):
    lock = _lock(tmp_path, 120)
    assert not gitlock.lock_held(lock)
    with open(lock):
        assert gitlock.lock_held(lock)


def test_clear_removes_an_empty_lock_no_live_git_holds(tmp_path, monkeypatch, capsys):
    """#1605: a command cplat killed leaves an empty lock; it goes at once, whatever its age."""
    repo = _repo(tmp_path)
    lock = _lock(repo / ".git", 1)
    monkeypatch.setattr(gitlock, "git_active_in", lambda p: False)
    monkeypatch.setattr(gitlock, "lock_held", lambda p: False)
    assert gitlock.clear(repo, "command killed") is True
    assert not lock.exists() and "removed the stale empty" in capsys.readouterr().err


@pytest.mark.parametrize("content,active", [("", True), ("x", False)], ids=["live-git", "non-empty"])
def test_clear_leaves_a_held_or_non_empty_lock_and_says_so(tmp_path, monkeypatch, capsys, content, active):
    repo = _repo(tmp_path)
    lock = _lock(repo / ".git", 600, content)
    monkeypatch.setattr(gitlock, "git_active_in", lambda p: active)
    monkeypatch.setattr(gitlock, "lock_held", lambda p: False)
    assert gitlock.clear(repo, "before a git write") is False
    assert lock.exists() and "left alone" in capsys.readouterr().err


def test_clear_without_a_lock_or_repository_does_nothing(tmp_path):
    assert gitlock.clear(tmp_path / "nowhere", "x") is False
    assert gitlock.clear(_repo(tmp_path), "x") is False


def test_stop_clears_the_lock_a_killed_command_left(tmp_path, monkeypatch):
    import quiet_limit
    repo = _repo(tmp_path)
    lock = _lock(repo / ".git", 1)
    monkeypatch.setattr(gitlock, "git_active_in", lambda p: False)
    monkeypatch.setattr(gitlock, "lock_held", lambda p: False)
    proc = quiet_limit.start(["sleep", "30"], cwd=repo, out=subprocess.DEVNULL, env=dict(os.environ))
    quiet_limit.stop(proc)
    assert not lock.exists()
