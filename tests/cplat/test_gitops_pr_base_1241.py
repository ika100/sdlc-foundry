"""#1241: a second gitops `--pr` command right after a first one cut its branch from the branch the first one left (its PR
still open), so the prod PR also carried the staging change. Every PR command starts from an up-to-date origin/main, keeps
the earlier branch, and refuses instead of carrying uncommitted changes or unpushed commits into its PR.

Real renderer on a hand-built gitops checkout with a bare origin; `gh` is a fake that prints a PR URL."""
import os
import subprocess

import pytest

import gitops
from core import PlatformError
from backup_fixtures import make_repo
from system_fixtures import tiny
from test_commands_114 import run
from waiting import with_prelude

SYS = "applications/shop/system.yaml"


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def clone(tmp_path_factory, monkeypatch):
    """The gitops checkout a command runs in, its bare origin, and a fake `gh`."""
    base = tmp_path_factory.mktemp("gitops-1241")
    repo = make_repo(base / "repo", tiny())
    origin = base / "origin.git"
    git(base, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "-u", "origin", "main")
    bin_dir = base / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(with_prelude("#!/bin/sh\necho https://github.com/acme/shop-gitops/pull/7\n"))
    (bin_dir / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return repo


def set_host(repo, env):
    return run("system", "set", "--env", env, "--host", f"{{component}}.{{system}}-{env}.localhost", "--pr", "--repo-dir", repo)


def changed_files(repo, rev):
    return git(repo, "diff", "--name-only", f"{rev}^", rev).splitlines()


def test_a_second_pr_command_branches_from_origin_main_not_from_the_first_pr(clone):
    assert set_host(clone, "staging") == 0
    assert git(clone, "branch", "--show-current") == "system/set-staging"     # its PR is open: the remote branch exists
    assert set_host(clone, "prod") == 0
    assert git(clone, "branch", "--show-current") == "system/set-prod"
    assert git(clone, "rev-parse", "system/set-prod^") == git(clone, "rev-parse", "origin/main")
    prod = git(clone, "diff", "origin/main", "system/set-prod", "--", SYS)
    assert "prod.localhost" in prod and "staging.localhost" not in prod
    assert all("staging" not in f for f in changed_files(clone, "system/set-prod"))
    assert git(clone, "rev-parse", "--verify", "-q", "refs/heads/system/set-staging")   # the earlier branch is kept
    assert git(clone, "status", "--porcelain") == ""


def test_main_moved_on_origin_is_the_base_of_the_next_pr(clone, tmp_path):
    assert set_host(clone, "staging") == 0
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", git(clone, "remote", "get-url", "origin"), str(other))
    (other / "README.md").write_text("merged elsewhere\n")
    git(other, "add", "README.md")
    git(other, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "elsewhere")
    git(other, "push", "-q", "origin", "main")
    assert set_host(clone, "prod") == 0
    assert git(clone, "rev-parse", "system/set-prod^") == git(other, "rev-parse", "HEAD")


def test_uncommitted_changes_on_another_branch_refuse_and_stay(clone, capsys):
    assert set_host(clone, "staging") == 0
    (clone / SYS).write_text((clone / SYS).read_text() + "# my note\n")
    capsys.readouterr()
    assert set_host(clone, "prod") != 0
    assert "uncommitted changes" in capsys.readouterr().err
    assert git(clone, "branch", "--show-current") == "system/set-staging"
    assert (clone / SYS).read_text().endswith("# my note\n")


def test_unpushed_commits_on_main_refuse_the_pr(clone, capsys):
    (clone / "notes.txt").write_text("local\n")
    git(clone, "add", "notes.txt")
    git(clone, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "local only")
    assert set_host(clone, "prod") != 0
    assert "commits origin/main lacks" in capsys.readouterr().err
    assert git(clone, "branch", "--show-current") == "main" and git(clone, "status", "--porcelain") == ""


def test_open_pr_refuses_a_branch_that_would_not_start_at_origin_main(clone):
    git(clone, "checkout", "-q", "-b", "elsewhere")
    (clone / "notes.txt").write_text("x\n")
    git(clone, "add", "notes.txt")
    git(clone, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "elsewhere")
    (clone / SYS).write_text((clone / SYS).read_text() + "# change\n")
    with pytest.raises(PlatformError, match="not at origin/main"):
        gitops.open_pr(clone, "system/set-prod", "chore(system): set prod host", "body")
    assert git(clone, "branch", "--show-current") == "elsewhere" and "system/set-prod" not in git(clone, "branch")
    assert git(clone, "status", "--porcelain") == ""


def test_a_dry_run_stays_on_its_branch(clone):
    assert set_host(clone, "staging") == 0
    assert run("system", "set", "--env", "prod", "--host", "{component}.{system}-prod.localhost", "--pr", "--dry-run",
               "--repo-dir", clone) == 0
    assert git(clone, "branch", "--show-current") == "system/set-staging"


def test_a_rerun_goes_on_with_the_open_pr_of_a_red_run_1784(clone):
    assert set_host(clone, "staging") == 0                      # the fake gh answers every `pr list` with PR 7: it is open
    git(clone, "checkout", "-q", "main")
    assert set_host(clone, "staging") == 0                      # raised "a branch named ... already exists" before
    assert git(clone, "branch", "--show-current") == "system/set-staging"
    assert git(clone, "rev-parse", "system/set-staging") == git(clone, "rev-parse", "origin/system/set-staging")


def test_a_remote_branch_without_an_open_pr_names_the_command_that_clears_it_1784(clone, capsys):
    git(clone, "push", "-q", "origin", "main:refs/heads/system/set-staging")
    (clone.parent / "bin" / "gh").write_text(with_prelude("#!/bin/sh\nexit 0\n"))
    assert set_host(clone, "staging") != 0
    assert "git push origin --delete system/set-staging" in capsys.readouterr().err
