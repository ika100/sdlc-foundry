"""#1707: a merged ship's red-tests unit is done when the local feature branch is gone."""
from __future__ import annotations

import subprocess

import units


def _g(root, *a):
    return subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def _commit(root, msg):
    _g(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", msg)


def _repo(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    _g(root, "init", "-q", "-b", "main")
    _commit(root, "init")
    return root


def test_feature_head_falls_back_to_the_remote_branch(tmp_path):
    root = _repo(tmp_path)
    sha = _g(root, "rev-parse", "HEAD")
    _g(root, "update-ref", "refs/remotes/origin/feature/001-x", sha)
    _commit(root, "more")
    assert units.feature_head(root, "001-x") == sha          # not HEAD
    assert units.feature_head(root, "002-none") == _g(root, "rev-parse", "HEAD")


def test_merged_ship_counts_red_tests_done(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    monkeypatch.setattr(units, "_ship_state", lambda repo: {"phase": "done", "merge_sha": "abc"})
    sha, why = units._evaluate(root, "ship", "001-x", "red-tests")
    assert sha and why == ""
