"""answer_records (spec 275): the answer-commit ledger, the spec for answers and the trusted Changelog answers."""
import subprocess
from pathlib import Path

import pytest

import answer_records as ar

SPEC = "007-thing"
SPEC_MD = f"docs/specs/{SPEC}/spec.md"
SLUG = "acme/widgets"


def line(day: str, text: str) -> str:
    return f'- {day} answer to the stop of spec-007.1 approved by the user: "{text}"\n'


def git(root: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def commit(root: Path, message: str, append: str | None = None) -> str:
    if append is not None:
        with (root / SPEC_MD).open("a") as fh:
            fh.write(append)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message, "--allow-empty")
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.delenv("CPLAT_ANSWER_COMMITS", raising=False)
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    root = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    git(root, "remote", "add", "origin", str(origin))
    (root / SPEC_MD).parent.mkdir(parents=True)
    (root / SPEC_MD).write_text("# spec\n\n## Changelog\n\n")
    commit(root, "docs: spec")
    git(root, "push", "-q", "-u", "origin", "main")
    git(root, "remote", "set-head", "origin", "main")
    git(root, "checkout", "-q", "-b", f"feature/{SPEC}")
    return root


def slug_of(root: Path) -> str | None:
    import testdiff_defer
    return testdiff_defer.repo_slug(root)


# ---------------- ledger ----------------

def test_record_entries_and_answered(repo):
    ar.record(SLUG, SPEC, "a" * 40, "u1", "yes", file="t/a.py", sha256="1" * 64)
    ar.record(SLUG, SPEC, "b" * 40, "u1", "again", file="t/a.py")
    ar.record(SLUG, SPEC, "c" * 40, "u1", "no file")
    ar.record(SLUG, "008-other", "d" * 40, "u2", "other")
    assert [e["commit"] for e in ar.entries(SLUG, SPEC)] == ["a" * 40, "b" * 40, "c" * 40]
    assert ar.entries(SLUG, SPEC)[0]["sha256"] == "1" * 64
    assert ar.entries("x/y", SPEC) == []
    got = ar.answered(SLUG, SPEC)
    assert list(got) == ["t/a.py"] and [e["text"] for e in got["t/a.py"]] == ["yes", "again"]


def test_commits_merge_the_environment_and_drop_junk(repo, monkeypatch):
    ar.record(SLUG, SPEC, "a" * 40, "u", "t")
    monkeypatch.setenv("CPLAT_ANSWER_COMMITS", f"{'a' * 40},abcdef1\n{'b' * 40}  nothex,ABCDEF1,abc12,{'c' * 41},")
    assert ar.commits(SLUG, SPEC) == ["a" * 40, "abcdef1", "b" * 40]


# ---------------- default_ref ----------------

def test_default_ref_origin_head_then_main_then_none(repo):
    assert ar.default_ref(repo) == "refs/remotes/origin/main"
    git(repo, "remote", "set-head", "origin", "-d")
    assert ar.default_ref(repo) == "refs/remotes/origin/main"
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    assert ar.default_ref(repo) == "main"
    git(repo, "branch", "-m", "main", "other")
    assert ar.default_ref(repo) is None


# ---------------- trusted_answers ----------------

def test_a_line_on_the_default_branch_is_trusted(repo):
    git(repo, "checkout", "-q", "main")
    commit(repo, "docs: answer", line("2026-12-01", "yes on main"))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", f"feature/{SPEC}")
    git(repo, "merge", "-q", "main")
    assert ar.trusted_answers(repo, SPEC) == ["yes on main"]


def test_a_line_a_recorded_commit_added_is_trusted_newest_first(repo):
    c1 = commit(repo, "docs(spec): answer 1", line("2026-12-01", "first"))
    c2 = commit(repo, "docs(spec): answer 2", line("2026-12-02", "second"))
    ar.record(slug_of(repo), SPEC, c1, "u", "first")
    ar.record(slug_of(repo), SPEC, c2, "u", "second")
    assert ar.trusted_answers(repo, SPEC) == ["second", "first"]


def test_a_line_the_branch_added_itself_is_not_trusted(repo):
    c1 = commit(repo, "docs(spec): answer", line("2026-12-01", "recorded"))
    commit(repo, "docs(spec): own line", line("2026-12-02", "own"))
    ar.record(slug_of(repo), SPEC, c1, "u", "recorded")
    assert ar.trusted_answers(repo, SPEC) == ["recorded"]


