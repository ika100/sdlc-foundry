"""Unit tests of `dispatch_units`: one unit's lifecycle against the fake `gh` and the fake headless of `dispatch_world`.

The cycle and the CLI call these functions; here the tests call them directly (the land process runs in this process).
"""
import os
import re
import signal

import pytest

import claim
import dispatch_backlog
import dispatch_policy
import dispatch_state as ds
import dispatch_units as du
from dispatch_world import git, world  # noqa: F401  (fixture)
from waiting import budget, wait_for

SLUG = "acme/shop-api"


@pytest.fixture()
def env(world, monkeypatch):
    world._patch_clock()
    monkeypatch.setattr(du, "LAND_INTERVAL", 0.05)
    monkeypatch.setattr(du, "spawn_land", lambda repo, unit: (du.land(repo, SLUG, unit["unit"]), 0)[1])
    world.policy(slots=2, budget={"tokens_per_day": 20_000_000, "per_unit": {"cost": 20}})
    return world


def cand(n):
    return dispatch_backlog.Candidate(key=f"issue-{n}", item=f"#{n}", kind="fix", title=f"issue {n}", labels=["triaged"], created="",
                                      text="", number=n)


def policy(world):
    return dispatch_policy.load(world.repo)


def begin(world, n=1, **behave):
    world.issue(n)
    world.behave(f"issue-{n}.1", **behave)
    res = du.start(world.repo, SLUG, cand(n), "single", 1, policy(world))
    assert res.unit, res
    world._settle(0, type("R", (), {"lines": res.lines})())
    return res


def test_start_claims_makes_the_worktree_and_spawns_headless_under_the_unit_run(env):
    env.behave(mode="wait")
    res = begin(env)
    [line] = res.lines
    assert re.match(r"started issue-1\.1 \(fix, single, slot 1\): .*--budget cost=20 .*/component:fix #1'  log: ", line)
    unit = res.unit
    assert git(unit["worktree"], "rev-parse", "--abbrev-ref", "HEAD") == "fix/issue-1"
    assert env.labels_of(1) == ["triaged", "in-progress"] and len(env.comments_of(1)) == 1
    [call] = env.calls()
    assert call["cwd"] == unit["worktree"] and unit["pid"] == call["pid"] and du.alive(unit["pid"])
    assert ds.read_unit(unit["worktree"])["status"] == "running" and ds.read_unit(unit["worktree"])["run_id"]


def test_a_claim_held_by_another_branch_is_refused_and_leaves_nothing(env):
    env.issue(1, labels=["triaged", "in-progress"], comments=["<!-- cplat-claim -->\nClaimed for branch `fix/other` (cplat dispatch)."])
    before = env.gh_writes()
    res = du.start(env.repo, SLUG, cand(1), "single", 1, policy(env))
    assert res.held == "claimed" and res.unit is None
    assert env.gh_writes() == before and env.calls() == [] and not ds.worktrees_dir(SLUG).exists()


def _spec_cand():
    return dispatch_backlog.Candidate(key="spec-221", item="spec-221", kind="ship", title="s", labels=[], created="", text="",
                                      spec_id="221-x", tracks=[], status="approved")


def test_a_spec_done_on_main_is_not_started_and_its_hold_clears(env, monkeypatch):
    """#1078: another session shipped the spec after the snapshot was read."""
    ds.hold(SLUG, "spec-221", "needs-decision", "spec-221.1")
    monkeypatch.setattr(du.subprocess, "run", lambda cmd, **kw: type("P", (), {"returncode": 0, "stdout": "---\nstatus: done\ntitle: s\n---\nbody\n"})())
    res = du.start(env.repo, SLUG, _spec_cand(), "single", 1, policy(env))
    assert res.unit is None and res.held is None and res.lines == ["not started: spec-221 is already done on main"]
    assert "spec-221" not in ds.load(SLUG)["steering"]["holds"]
    assert env.calls() == [] and not ds.worktrees_dir(SLUG).exists()


def test_a_spec_not_done_on_main_is_still_checked_only(env, monkeypatch):
    monkeypatch.setattr(du.subprocess, "run", lambda cmd, **kw: type("P", (), {"returncode": 0, "stdout": "---\nstatus: approved\ntitle: s\n---\nbody\n"})())
    assert du.merged_on_main(env.repo, _spec_cand()) is None
    assert du.merged_on_main(env.repo, cand(1)) is None


