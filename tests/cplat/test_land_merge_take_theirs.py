"""land_merge (spec 266, t1): `Unresolvable.paths`, `take_theirs` and `unsettled_paths` on real git repositories."""
import subprocess
from pathlib import Path

import pytest

import land_merge
from core import run

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run([*GIT, *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def commit(repo: Path, files: dict[str, str | None], msg: str) -> None:
    for name, text in files.items():
        if text is None:
            git(repo, "rm", "-q", name)
        else:
            (repo / name).write_text(text)
            git(repo, "add", name)
    git(repo, "commit", "-q", "-m", msg)


@pytest.fixture()
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "t")  # land_merge runs plain git: CI runners have no global identity
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "commit.gpgsign", "false")
    commit(r, {"f.txt": "base\n", "g.txt": "base\n", "keep.txt": "base\n"}, "base")
    git(r, "checkout", "-q", "-b", "feature")
    commit(r, {"f.txt": "feature\n", "g.txt": "feature\n"}, "feature")
    git(r, "checkout", "-q", "main")
    commit(r, {"f.txt": "main\n", "g.txt": None}, "main")
    git(r, "checkout", "-q", "feature")
    return r


def state(repo: Path) -> tuple[str, str, str]:
    return (git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain"),
            subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=repo, capture_output=True, text=True).stdout)


def test_a_hand_written_conflict_names_its_paths(repo):
    with pytest.raises(land_merge.Unresolvable) as e:
        land_merge.merge_base_into(repo, "main", run, label="feature")
    assert e.value.paths == ("f.txt", "g.txt") and "f.txt, g.txt" in str(e.value)


def test_a_refused_path_is_the_one_named(repo, monkeypatch):
    def refuse(repo, p, ctx, run):
        raise land_merge.land_resolve.Refused(f"{p} is refused")
    monkeypatch.setattr(land_merge.land_resolve, "handles", lambda p: p == "f.txt")
    monkeypatch.setattr(land_merge.land_resolve, "resolve", refuse)
    with pytest.raises(land_merge.Unresolvable) as e:
        land_merge.merge_base_into(repo, "main", run, label="feature", take_theirs=("g.txt",))
    assert e.value.paths == ("f.txt",)


def test_a_stop_that_is_not_a_path_conflict_has_no_paths():
    assert land_merge.Unresolvable("x").paths == ()


def test_take_theirs_takes_a_modified_path_and_removes_a_deleted_one(repo):
    lines = land_merge.merge_base_into(repo, "main", run, label="feature", take_theirs=("f.txt", "g.txt"))
    assert lines[0] == "took f.txt, g.txt from main"
    assert (repo / "f.txt").read_text() == "main\n" and not (repo / "g.txt").exists()
    assert git(repo, "status", "--porcelain") == "" and git(repo, "merge-base", "--is-ancestor", "main", "HEAD") == ""


def test_unsettled_paths_names_the_paths_and_leaves_the_checkout_as_it_was(repo):
    before = state(repo)
    assert land_merge.unsettled_paths(repo, "main", run) == ["f.txt", "g.txt"]
    assert state(repo) == before and before[2] == ""


def test_unsettled_paths_is_empty_when_the_branch_contains_the_base(repo):
    land_merge.merge_base_into(repo, "main", run, label="feature", take_theirs=("f.txt", "g.txt"))
    assert land_merge.unsettled_paths(repo, "main", run) == []


def test_unsettled_paths_refuses_a_dirty_tree(repo):
    (repo / "keep.txt").write_text("dirty\n")
    with pytest.raises(land_merge.PlatformError):
        land_merge.unsettled_paths(repo, "main", run)
