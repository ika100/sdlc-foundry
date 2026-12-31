"""A lock in the shared git dir is waited out for up to 30 s; a lock in another worktree's own git dir is no block (spec 270)."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import core
import gitlock
from core import PlatformError


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "init")
    return r


class _Proc:
    def __init__(self, code, err):
        self.returncode, self.stderr, self.stdout = code, err, ""


@pytest.mark.parametrize("name", ["refs/remotes/origin/main.lock", "packed-refs.lock"])
def test_a_shared_lock_blocks_twice_then_passes(repo, monkeypatch, name):
    common = repo / ".git"
    err = f"fatal: Unable to create '{common}/{name}': File exists."
    calls, slept = [], []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return _Proc(1, err) if len(calls) <= 2 else _Proc(0, "")

    monkeypatch.setattr(core.subprocess, "run", fake_run)
    monkeypatch.setattr(gitlock, "git_dir", lambda cwd: None)
    monkeypatch.setattr(core, "sleep", slept.append)
    core.run(["git", "fetch"], cwd=repo)
    assert len(calls) == 3 and slept == [1, 2]


def test_a_lock_held_longer_than_30_s_fails_with_the_original_error(repo, monkeypatch):
    err = f"fatal: Unable to create '{repo}/.git/packed-refs.lock': File exists."
    slept = []
    monkeypatch.setattr(core.subprocess, "run", lambda cmd, **kw: _Proc(1, err))
    monkeypatch.setattr(gitlock, "git_dir", lambda cwd: None)
    monkeypatch.setattr(core, "sleep", slept.append)
    with pytest.raises(PlatformError, match="packed-refs.lock"):
        core.run(["git", "fetch"], cwd=repo)
    assert sum(slept) <= gitlock.SHARED_LOCK_MAX_WAIT


def test_an_index_lock_in_another_worktree_does_not_block_this_one(repo, tmp_path):
    a, b = tmp_path / "wt-a", tmp_path / "wt-b"
    _git(repo, "worktree", "add", "-q", "-b", "unit-a", str(a))
    _git(repo, "worktree", "add", "-q", "-b", "unit-b", str(b))
    other = gitlock.git_dir(b)
    assert other is not None
    (other / "index.lock").write_text("")
    (a / "y").write_text("y")
    core.run(["git", "add", "-A"], cwd=a)
    assert "y" in core.run(["git", "ls-files"], cwd=a).stdout
    assert Path(other / "index.lock").exists()
