"""testdiff_rename.judge: a frozen test that only follows paths `main` renamed (spec 269, AC-269.5)."""

import subprocess

import pytest
import testdiff_rename


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True, capture_output=True)


def commit(root, msg):
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    for f in ("templates/a/x.txt", "templates/a/sub/y.txt", "keep/z.txt"):
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"content of {f}\n")
    red = commit(tmp_path, "red")
    return tmp_path, red


def move(root, old, new):
    (root / new).parent.mkdir(parents=True, exist_ok=True)
    git(root, "mv", old, new)
    commit(root, f"move {old}")


def test_file_rename_is_accepted(repo):  # AC-269.5
    root, red = repo
    move(root, "keep/z.txt", "keep/w.txt")
    assert testdiff_rename.judge(root, red, "open('keep/z.txt')", "open('keep/w.txt')") == "path renamed on main: keep/z.txt -> keep/w.txt"


def test_folder_rename_is_accepted_through_its_files(repo):  # AC-269.5
    root, red = repo
    move(root, "templates/a/x.txt", "templates/b/x.txt")
    move(root, "templates/a/sub/y.txt", "templates/b/sub/y.txt")
    got = testdiff_rename.judge(root, red, "ls templates/a/sub and templates/a", "ls templates/b/sub and templates/b")
    assert got is not None and got.startswith("path renamed on main: ")
    assert "templates/a -> templates/b" in got


def test_a_rename_not_on_main_is_refused(repo):  # AC-269.5
    root, red = repo
    move(root, "keep/z.txt", "keep/w.txt")
    assert testdiff_rename.judge(root, red, "open('templates/a/x.txt')", "open('templates/b/x.txt')") is None


def test_an_old_path_still_present_on_main_is_refused(repo):  # AC-269.5
    root, red = repo
    move(root, "keep/z.txt", "keep/w.txt")
    (root / "keep").mkdir(exist_ok=True)
    (root / "keep/z.txt").write_text("back\n")
    commit(root, "old path is back")
    assert testdiff_rename.judge(root, red, "open('keep/z.txt')", "open('keep/w.txt')") is None


def test_another_change_beside_the_rename_is_refused(repo):  # AC-269.5
    root, red = repo
    move(root, "keep/z.txt", "keep/w.txt")
    assert testdiff_rename.judge(root, red, "open('keep/z.txt') == 1", "open('keep/w.txt') == 2") is None


def test_a_longer_name_sharing_the_prefix_is_not_replaced(repo):  # AC-269.5
    root, red = repo
    move(root, "keep/z.txt", "keep/w.txt")
    assert testdiff_rename.judge(root, red, "keep/z.txt.bak", "keep/w.txt.bak") is None


def test_no_main_branch_gives_none(tmp_path):  # AC-269.5
    assert testdiff_rename.judge(tmp_path, "deadbeef", "a", "b") is None
