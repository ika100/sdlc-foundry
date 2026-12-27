"""#1395: no test moves the checkout the suite runs from.

A restarted dispatch world imports `dispatch_platform` afresh; the fresh module must not see the launcher's platform checkout, or
a unit start moves that checkout to origin/main. The guard (`checkoutguard`) reads HEAD from git's files: it must agree with git."""
import subprocess

import checkoutguard
from dispatch_world import World


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_a_restarted_dispatch_world_hides_the_launcher_checkout_issue_1395(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    try:
        w.restart()
        w.run("status")
        import dispatch_platform
        assert dispatch_platform.LAUNCHER is None
    finally:
        w.close()


def test_the_guard_reads_head_as_git_does_issue_1395(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "one")
    sha = git(repo, "rev-parse", "HEAD")
    assert checkoutguard.head(repo) == ("refs/heads/main", sha)
    git(repo, "pack-refs", "--all")
    assert checkoutguard.head(repo) == ("refs/heads/main", sha)
    git(repo, "worktree", "add", "-q", "--detach", str(tmp_path / "wt"))
    assert checkoutguard.head(tmp_path / "wt") == ("", sha)
    git(tmp_path / "wt", "switch", "-q", "-c", "side")
    assert checkoutguard.head(tmp_path / "wt") == ("refs/heads/side", sha)
    assert checkoutguard.head(tmp_path / "none") is None


def test_the_guard_names_the_files_that_differ_issue_1641(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "old.txt").write_text("x")
    before = checkoutguard.tree(repo)
    (repo / "old.txt").unlink()
    (repo / "left-behind.json").write_text("{}")
    assert checkoutguard.changed(before, checkoutguard.tree(repo)) == "new: ?? left-behind.json; gone: ?? old.txt"
    many = "".join(f"?? f{n}\n" for n in range(12))
    assert checkoutguard.changed("", many).endswith("?? f9; and 2 more")
