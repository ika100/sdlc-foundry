"""Spec 252 acceptance tests: the release driver starts a detached waiter for each follow-up PR and goes on (AC-252.1, the driver
part of AC-252.2) and stops a component whose follow-up PR could not be opened (AC-252.6, guard).

Seams: `sysrelease_driver.run_cmd` (support237.Fake) and the waiter's `spawn`, `pr_state` and `alive` (support252.Waiter). A driver
that still awaited `cplat pr wait --merge` would send it through `run_cmd`, which these tests refuse.
"""
import pytest

from support237 import Fake, World, kind, mod
from support252 import Waiter, isolate


@pytest.fixture()
def w(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    return World(tmp_path)


def run_driver(w, monkeypatch, names=("shop-api",)):
    d = mod("sysrelease_driver")
    wt = Waiter(monkeypatch)                                # first: a missing sysrelease_waiter fails with its name
    w.write_state([w.entry(n) for n in names])
    f = Fake(w, d, monkeypatch)
    # the waiter is the only thing that may start `cplat pr wait`; note how far the driver had come when it started
    at = []
    real = wt.spawn
    monkeypatch.setattr(wt.m, "spawn", lambda argv, cwd, log: (at.append(len(f.calls)), real(argv, cwd, log))[1])
    return d, f, wt, at


def test_the_driver_starts_one_detached_waiter_per_follow_up_pr_ac_252_1(w, monkeypatch):  # AC-252.1
    d, f, wt, at = run_driver(w, monkeypatch, names=("shop-api", "shop-worker"))
    assert d.loop(w.gitops) == 0
    assert len(wt.spawned) == 2
    for argv, cwd, log in wt.spawned:
        repo = argv[argv.index("-R") + 1]
        assert argv[:3] == ["cplat", "pr", "wait"] and argv[3] == f"https://github.com/{repo}/pull/9" and "--merge" in argv
        name = repo.split("/")[1]
        assert cwd == w.clones[name] / ".git" / "cplat-system-release" / "v0.4.0"
        assert name in log.name and log.name.endswith(".log")
    assert len({log for _, _, log in wt.spawned}) == 2           # each waiter has its own log file


def test_the_driver_does_not_await_the_merge_ac_252_1(w, monkeypatch):  # AC-252.1
    d, f, wt, at = run_driver(w, monkeypatch, names=("shop-api",))
    d.loop(w.gitops)
    assert "followup-merge" not in f.names("shop-api")
    assert not any(kind(a) == "followup-merge" for _, _, a in f.calls)
    assert len(wt.spawned) == 1


def test_the_result_records_the_pr_the_waiters_pid_and_its_log_ac_252_1(w, monkeypatch):  # AC-252.1
    d, f, wt, at = run_driver(w, monkeypatch, names=("shop-api",))
    d.loop(w.gitops)
    rec = w.progress()["components"]["shop-api"]
    res = rec["result"]
    assert rec["state"] == "released" and rec["stopped"] is None
    assert res["follow_up"] == "https://github.com/acme/shop-api/pull/9"
    assert res["follow_up_pid"] == wt.m.load("acme/shop-api")["pid"] and isinstance(res["follow_up_pid"], int)
    assert res["follow_up_log"] == str(wt.spawned[0][2])
    assert "follow_up_state" not in res or res["follow_up_state"] is None     # no merged state from the driver's record


def test_the_waiter_keeps_its_worktree_the_driver_does_not_remove_it_ac_252_1(w, monkeypatch):  # AC-252.1
    d, f, wt, at = run_driver(w, monkeypatch, names=("shop-api",))
    d.loop(w.gitops)
    cmds = [a for _, _, a in f.calls]
    spawn_at = at[0]
    assert not any(a[:3] == ("git", "worktree", "remove") for a in [c for _, _, c in f.calls[spawn_at:]])
    assert any(a[:3] == ("gh", "pr", "create") for a in cmds)


def test_a_waiter_that_cannot_start_stops_the_component_at_the_follow_up_ac_252_1(w, monkeypatch):  # AC-252.1
    d, f, wt, at = run_driver(w, monkeypatch, names=("shop-api",))
    wt.fail = OSError("no launcher")
    d.loop(w.gitops)
    stopped = w.progress()["components"]["shop-api"]["stopped"]
    assert stopped["step"] == "follow-up" and "cannot start its merge waiter" in stopped["reason"]
    assert "issues" not in f.names("shop-api")


def test_issues_run_right_after_the_follow_up_without_waiting_for_its_checks_ac_252_2(w, monkeypatch):  # AC-252.2
    d, f, wt, at = run_driver(w, monkeypatch, names=("shop-api",))
    wt.default_state = "open"                       # the PR is open and its waiter is alive for the whole run
    monkeypatch.setattr(wt.m, "alive", lambda pid: True)
    assert d.loop(w.gitops) == 0
    names = f.names("shop-api")
    assert names[-1] == "issues"
    assert at                                       # the waiter was started
    issues_at = next(i for i, (_, _, a) in enumerate(f.calls) if kind(a) == "issues")
    assert at[0] <= issues_at
    assert w.progress()["components"]["shop-api"]["state"] == "released"
    assert w.progress()["end"]["kind"] == "done"


# ---------------- AC-252.6 (guard): a follow-up PR that could not be opened ----------------

def test_a_follow_up_pr_that_could_not_be_opened_stops_the_component_at_the_follow_up_ac_252_6(w, monkeypatch):  # AC-252.6
    d = mod("sysrelease_driver")                     # a guard: it holds today, so it needs no waiter seam
    w.write_state([w.entry("shop-api")])
    f = Fake(w, d, monkeypatch)
    f.answer("shop-api", "followup", *[(1, "", "ERROR: push rejected")] * 40)
    d.loop(w.gitops)
    comp = w.progress()["components"]["shop-api"]
    assert comp["state"] == "stopped" and comp["stopped"]["step"] == "follow-up"
    assert "follow-up PR not opened" in comp["stopped"]["reason"]
    assert "issues" not in f.names("shop-api")
    assert comp["result"]["follow_up"] is None