def test_a_recorded_commit_that_is_no_ancestor_of_head_is_not_trusted(repo):
    git(repo, "checkout", "-q", "-b", "side")
    stray = commit(repo, "docs(spec): stray", line("2026-12-01", "stray"))
    git(repo, "checkout", "-q", f"feature/{SPEC}")
    ar.record(slug_of(repo), SPEC, stray, "u", "stray")
    assert ar.trusted_answers(repo, SPEC) == []


def test_environment_commits_are_trusted(repo, monkeypatch):
    c = commit(repo, "docs(spec): answer", line("2026-12-01", "from env"))
    monkeypatch.setenv("CPLAT_ANSWER_COMMITS", f"junk, {c}")
    assert ar.trusted_answers(repo, SPEC) == ["from env"]


def test_a_trusted_line_missing_from_head_comes_after_those_in_head(repo):
    c1 = commit(repo, "docs(spec): answer", line("2026-12-05", "reverted"))
    ar.record(slug_of(repo), SPEC, c1, "u", "reverted")
    git(repo, "revert", "--no-edit", c1)
    c2 = commit(repo, "docs(spec): answer 2", line("2026-12-01", "kept"))
    ar.record(slug_of(repo), SPEC, c2, "u", "kept")
    assert ar.trusted_answers(repo, SPEC) == ["kept", "reverted"]


# ---------------- spec_for_answers ----------------

def test_spec_from_the_ship_state(repo):
    (Path(git(repo, "rev-parse", "--absolute-git-dir")) / "cplat-ship.json").write_text('{"spec": "%s"}' % SPEC)
    git(repo, "checkout", "-q", "-b", "elsewhere")
    assert ar.spec_for_answers(repo, "") == SPEC


def test_spec_from_the_red_commit_subject(repo):
    git(repo, "checkout", "-q", "-b", "elsewhere")
    red = commit(repo, f"test(7): acceptance tests for {SPEC}")
    assert ar.spec_for_answers(repo, red) == SPEC


def test_a_bare_number_becomes_the_spec_directory(repo):
    git(repo, "checkout", "-q", "-b", "elsewhere")
    red = commit(repo, "test(7): acceptance tests for 007")
    assert ar.spec_for_answers(repo, red) == SPEC


def test_a_bare_number_with_two_directories_is_no_spec(repo):
    (repo / "docs/specs/007-twin").mkdir()
    (repo / "docs/specs/007-twin/spec.md").write_text("x")
    git(repo, "checkout", "-q", "-b", "elsewhere")
    red = commit(repo, "test(7): acceptance tests for 007")
    assert ar.spec_for_answers(repo, red) is None


def test_spec_from_the_branch(repo):
    assert ar.spec_for_answers(repo, "") == SPEC


def test_spec_exists_only_at_the_default_ref(repo):
    git(repo, "checkout", "-q", "-b", "feature/009-gone")
    git(repo, "checkout", "-q", "main")
    git(repo, "branch", "-q", "-m", "feature/009-gone", "feature/009-keep")
    git(repo, "checkout", "-q", "feature/009-keep")
    assert ar.spec_for_answers(repo, "") is None          # no docs/specs/009-keep anywhere


def test_no_spec_found_is_none(repo):
    git(repo, "checkout", "-q", "-b", "elsewhere")
    assert ar.spec_for_answers(repo, "") is None
    red = commit(repo, "test(7): acceptance tests for 099-missing")
    assert ar.spec_for_answers(repo, red) is None


# ---------------- trusted_answer_lines (spec 296) ----------------


def test_trusted_answer_lines_carry_date_and_commit(repo):
    c1 = commit(repo, "docs(spec): answer 1", line("2026-12-01", "first"))
    ar.record(slug_of(repo), SPEC, c1, "u", "first")
    assert ar.trusted_answer_lines(repo, SPEC) == [{"date": "2026-12-01", "text": "first", "commit": c1}]
    assert ar.trusted_answers(repo, SPEC) == ["first"]


def test_a_default_branch_line_has_no_commit(repo):
    git(repo, "checkout", "-q", "main")
    commit(repo, "docs: answer", line("2026-12-01", "on main"))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", f"feature/{SPEC}")
    git(repo, "merge", "-q", "main")
    assert ar.trusted_answer_lines(repo, SPEC) == [{"date": "2026-12-01", "text": "on main", "commit": None}]


def test_record_keeps_lines_verdict_and_blob(repo):
    e = ar.record(SLUG, SPEC, "a" * 40, "u", "approve", file="t/a.py", sha256="1" * 64, lines="3", verdict="approve", blob="b" * 40)
    assert (e["lines"], e["verdict"], e["blob"]) == ("3", "approve", "b" * 40)
