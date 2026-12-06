"""#1173: a platform update keeps the repo's .gitignore entries, never commits what the repo ignored, prints an undo that keeps
local data, and names a self-hosted runs-on that the template's ci.yml dropped.

Every update test fakes `update.render_baseline` (CI checkouts may have no tags), as in test_update_lost.py.
"""
import json
import subprocess

import pytest

import update
import updatesafety

NAME = "upd-1173"
NEW = ("scripts/gate.sh", ".github/workflows/specs.yml")
DATA = {"app/data/cache.json": "{}\n", "app/data/deep/prices.csv": "a,b\n", "app/tests/demo.db": "SQLite format 3\n"}


def git(repo, *a, check=True):
    return subprocess.run(["git", *a], cwd=repo, text=True, capture_output=True, check=check).stdout.strip()


def commit(repo, msg="own changes"):
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg)


def write(repo, files):
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)


@pytest.fixture()
def repo(tmp_path, new_service):
    """A rendered go service on main that ignores its local data (the stock-manager layout) and has the data on disk."""
    new_service([NAME, "desc", "--type", "service", "--lang", "go", "--no-github", "--skip-tasks", "--dir", str(tmp_path), "--org", "acme"])
    r = tmp_path / NAME
    if git(r, "symbolic-ref", "--short", "HEAD") != "main":
        git(r, "branch", "-M", "main")
    (r / ".platform-version").write_text("platform: 4.2.1\nshape: service-go\nref: main\n")
    gi = r / ".gitignore"
    gi.write_text(gi.read_text() + "\n# our data\napp/data/\nprototype/data/\napp/tests/demo.db\n")
    commit(r, "old stamp, own ignores")
    write(r, DATA)
    assert git(r, "status", "--porcelain") == ""
    return r


def go(repo, monkeypatch, capsys):
    monkeypatch.setattr(update, "render_baseline", lambda *a, **k: None)
    capsys.readouterr()
    assert update.main(["--repo", str(repo), "--skip-tasks", "--json", "--migrate"]) == 0
    return json.loads(capsys.readouterr().out)


def tracked(repo):
    return set(git(repo, "ls-files").splitlines())


# ---------------- item 1: the repo's .gitignore entries are kept ----------------

def test_merge_gitignore_keeps_the_repos_entries_below_the_template():
    merged, kept = updatesafety.merge_gitignore("# mine\n.venv/\napp/data/\n!keep.db\napp/data/\n", ".venv/\n*.log\n")
    assert kept == ["app/data/", "!keep.db"]
    assert merged.startswith(".venv/\n*.log\n") and merged.endswith(updatesafety.KEPT_HEADER + "\napp/data/\n!keep.db\n")
    assert updatesafety.merge_gitignore(merged, ".venv/\n*.log\n")[0] == merged      # a second update changes nothing
    assert updatesafety.merge_gitignore(".venv/\n", ".venv/\n*.log\n") == (".venv/\n*.log\n", [])


def test_update_keeps_the_repos_ignore_entries_and_commits_no_local_data(repo, monkeypatch, capsys):
    out = go(repo, monkeypatch, capsys)
    text = (repo / ".gitignore").read_text()
    for entry in ("app/data/", "prototype/data/", "app/tests/demo.db"):
        assert entry in text.splitlines()
    assert out["gitignore"]["kept"] == ["app/data/", "prototype/data/", "app/tests/demo.db"]
    assert any(d.startswith("kept in .gitignore: app/data/") for d in out["did"])
    assert not tracked(repo) & set(DATA) and not [e for e in out["lost"] if e["file"] == ".gitignore"]
    assert git(repo, "status", "--porcelain") == ""


# ---------------- item 1: the safety net ----------------

def test_the_commit_leaves_out_files_the_old_gitignore_ignored(repo, monkeypatch, capsys):
    monkeypatch.setattr(updatesafety, "merge_gitignore_file", lambda *a: [])   # the template's .gitignore replaced the repo's
    out = go(repo, monkeypatch, capsys)
    assert "app/data/" not in (repo / ".gitignore").read_text()
    assert not tracked(repo) & set(DATA)
    assert out["gitignore"]["left_out"] == sorted(DATA)
    assert all((repo / rel).is_file() for rel in DATA)                         # unstaged, still on disk
    note = next(s for s in out["next"] if s.startswith("left 3 file(s) out of the commit"))
    assert "app/tests/demo.db" in note


# ---------------- item 2: an undo that keeps local data, run for real ----------------

def run_undo(repo, cmd):
    subprocess.run(["bash", "-c", "set -e; " + cmd], cwd=repo, check=True, capture_output=True, text=True)