def test_an_escalated_unit_is_labelled_released_and_recorded(env):
    res = begin(env, mode="now", then="escalate", reason="escalated: tests keep failing")
    env.wait_ended("issue-1.1")
    step = du.advance(env.repo, SLUG, ds.read_unit(res.unit["worktree"]), policy(env))
    assert step.lines == ["escalated issue-1.1: escalated: tests keep failing"]
    assert "needs-decision" in env.labels_of(1) and "in-progress" not in env.labels_of(1)
    assert any(du.ESCALATION_MARK in c and "tests keep failing" in c for c in env.comments_of(1))
    unit = ds.read_unit(res.unit["worktree"])
    assert unit["status"] == "escalated" and unit["cause"] == "decision"
    assert [e["kind"] for e in ds.load(SLUG)["events"]] == ["started", "escalated"]
    assert ds.load(SLUG)["history"][0]["outcome"] == "escalated"
    assert du.adopt(env.repo, SLUG) == []


def test_a_killed_unit_is_restarted_once_then_stuck(env):
    res = begin(env, then="die", die_after=0.05)
    pid = res.unit["pid"]
    env.wait_until(lambda: not du.alive(pid))
    unit = ds.read_unit(res.unit["worktree"])
    step = du.advance(env.repo, SLUG, unit, policy(env))
    assert step.lines == ["restarted issue-1.1 (start 2)"]
    env.wait_until(lambda: not du.alive(ds.read_unit(res.unit["worktree"])["pid"]))
    step = du.advance(env.repo, SLUG, ds.read_unit(res.unit["worktree"]), policy(env))
    unit = ds.read_unit(res.unit["worktree"])
    assert step.lines == [f"stuck issue-1.1: {unit['log']}"] and unit["status"] == "stuck"
    assert [n["kind"] for n in step.needs] == ["stuck"] and "environment" in step.needs[0]["reason"]
    assert len(env.calls_of("issue-1.1")) == 2 and len([c for c in env.comments_of(1) if "cplat-claim" in c]) == 1


def test_a_fix_unit_lands_and_finishes_done_with_its_tokens(env):
    res = begin(env, mode="now", then="done", tokens=4321)
    env.wait_ended("issue-1.1")
    wt = res.unit["worktree"]
    step = du.advance(env.repo, SLUG, ds.read_unit(wt), policy(env))
    assert re.fullmatch(r"landing issue-1\.1: https://github.com/acme/shop-api/pull/\d+", step.lines[0])
    assert ds.read_unit(wt)["landed"] == "merged"
    step = du.advance(env.repo, SLUG, ds.read_unit(wt), policy(env))
    assert re.fullmatch(r"done issue-1\.1: .*pull/\d+", step.lines[0])
    assert "in-progress" not in env.labels_of(1) and any("cplat-release" in c for c in env.comments_of(1))
    [entry] = ds.load(SLUG)["history"]
    assert entry["outcome"] == "done" and entry["tokens"] == 4321 and "pull/" in entry["pr"]
    assert entry["run_id"] == res.unit["run_id"]                    # #857: the ended unit's runs stay its own
    assert os.path.isdir(wt)                                        # kept until a newer snapshot has seen the merge
    du.cleanup(env.repo, SLUG, "9999")
    assert not os.path.isdir(wt)


def test_a_red_pr_escalates_with_a_red_event_and_is_never_merged(env):
    env.set_default_checks([[{"name": "ci", "bucket": "fail"}]])
    res = begin(env, mode="now", then="done")
    env.wait_ended("issue-1.1")
    wt = res.unit["worktree"]
    du.advance(env.repo, SLUG, ds.read_unit(wt), policy(env))
    assert ds.read_unit(wt)["landed"] == "red"
    step = du.advance(env.repo, SLUG, ds.read_unit(wt), policy(env))
    assert step.lines[0].startswith("escalated issue-1.1")
    assert [e["kind"] for e in ds.load(SLUG)["events"]][-1] == "red" and not any(a[:2] == ["pr", "merge"] for a in env.gh_calls())
    assert ds.read_unit(wt)["cause"] == "code" and "needs-decision" in env.labels_of(1)


def test_a_finished_fix_without_a_pull_request_escalates_as_a_decision(env):
    res = begin(env, mode="now", then="done", pr=False)
    env.wait_ended("issue-1.1")
    step = du.advance(env.repo, SLUG, ds.read_unit(res.unit["worktree"]), policy(env))
    assert "ended without a pull request" in step.lines[0]
    assert ds.read_unit(res.unit["worktree"])["cause"] == "decision"


def test_a_red_reason_names_the_first_red_check_and_its_summary_line():       # #1107
    lines = ["RED: 2 of 5 check(s) failed on #7: ci-success, unit", "== check: ci-success | format: unknown | exit: 1 | log: none",
             "every needed job passed or was skipped", '"result": "success",',
             "== check: unit | format: pytest | exit: 1 | log: /tmp/x.log | entries: 1", "- tests/test_a.py::test_b | failed | assert 1 == 2"]
    assert du.red_reason(lines) == "check unit is red: tests/test_a.py::test_b | failed | assert 1 == 2"
    assert du.red_reason(["RED: summaries off"]) is None


