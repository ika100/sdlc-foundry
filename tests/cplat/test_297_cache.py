"""Spec 297 acceptance tests: AC-297.6 in `preflight_probe_cache` (the per-clone record, the inputs key, the reservation)."""
import datetime as dt
import json
import os
from pathlib import Path

import pytest

from pf207_support import Env, Seams, mod
from probe_support import git_out
from units131_support import SPEC_ID


def now():
    """Read at each use: a time taken at import is minutes old when a long run reaches the test (#1965)."""
    return dt.datetime.now(dt.timezone.utc)


FLAGS = {"command": "/component:build", "allow": ["Bash(cplat *)"], "deny": ["Bash(git push *)"], "plugin_dirs": ["/p"],
         "add_dirs": ["<repo>"], "model": "sonnet"}


@pytest.fixture()
def w(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    Seams(tmp_path, monkeypatch).install()
    env.arm()
    env.cache = mod("preflight_probe_cache")
    monkeypatch.setattr(env.cache, "sleep", lambda s: env.waits.append(s), raising=False)
    env.waits = []
    return env


def definition(w, role):
    return w.tmp / "definitions" / f"{role}.md"          # outside the repo: the same file for every worktree of the clone


def probes(repo, *roles, w=None):
    pa, roles_mod = mod("preflight_agents"), mod("preflight_roles")
    agents = [pa.Agent(role=r, type=f"svc:{r}", path=definition(w, r), layer="project", bash=True, model=None) for r in roles]
    return roles_mod.role_commands(repo, [SPEC_ID], agents, "main")


def key(w, repo=None, flags=None, roles=("coder", "reviewer")):
    repo = repo or w.repo
    return w.cache.inputs_key(repo, probes(repo, *roles, w=w), flags or FLAGS)


def commit(repo, msg="c"):
    git_out(repo, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "--allow-empty", "-m", msg)


def record(w, state="passed", minutes=5, inputs="k", detail=None, pid=None):
    return w.cache.Record(state=state, at=now() - dt.timedelta(minutes=minutes), inputs=inputs, detail=detail, pid=pid or os.getpid())


def file_of(w):
    return Path(os.environ["XDG_CACHE_HOME"]) / "sdlc-foundry" / "preflight" / "probe.json"


# ---------------- the key of the clone ----------------

def test_the_worktrees_of_one_clone_share_a_clone_key_and_two_clones_do_not_ac_297_6(w, tmp_path):  # AC-297.6
    unit = tmp_path / "unit"
    git_out(w.repo, "worktree", "add", "-q", "-b", "feature/u", str(unit))
    assert w.cache.clone_key(unit) == w.cache.clone_key(w.repo)
    other = tmp_path / "other"
    other.mkdir()
    git_out(other, "init", "-q")
    assert w.cache.clone_key(other) != w.cache.clone_key(w.repo)


# ---------------- the inputs ----------------

def test_the_same_inputs_give_the_same_key_ac_297_6(w):  # AC-297.6
    assert key(w) == key(w) and isinstance(key(w), str)


def test_a_new_commit_a_changed_setting_or_definition_or_flag_changes_the_key_ac_297_6(w):  # AC-297.6
    base = key(w)
    commit(w.repo)
    after_commit = key(w)
    assert after_commit != base
    w.set_layer("user", {"permissions": {"allow": ["Bash(ls)"]}})
    after_user = key(w)
    assert after_user != after_commit
    (w.repo / ".claude" / "settings.local.json").write_text('{"env": {"A": "1"}}')
    after_local = key(w)
    assert after_local != after_user
    agent = definition(w, "coder")
    agent.parent.mkdir(parents=True, exist_ok=True)
    agent.write_text("---\nname: coder\ntools: Bash\n---\nhi\n")
    after_def = key(w)
    assert after_def != after_local
    agent.write_text("---\nname: coder\ntools: Bash, Read\n---\nhi\n")
    assert key(w) != after_def
    for change in ({"allow": ["Bash(cplat *)", "Bash(ls)"]}, {"deny": []}, {"plugin_dirs": []}, {"model": "opus"}, {"command": "/component:ship"}):
        assert key(w, flags={**FLAGS, **change}) != key(w)
    assert key(w, roles=("coder",)) != key(w)


def test_the_unit_worktree_path_in_the_flags_is_not_a_change_when_it_is_written_as_repo_ac_297_6(w, tmp_path):  # AC-297.6
    unit = tmp_path / "unit"
    git_out(w.repo, "worktree", "add", "-q", "-b", "feature/u", str(unit))
    (unit / ".claude").mkdir(exist_ok=True)
    assert key(w, repo=unit) == key(w, repo=w.repo)


# ---------------- the reservation and the answer ----------------

def test_the_first_reservation_is_granted_and_written_as_running_ac_297_6(w):  # AC-297.6
    clone = w.cache.clone_key(w.repo)
    assert w.cache.reserve(clone, "k") is None
    data = json.loads(file_of(w).read_text())
    assert data[clone]["state"] == "running" and data[clone]["pid"] == os.getpid() and data[clone]["inputs"] == "k"


def test_a_fresh_pass_and_a_fresh_failure_are_returned_ac_297_6(w):  # AC-297.6
    clone = w.cache.clone_key(w.repo)
    for state, detail in (("passed", None), ("failed", "a detail: a fix")):
        assert w.cache.reserve(clone, "k") is None
        w.cache.settle(clone, record(w, state, minutes=0, detail=detail))
        got = w.cache.reserve(clone, "other-inputs")
        assert (got.state, got.inputs, got.detail) == (state, "k", detail)
        assert isinstance(got.at, dt.datetime) and (now() - got.at).total_seconds() < 120


def test_two_reservations_in_a_row_give_the_second_the_first_ones_record_ac_297_6(w, monkeypatch):  # AC-297.6
    clone = w.cache.clone_key(w.repo)
    assert w.cache.reserve(clone, "k") is None
    monkeypatch.setattr(w.cache, "sleep", lambda s: w.cache.settle(clone, record(w, "passed", minutes=0)))   # the first one finishes
    got = w.cache.reserve(clone, "k")
    assert got is not None and got.state == "passed"
    assert w.cache.reserve(clone, "k").state == "passed"              # later ones read the answer without a wait


def test_a_live_running_record_is_waited_for_at_most_330_seconds_ac_297_6(w, monkeypatch):  # AC-297.6
    clone = w.cache.clone_key(w.repo)
    file_of(w).parent.mkdir(parents=True, exist_ok=True)
    file_of(w).write_text(json.dumps({clone: {"state": "running", "at": now().isoformat(), "inputs": "k", "detail": None, "pid": os.getppid()}}))
    waited = []

    def nap(seconds):
        waited.append(seconds)
        assert len(waited) < 100, "the wait does not end"
    monkeypatch.setattr(w.cache, "sleep", nap)
    assert w.cache.reserve(clone, "k") is None                        # nobody answered: this process may probe now
    assert waited and set(waited) == {5} and sum(waited) <= 330 + 5


def test_a_running_record_of_a_dead_process_is_dropped_ac_297_6(w):  # AC-297.6
    import subprocess
    dead = subprocess.Popen(["true"])
    dead.wait()
    clone = w.cache.clone_key(w.repo)
    file_of(w).parent.mkdir(parents=True, exist_ok=True)
    file_of(w).write_text(json.dumps({clone: {"state": "running", "at": now().isoformat(), "inputs": "k", "detail": None, "pid": dead.pid}}))
    assert w.cache.reserve(clone, "k") is None
    assert w.waits == []
    assert json.loads(file_of(w).read_text())[clone]["pid"] == os.getpid()


def test_a_record_older_than_60_minutes_is_ignored_ac_297_6(w):  # AC-297.6
    clone = w.cache.clone_key(w.repo)
    assert w.cache.reserve(clone, "k") is None
    w.cache.settle(clone, record(w, "passed", minutes=61))
    assert w.cache.reserve(clone, "k") is None
    w.cache.settle(clone, None)
    old = record(w, "failed", minutes=59, detail="d")
    w.cache.settle(clone, old)
    assert w.cache.reserve(clone, "k").state == "failed"


def test_settling_none_drops_the_own_reservation_and_leaves_no_record_ac_297_6(w):  # AC-297.6
    clone = w.cache.clone_key(w.repo)
    assert w.cache.reserve(clone, "k") is None
    w.cache.settle(clone, None)
    assert clone not in json.loads(file_of(w).read_text())
    assert w.cache.reserve(clone, "k") is None                        # an interrupted or offline probe counts for nothing


def test_the_records_of_other_clones_survive_a_write_ac_297_6(w, tmp_path):  # AC-297.6
    other = tmp_path / "other"
    other.mkdir()
    git_out(other, "init", "-q")
    a, b = w.cache.clone_key(w.repo), w.cache.clone_key(other)
    for clone in (a, b):
        assert w.cache.reserve(clone, "k") is None
        w.cache.settle(clone, record(w, "passed", minutes=1))
    assert {a, b} <= set(json.loads(file_of(w).read_text()))
