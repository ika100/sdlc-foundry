"""Unit tests of `headless.gitops_edit_dirs` (spec 279, AC-279.6)."""
from __future__ import annotations

from pathlib import Path

import gitops_cover
import headless


def test_the_gitops_root_is_made_and_returned(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    repo = tmp_path / "clone"
    repo.mkdir()
    (repo / ".git").mkdir()
    dirs = headless.gitops_edit_dirs(repo)
    assert dirs == [str(gitops_cover.gitops_root(repo))]
    assert Path(dirs[0]).is_dir()


def test_calling_it_twice_keeps_the_same_folder(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    repo = tmp_path / "clone"
    (repo / ".git").mkdir(parents=True)
    assert headless.gitops_edit_dirs(repo) == headless.gitops_edit_dirs(repo)