def test_a_finished_fix_without_a_pull_request_reports_the_sessions_own_message(env):
    res = begin(env, mode="now", then="done", pr=False)
    env.wait_ended("issue-1.1")
    wt = res.unit["worktree"]
    ds.write_json(ds.result_path(wt), {**ds.read_result(wt), "result": "finished",
                                       "message": "the fix changes criteria of spec 205; amend it first"})
    step = du.advance(env.repo, SLUG, ds.read_unit(wt), policy(env))
    assert step.lines[0].endswith("without a pull request: the fix changes criteria of spec 205; amend it first")


def test_adopt_finds_live_units_from_their_files_and_pause_flags_them(env):
    env.behave(mode="wait", honor_stop=True)
    res = begin(env)
    live = du.adopt(env.repo, SLUG)
    assert [u["unit"] for u in live] == ["issue-1.1"]
    assert du.adopted_lines(live) == [f"adopted issue-1.1 (pid {res.unit['pid']})"]
    assert du.pause_flags(live) == ["issue-1.1"] and ds.stop_path(res.unit["worktree"]).exists()
    env.wait_ended("issue-1.1")

    def settled():                                       # the process may outlive its result file by a moment
        assert du.advance(env.repo, SLUG, live[0], policy(env)).lines == []
        return ds.read_unit(res.unit["worktree"])["status"] != "running"

    wait_for(settled, budget(15), what="the paused unit to settle")
    unit = ds.read_unit(res.unit["worktree"])
    assert unit["status"] == "paused"
    env.behave(mode="wait", honor_stop=False)
    step = du.resume_paused(env.repo, SLUG, unit, policy(env))
    assert step.lines == ["restarted issue-1.1 (resumed)"] and not ds.stop_path(res.unit["worktree"]).exists()
    resumed = ds.read_unit(res.unit["worktree"])
    assert resumed["starts"] == 1 and resumed["status"] == "running"
    os.kill(resumed["pid"], signal.SIGKILL)


def test_resume_finishes_a_paused_unit_whose_pull_request_merged_meanwhile(env):
    env.behave(mode="wait", honor_stop=True)
    res = begin(env)
    du.pause_flags([res.unit])
    env.wait_ended("issue-1.1")
    wait_for(lambda: (du.advance(env.repo, SLUG, ds.read_unit(res.unit["worktree"]), policy(env)),
                      ds.read_unit(res.unit["worktree"])["status"] == "paused")[1], budget(15), what="the unit to pause")
    env.pr(6, "fix/issue-1", state="MERGED")                     # an earlier pull request of the branch, such as the spec's own
    env.behave(mode="wait", honor_stop=False)
    step = du.resume_paused(env.repo, SLUG, ds.read_unit(res.unit["worktree"]), policy(env))
    assert step.lines == ["restarted issue-1.1 (resumed)"]
    os.kill(ds.read_unit(res.unit["worktree"])["pid"], signal.SIGKILL)

    head = git(res.unit["worktree"], "rev-parse", "HEAD")
    env.pr(7, "fix/issue-1", closes=(1,), state="MERGED")
    env.edit_gh(lambda d: d["prs"]["7"].__setitem__("head", head))
    env.edit_gh(lambda d: d["prs"].pop("6"))
    unit = ds.read_unit(res.unit["worktree"])
    calls = len(env.calls())
    step = du.resume_paused(env.repo, SLUG, unit, policy(env))
    assert step.lines == ["done issue-1.1: https://github.com/acme/shop-api/pull/7"]
    assert ds.read_unit(res.unit["worktree"])["status"] == "done" and len(env.calls()) == calls       # no session started again


def test_close_stale_comments_labels_and_closes(env):
    env.issue(1)
    assert du.close_stale(env.repo, SLUG, 1, "abc1234", "rounded since") == ["closed #1 as stale: abc1234"]
    issue = env.issue_of(1)
    assert issue["state"] == "CLOSED" and "stale-premise" in issue["labels"] and du.STALE_MARK in issue["comments"][0]["body"]


def test_start_resumes_a_dispatcher_claim_without_a_second_one(env):
    env.issue(1, labels=["triaged", "in-progress"], comments=[f"{claim.MARK}\nClaimed for branch `fix/issue-1` (cplat dispatch)."])
    res = du.start(env.repo, SLUG, cand(1), "single", 1, policy(env))
    assert res.unit and len(env.comments_of(1)) == 1


