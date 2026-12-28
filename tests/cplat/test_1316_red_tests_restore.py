"""#1316: an unattended red-tests unit can discard its tester's uncommitted test edits, and an escalation caused by a
command the session could not get approved is `platform`, not `environment`.

Journey 37: the tester left 4 uncommitted edits in `tests/`; the headless session's allowlist refuses `git restore`, so the
unit escalated twice ("... (git restore) needs your approval", then "... was not approved in this session") with cause
`environment`, and a person had to run the restore.

Seam: `cplat.main(["component", "build", "tests", <spec>, "--restore"])` on a small git repo (the 172 fixture), and
`escalation_rules.resolve` / `ship escalate`.
"""
from __future__ import annotations

import json

import pytest

import escalation_rules as er
import ship
from test_172_build_tests import BUILD, commit, proj, run
from test_autoissue import PLATFORM_REPO, tr, clk, ai  # noqa: F401  (fixtures)
from test_ship import git, repo  # noqa: F401  (fixtures)
from test_160_lint_suppressions import g


def status(root) -> str:
    return g("status", "--porcelain", cwd=root)


def test_restore_discards_tracked_test_edits_only(tmp_path, capsys):
    root = proj(tmp_path)
    (root / "tests" / "test_acceptance.py").write_text("# AC-007.1\nimport importlib  # tester's attempt\n")
    (root / "tests" / "test_hook.py").write_text("broken\n")
    g("add", "tests/test_hook.py", cwd=root)                               # a staged edit is discarded too
    (root / "a.py").write_text("x = 2  # a coder's uncommitted work\n")
    (root / "tests" / "test_new.py").write_text("def test_n():\n    assert 0\n")   # untracked: left alone
    rc, out, err = run(capsys, root, "--restore")
    assert rc == 0, err
    assert out == "restored: tests/test_acceptance.py tests/test_hook.py\n"
    assert (root / "tests" / "test_acceptance.py").read_text().startswith("# AC-007.1\ndef test_a")
    assert (root / "a.py").read_text() == "x = 2  # a coder's uncommitted work\n"
    assert (root / "tests" / "test_new.py").exists()
    assert sorted(status(root).splitlines()) == [" M a.py", "?? tests/test_new.py"]


def test_restore_with_nothing_to_discard_says_none(tmp_path, capsys):
    root = proj(tmp_path)
    rc, out, _ = run(capsys, root, "--restore", "--json")
    assert rc == 0
    doc = json.loads(out)
    assert doc["files"] == [] and doc["reason"]
    rc, out, _ = run(capsys, root, "--restore")
    assert rc == 0 and out.startswith("none: ")


def test_restore_takes_no_other_mode(tmp_path, capsys):
    root = proj(tmp_path)
    (root / "tests" / "test_hook.py").write_text("broken\n")
    rc, _, _ = run(capsys, root, "--restore", "--red")
    assert rc != 0
    assert "tests/test_hook.py" in status(root)                            # nothing was restored


def test_restore_keeps_a_later_commit(tmp_path, capsys):
    """HEAD is the reference: the tester's committed tests stay, only the edits after them go."""
    root = proj(tmp_path)
    (root / "tests" / "test_hook.py").write_text("# AC-007.2\ndef test_h():\n    assert h() == 2\n")
    commit(root, "tests")
    (root / "tests" / "test_hook.py").write_text("broken\n")
    run(capsys, root, "--restore")
    assert "h() == 2" in (root / "tests" / "test_hook.py").read_text()


def test_the_acceptance_phase_points_to_the_restore():
    phase1 = BUILD.read_text().split("## Phase 1", 1)[1].split("\n## ", 1)[0]
    assert "build tests <id> --restore" in phase1


# The two escalation reasons of journey 37 (headless summary.log 20:10 and 20:11).
NOT_APPROVED = [
    "red-tests: 4 uncommitted tester edits sit in tests/ and reverting them (git restore) needs your approval; test review not run",
    "red-tests: reverting 4 uncommitted tester edits in tests/ (git restore) was not approved in this session; approve it or run it",
    "`git restore tests/a.ts` was not approved",
]


@pytest.mark.parametrize("reason", NOT_APPROVED)
@pytest.mark.parametrize("stated", [None, "environment"])
def test_a_command_that_was_not_approved_is_platform(reason, stated):
    res = er.resolve(stated, reason)
    assert (res.cause, res.source, res.rule) == ("platform", "rule", "permission-denied")


@pytest.mark.parametrize("reason", [
    "waiting for approval to create the branch",          # AC-088.16: a git action waiting for a person stays environment
    "commit needs permission",
    "the merge needs your approval",                      # names no command
    "the PR (feature/x) is waiting for review",
])
def test_an_approval_wait_without_a_command_stays_environment(reason):
    assert er.denial("environment", reason) is None


def test_ship_escalate_files_the_not_approved_restore_as_platform(repo, tr, capsys):
    ship.start(repo, "7", True)
    capsys.readouterr()
    assert ship.main(["--repo", str(repo), "escalate", NOT_APPROVED[1], "--cause", "environment"]) == 0
    assert ship.load_state(repo)["cause"] == "platform"
    assert len(tr.created()) == 1 and tr.created()[0][1] == PLATFORM_REPO


@pytest.mark.parametrize("cause", [None, "", "environment", "unknown"])
def test_the_dispatcher_records_the_not_approved_restore_as_platform(cause):
    import dispatch_units as du
    assert du._cause_for(NOT_APPROVED[1], cause) == "platform"
    assert du._cause_for(NOT_APPROVED[1], "code") == "code"
