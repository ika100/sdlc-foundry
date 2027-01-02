"""Spec 297 acceptance tests: AC-297.4, the repo is exactly as before (`preflight_snapshot`, and the step after a pass, a refusal, a
timeout and an interrupt)."""
import os

import pytest

from pf207_support import Env, Seams, mod
from probe_support import Probe, git_out, leave_agent_worktree, repo_state

DENIED = "Permission to use Bash with command git add has been denied."


@pytest.fixture()
def w(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    s = Seams(tmp_path, monkeypatch).install()
    s.account("uuid-1")
    s.trust(env.repo)
    mod("preflight_snapshot")
    env.arm()
    env.snap = mod("preflight_snapshot")
    env.seams = s
    return env


def test_nothing_changed_gives_no_differences_ac_297_4(w):  # AC-297.4
    before = w.snap.take(w.repo)
    assert w.snap.differences(w.repo, before) == []


def test_an_agent_worktree_with_a_new_branch_and_a_commit_is_removed_with_its_branch_ac_297_4(w):  # AC-297.4
    state = repo_state(w.repo)
    before = w.snap.take(w.repo)
    leave_agent_worktree(w.repo, "coder")
    leave_agent_worktree(w.repo, "tester", commit=False)
    assert w.snap.differences(w.repo, before)
    w.snap.clean_up(w.repo, before)
    assert w.snap.differences(w.repo, before) == []
    assert repo_state(w.repo) == state
    assert not (w.repo / ".claude" / "worktrees").exists()
    assert "worktree-agent" not in git_out(w.repo, "branch", "--list")


def test_a_worktree_folder_that_existed_before_stays_ac_297_4(w):  # AC-297.4
    (w.repo / ".claude" / "worktrees").mkdir()
    before = w.snap.take(w.repo)
    leave_agent_worktree(w.repo)
    w.snap.clean_up(w.repo, before)
    assert (w.repo / ".claude" / "worktrees").is_dir() and not list((w.repo / ".claude" / "worktrees").iterdir())
    assert w.snap.differences(w.repo, before) == []


def test_another_worktree_of_the_clone_and_its_branch_are_not_touched_ac_297_4(w, tmp_path):  # AC-297.4
    other = tmp_path / "unit-worktree"
    git_out(w.repo, "worktree", "add", "-q", "-b", "feature/other", str(other))
    before = w.snap.take(w.repo)
    leave_agent_worktree(w.repo)
    git_out(other, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "--allow-empty", "-m", "unit work")   # moved during the probe
    w.snap.clean_up(w.repo, before)
    assert other.is_dir() and "feature/other" in git_out(w.repo, "branch", "--list")
    assert "unit work" in git_out(w.repo, "log", "-1", "--format=%s", "feature/other")
    assert str(other) in git_out(w.repo, "worktree", "list", "--porcelain")


def test_a_created_local_settings_file_is_deleted_and_a_changed_project_file_restored_ac_297_4(w):  # AC-297.4
    project = w.repo / ".claude" / "settings.json"
    original = project.read_bytes()
    before = w.snap.take(w.repo)
    local = w.repo / ".claude" / "settings.local.json"
    local.write_text('{"permissions": {"allow": ["Bash(*)"]}}')
    project.write_text("{}")
    assert any("settings" in d for d in w.snap.differences(w.repo, before))
    w.snap.clean_up(w.repo, before)
    assert not local.exists() and project.read_bytes() == original
    assert w.snap.differences(w.repo, before) == []


def test_a_changed_local_settings_file_is_restored_byte_for_byte_ac_297_4(w):  # AC-297.4
    local = w.repo / ".claude" / "settings.local.json"
    local.write_bytes(b'{"env": {"A": "1"}}\n')
    before = w.snap.take(w.repo)
    local.write_bytes(b"{}")
    w.snap.clean_up(w.repo, before)
    assert local.read_bytes() == b'{"env": {"A": "1"}}\n'


def test_the_user_settings_and_the_claude_config_keep_their_bytes_and_times_ac_297_4(w):  # AC-297.4
    w.set_layer("user", {"permissions": {"allow": ["Bash(ls)"]}})
    paths = [w.user, w.seams.config]
    stat = {p: (p.read_bytes(), os.stat(p).st_mtime_ns) for p in paths}
    before = w.snap.take(w.repo)
    w.snap.clean_up(w.repo, before)
    w.snap.differences(w.repo, before)
    assert {p: (p.read_bytes(), os.stat(p).st_mtime_ns) for p in paths} == stat


def test_a_changed_user_setting_and_a_new_trust_record_are_named_and_not_undone_ac_297_4(w):  # AC-297.4
    before = w.snap.take(w.repo)
    w.set_layer("user", {"env": {"X": "1"}})
    w.seams.trust(w.repo, w.repo.parent / "newly-trusted")
    w.snap.clean_up(w.repo, before)
    left = w.snap.differences(w.repo, before)
    assert any(d.startswith("user settings") for d in left) and "the trust record" in left
    assert w.user.read_text() == '{"env": {"X": "1"}}'


def test_a_changed_index_and_a_new_stash_entry_are_named_when_they_cannot_be_undone_ac_297_4(w):  # AC-297.4
    before = w.snap.take(w.repo)
    (w.repo / "new.txt").write_text("x\n")
    git_out(w.repo, "add", "new.txt")
    assert "the index" in w.snap.differences(w.repo, before)
    git_out(w.repo, "-c", "user.name=t", "-c", "user.email=t@example.test", "stash", "push", "-q", "-m", "probe-test-297")
    left = w.snap.differences(w.repo, before)
    assert "the stash" in left
    w.snap.clean_up(w.repo, before)                        # it never raises, and never resets the index or the stash
    assert "the stash" in w.snap.differences(w.repo, before)
    git_out(w.repo, "stash", "drop", "-q")


def test_a_new_commit_on_a_branch_is_a_difference_ac_297_4(w):  # AC-297.4
    before = w.snap.take(w.repo)
    git_out(w.repo, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "--allow-empty", "-m", "probe")
    left = w.snap.differences(w.repo, before)
    assert "HEAD" in left


def test_from_a_linked_worktree_only_the_probes_own_copies_in_the_main_checkout_are_removed(w, tmp_path):
    """Claude Code puts the agent worktrees of a session in a linked worktree into the main checkout, next to those of others."""
    unit = tmp_path / "unit-worktree"
    git_out(w.repo, "worktree", "add", "-q", "-b", "feature/unit", str(unit))
    before = w.snap.take(unit)
    mine = leave_agent_worktree(w.repo, "coder")
    git_out(w.repo, "worktree", "lock", str(mine))
    w.snap.clean_up(unit, before, [str(mine)])
    assert w.snap.differences(unit, before) == []
    other = leave_agent_worktree(w.repo, "tester")          # an agent of another session, started during the probe
    w.snap.clean_up(unit, before, [str(mine), str(unit)])
    assert other.is_dir() and "worktree-agent-tester" in git_out(w.repo, "branch", "--list")
    assert unit.is_dir() and "feature/unit" in git_out(w.repo, "branch", "--list")
    w.snap.clean_up(unit, before, ["agent-tester"])          # the folder name alone is enough
    assert w.snap.differences(unit, before) == []


def test_clean_up_never_raises_ac_297_4(w):  # AC-297.4
    before = w.snap.take(w.repo)
    (w.repo / ".claude" / "worktrees").write_text("a file, not a folder\n")
    w.snap.clean_up(w.repo, before)
    w.snap.clean_up(w.repo.parent / "gone", before)


# ---------------- the step: a pass, a refusal, a timeout and an interrupt leave the repo as it was ----------------

def debris(repo):
    leave_agent_worktree(repo, "coder")
    (repo / ".claude" / "settings.local.json").write_text('{"permissions": {"allow": ["Bash(*)"]}}')


def outcome_timeout(p):
    ps = mod("preflight_session")
    p.outcome = ps.Outcome(lines=[], stderr="", returncode=None, timed_out=True)


CASES = {
    "pass": lambda p: None,
    "refusal": lambda p: p.answer.update(refuse_by_denial={("coder", "git add src/x.py"): DENIED}),
    "timeout": outcome_timeout,
    "interrupt": lambda p: setattr(p, "error", KeyboardInterrupt()),
}


@pytest.mark.parametrize("case", list(CASES))
def test_the_repo_is_exactly_as_before_whatever_the_probe_ended_in_ac_297_4(tmp_path, monkeypatch, case):  # AC-297.4
    p = Probe(tmp_path, monkeypatch)
    p.seams.account("uuid-1")
    CASES[case](p)
    p.effect = debris
    state = repo_state(p.repo)
    config = p.seams.config.read_bytes()
    if case == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            p.step()
    else:
        got = p.step()
        assert (got is not None) == (case != "pass")
    assert p.sessions() == 1
    assert repo_state(p.repo) == state
    assert p.seams.config.read_bytes() == config
    assert not (p.repo / ".claude" / "worktrees").exists()


def test_a_probe_that_left_something_it_cannot_undo_fails_the_preflight_ac_297_4(tmp_path, monkeypatch):  # AC-297.4
    p = Probe(tmp_path, monkeypatch)

    def stash(repo):
        (repo / "x.txt").write_text("x\n")
        git_out(repo, "add", "x.txt")
    p.effect = stash
    category, detail = p.step()
    assert category == "subagent-probe"
    assert detail.startswith("the probe left the index changed in ")
    assert detail.endswith(" and could not undo it: restore it by hand, then run again")