def test_the_printed_undo_restores_main_and_keeps_ignored_files(repo, monkeypatch, capsys):
    for rel in NEW:                                                             # a 4.x repo lacks files the template adds
        (repo / rel).unlink()
    commit(repo, "an older skeleton")
    main_files = tracked(repo)
    main_head = git(repo, "rev-parse", "HEAD")
    out = go(repo, monkeypatch, capsys)
    branch = git(repo, "symbolic-ref", "--short", "HEAD")
    added = set(git(repo, "diff", "--name-only", "--diff-filter=A", "HEAD~1", "HEAD").splitlines())
    assert branch != "main" and set(NEW) <= added and len(out["undo"]) == 1
    run_undo(repo.parent, out["undo"][0])                                       # it cd's into the repo itself
    assert git(repo, "symbolic-ref", "--short", "HEAD") == "main" and git(repo, "rev-parse", "HEAD") == main_head
    assert branch not in git(repo, "branch", "--list")
    assert all((repo / rel).read_text() == text for rel, text in DATA.items())  # ignored data survives
    assert not any((repo / p).exists() for p in added)                         # the template's new files are gone
    assert tracked(repo) == main_files and git(repo, "status", "--porcelain") == ""


def test_the_undo_keeps_data_even_when_an_old_update_commit_tracked_it(tmp_path):
    """The stock-manager branch: made before this fix, its commit tracks the ignored data. The old undo deletes the data."""
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    write(r, {".gitignore": "app/data/\n", "ci.yml": "old\n", "gone.txt": "x\n"})
    commit(r, "main")
    write(r, {"app/data/db.sqlite": "local\n"})
    git(r, "checkout", "-q", "-b", "chore/platform-update-x")
    write(r, {".gitignore": ".venv/\n", "ci.yml": "new\n", "scripts/gate.sh": "#!/bin/sh\n"})
    (r / "gone.txt").unlink()
    commit(r, "update")
    assert "app/data/db.sqlite" in tracked(r)
    copy = tmp_path / "copy"
    subprocess.run(["cp", "-R", str(r), str(copy)], check=True)
    run_undo(copy, "git checkout main && git branch -D chore/platform-update-x")   # the undo before #1173
    assert not (copy / "app/data/db.sqlite").exists()

    run_undo(tmp_path, updatesafety.safe_undo(r, "main", "chore/platform-update-x", True))
    assert (r / "app/data/db.sqlite").read_text() == "local\n"
    assert not (r / "scripts/gate.sh").exists() and (r / "ci.yml").read_text() == "old\n" and (r / "gone.txt").is_file()
    assert git(r, "symbolic-ref", "--short", "HEAD") == "main" and git(r, "branch", "--list").split() == ["*", "main"]
    assert git(r, "status", "--porcelain") == ""


def test_the_undo_on_a_branch_the_update_did_not_create_keeps_the_branch(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "work")
    write(r, {"a.txt": "a\n"})
    commit(r, "base")
    write(r, {"a.txt": "b\n", "new.txt": "n\n"})
    commit(r, "update")
    undo = updatesafety.safe_undo(r, "work", "work", False)
    assert "branch -D" not in undo and "reset --hard" not in undo
    run_undo(tmp_path, undo)
    assert (r / "a.txt").read_text() == "a\n" and not (r / "new.txt").exists() and git(r, "status", "--porcelain") == ""


# ---------------- item 4: a dropped self-hosted runs-on is named ----------------

OLD_CI = "jobs:\n  test:\n    runs-on: lan-stock\n  lint:\n    runs-on: [self-hosted, lan-stock]\n  m:\n    runs-on: ${{ matrix.os }}\n"


def test_dropped_runs_on_names_only_the_repos_own_runners():
    new = "jobs:\n  test:\n    runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}\n"
    assert updatesafety.dropped_runs_on(OLD_CI, new) == ["lan-stock", ["self-hosted", "lan-stock"]]
    assert updatesafety.dropped_runs_on("jobs:\n  t:\n    runs-on: ubuntu-latest\n", new) == []
    note = updatesafety.runs_on_note(["lan-stock"], new)
    assert "runs-on: lan-stock" in note and "gh variable set CI_RUNNER --body lan-stock" in note


def test_the_replaced_ci_note_names_the_dropped_runs_on(repo, monkeypatch, capsys):
    ci = repo / ".github" / "workflows" / "ci.yml"
    ci.write_text(ci.read_text().replace("${{ vars.CI_RUNNER || 'ubuntu-latest' }}", "lan-stock"))
    commit(repo, "self-hosted")
    out = go(repo, monkeypatch, capsys)
    assert "lan-stock" not in ci.read_text() and out["dropped_runs_on"] == ["lan-stock"]
    line = next(s for s in out["next"] if s.startswith("replaced .github/workflows/ci.yml"))
    assert "runs-on: lan-stock" in line and "gh variable set CI_RUNNER --body lan-stock" in line
