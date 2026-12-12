"""Journey 41 (fix 8): `cplat spec new --branch <prefix>` cuts the spec's branch from a freshly fetched origin/main, so a pin
merged on GitHub a moment before does not leave the spec PR behind main (`spec land` updated it and waited for CI twice)."""
import subprocess

import pytest

import spec
from support_183 import commit_all, fake_gh, git, world


@pytest.fixture(autouse=True)
def no_shape(monkeypatch):
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)


def sha(repo, ref):
    return subprocess.run(["git", "rev-parse", ref], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def current(repo):
    return subprocess.run(["git", "branch", "--show-current"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def merged_elsewhere(tmp_path):
    """A commit lands on origin/main from another clone after `repo` last fetched: its local main is stale."""
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(tmp_path / "origin.git"), str(other))
    (other / "pin.txt").write_text("v2\n")
    commit_all(other, "pin")
    git(other, "push", "-q", "origin", "main")
    return sha(other, "HEAD")


def test_the_spec_branch_starts_at_the_fresh_origin_main_not_the_stale_local_one(tmp_path, monkeypatch, capsys):
    repo = world(tmp_path, main_specs=("175-base",))
    git(repo, "switch", "-q", "main")
    fake_gh(tmp_path, monkeypatch, prs={})
    pinned = merged_elsewhere(tmp_path)
    assert spec.main(["--repo", str(repo), "new", "--no-shape", "--branch", "feature/", "Fresh feature"]) == 0
    out = capsys.readouterr().out
    assert current(repo) == "feature/176-fresh-feature"
    assert sha(repo, "HEAD") == pinned and (repo / "pin.txt").is_file()
    assert sha(repo, "main") != pinned                                     # local main itself is left alone
    assert out.splitlines()[0] == "docs/specs/176-fresh-feature/spec.md"
    assert "branch: created feature/176-fresh-feature from origin/main, fetched now" in out
    assert (repo / "docs" / "specs" / "176-fresh-feature" / "spec.md").is_file()


def test_without_an_origin_the_branch_starts_at_head(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "solo"
    git(tmp_path, "init", "-q", "-b", "main", str(repo))
    (repo / "README.md").write_text("x\n")
    commit_all(repo, "init")
    fake_gh(tmp_path, monkeypatch, prs={})
    assert spec.main(["--repo", str(repo), "new", "--no-shape", "--branch", "docs/spec-", "Solo"]) == 0
    assert current(repo) == "docs/spec-001-solo" and sha(repo, "HEAD") == sha(repo, "main")
    assert "from HEAD (no origin)" in capsys.readouterr().out


def test_without_branch_nothing_is_switched(tmp_path, monkeypatch, capsys):
    repo = world(tmp_path, main_specs=("175-base",))
    fake_gh(tmp_path, monkeypatch, prs={})
    assert spec.main(["--repo", str(repo), "new", "--no-shape", "Fresh feature"]) == 0
    assert current(repo) == "feature/y" and "branch:" not in capsys.readouterr().out