def _synced_pair(tmp_path):
    """An origin on branch `feat` and a clone (the unit worktree) on it; returns (origin, clone, unit)."""
    origin, clone = tmp_path / "origin", tmp_path / "clone"
    git(tmp_path, "init", "-q", "-b", "feat", str(origin))
    git(origin, "config", "user.name", "t")
    git(origin, "config", "user.email", "t@example.com")
    (origin / "a").write_text("1")
    git(origin, "add", "a")
    git(origin, "commit", "-q", "-m", "one")
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    git(clone, "config", "user.name", "t")
    git(clone, "config", "user.email", "t@example.com")
    return origin, clone, {"unit": "spec-1.1", "kind": "ship", "worktree": str(clone), "branch": "feat"}


def test_a_stale_unit_branch_is_fast_forwarded_to_the_remote_one(tmp_path):
    origin, clone, unit = _synced_pair(tmp_path)
    (origin / "a").write_text("2")
    git(origin, "commit", "-q", "-am", "two")
    assert du.sync_branch(unit) == "fast-forwarded spec-1.1 to origin/feat"
    assert git(clone, "rev-parse", "HEAD") == git(origin, "rev-parse", "HEAD")
    assert du.sync_branch(unit) is None                       # up to date: nothing to do


def test_a_diverged_or_dirty_unit_branch_is_left_alone(tmp_path):
    origin, clone, unit = _synced_pair(tmp_path)
    (origin / "a").write_text("2")
    git(origin, "commit", "-q", "-am", "remote")
    (clone / "b").write_text("x")
    git(clone, "add", "b")
    git(clone, "commit", "-q", "-m", "local")
    head = git(clone, "rev-parse", "HEAD")
    assert du.sync_branch(unit) is None and git(clone, "rev-parse", "HEAD") == head      # diverged
    git(clone, "reset", "-q", "--hard", "HEAD~1")
    (clone / "a").write_text("dirty")
    assert du.sync_branch(unit) is None and (clone / "a").read_text() == "dirty"         # dirty


def _repo_with_lock(tmp_path, age):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    lock = tmp_path / ".git" / "index.lock"
    lock.write_text("")
    t = __import__("time").time() - age
    os.utime(lock, (t, t))
    return lock


def test_git_removes_a_stale_index_lock_and_runs_again(tmp_path, monkeypatch):
    lock = _repo_with_lock(tmp_path, 120)
    monkeypatch.setattr(du, "_lock_held", lambda p: False)
    du.git(["add", "-A"], cwd=tmp_path)
    assert not lock.exists()


def test_git_keeps_a_lock_a_process_holds(tmp_path, monkeypatch):
    lock = _repo_with_lock(tmp_path, 120)
    monkeypatch.setattr(du, "_lock_held", lambda p: True)
    with pytest.raises(Exception, match="index.lock"):
        du.git(["add", "-A"], cwd=tmp_path)
    assert lock.exists()


def test_git_keeps_a_young_lock(tmp_path, monkeypatch):
    lock = _repo_with_lock(tmp_path, 1)
    monkeypatch.setattr(du, "_lock_held", lambda p: False)
    with pytest.raises(Exception, match="index.lock"):
        du.git(["add", "-A"], cwd=tmp_path)
    assert lock.exists()


def test_a_reopened_issue_starts_its_fix_branch_at_main_not_at_the_merged_one(env):
    """#1292: the earlier fix was squash-merged; the branch it left behind must not be the base of the new unit."""
    repo = env.repo
    git(repo, "checkout", "-q", "-b", "fix/issue-1")
    (repo / "fix.txt").write_text("fix\n")
    git(repo, "add", "fix.txt")
    git(repo, "commit", "-q", "-m", "old fix")
    old = git(repo, "rev-parse", "HEAD")
    git(repo, "push", "-q", "origin", "fix/issue-1")
    git(repo, "checkout", "-q", "-")
    git(repo, "cherry-pick", old)                              # the squash merge: same change on main, other commit
    (repo / "later.txt").write_text("later\n")
    git(repo, "add", "later.txt")
    git(repo, "commit", "-q", "-m", "later")
    git(repo, "push", "-q", "origin", "HEAD")
    git(repo, "branch", "-D", "fix/issue-1")
    res = begin(env)
    wt = res.unit["worktree"]
    assert git(wt, "merge-base", "HEAD", "origin/main") == git(wt, "rev-parse", "origin/main")
    assert git(wt, "rev-parse", "HEAD") == git(wt, "rev-parse", "origin/main")
    assert git(repo, "ls-remote", "--heads", "origin", "fix/issue-1") == ""
