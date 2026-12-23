"""Spec 265 t8: a remote unit (a unit dict without `worktree`) ends through the local end path."""
import pytest

import dispatch_backlog
import dispatch_claims
import dispatch_notify
import dispatch_state as ds
import dispatch_units as du
from dispatch_world import world  # noqa: F401  (fixture)

SLUG = "acme/shop-api"


@pytest.fixture()
def env(world, monkeypatch):
    world._patch_clock()
    world.policy(slots=2, budget={"tokens_per_day": 20_000_000, "per_unit": {"cost": 20}})
    return world


def cand(n):
    return dispatch_backlog.Candidate(key=f"issue-{n}", item=f"#{n}", kind="fix", title=f"issue {n}", labels=["triaged"], created="",
                                      text="", number=n)

PR = "https://github.com/acme/shop-api/pull/7"


def remote_unit(n=1):
    return {"unit": f"issue-{n}.1", "item": f"#{n}", "key": f"issue-{n}", "kind": "fix", "mode": "single", "branch": f"fix/issue-{n}",
            "claim_id": "c-1", "log": "", "starts": 1, "run_id": None, "status": "running", "pr": None,
            "started_at": ds.stamp(), "tokens": 1234, "spec": None, "tracks": []}


def test_a_remote_unit_is_done_without_a_unit_file(env):
    env.issue(1)
    unit = {**remote_unit(), "pr": PR}
    lines = du.finish_done(env.repo, SLUG, unit, PR)
    assert lines == [f"done issue-1.1: {PR}"]
    [entry] = ds.load(SLUG)["history"]
    assert entry["outcome"] == "done" and entry["tokens"] == 1234 and entry["pr"] == PR
    assert [e["kind"] for e in ds.load(SLUG)["events"]] == ["done"]


def test_a_remote_unit_escalates_with_the_remote_slot_in_the_comment(env):
    env.issue(1)
    step = du.escalate(env.repo, SLUG, remote_unit(), "tests keep failing", "decision")
    assert step.lines == ["escalated issue-1.1: tests keep failing"]
    assert "needs-decision" in env.labels_of(1)
    assert any(du.ESCALATION_MARK in c and "Log: remote slot c-1" in c for c in env.comments_of(1))
    [entry] = ds.load(SLUG)["history"]
    assert entry["outcome"] == "escalated" and entry["tokens"] == 1234


def test_a_remote_unit_that_lost_its_slot_twice_makes_one_stuck_need(env):
    env.issue(1)
    step = du.escalate(env.repo, SLUG, remote_unit(), "slot lost twice", "environment", status="stuck", event="stuck",
                       stuck_reason="slot lost twice")
    [need] = step.needs
    assert need["kind"] == "stuck" and need["reason"] == "slot lost twice"
    assert [e["kind"] for e in ds.load(SLUG)["events"]] == ["stuck"]


def test_stuck_need_keeps_its_default_sentence_without_a_reason():
    unit = {**remote_unit(), "log": "/x.log"}
    assert "ended twice without finishing" in dispatch_notify.stuck_need(SLUG, unit)["reason"]
    assert dispatch_notify.stuck_need(SLUG, unit, reason="why")["reason"] == "why"


def test_land_pr_returns_the_verdict_without_a_unit_file(env, monkeypatch):
    monkeypatch.setattr(du.prmod, "wait", lambda *a, **k: (True, ["merged"]))
    assert du.land_pr(env.repo, SLUG, PR) == ("merged", "merged", None, None)
    monkeypatch.setattr(du.prmod, "wait", lambda *a, **k: (_ for _ in ()).throw(du.prmod.Closed("closed unmerged")))
    assert du.land_pr(env.repo, SLUG, PR)[:2] == ("closed", "closed unmerged")


def test_start_is_held_by_a_live_remote_claim(env):
    env.issue(1)
    dispatch_claims.update(SLUG, "c-9", lambda r: r.update(key="issue-1", status=dispatch_claims.LANDING))
    res = du.start(env.repo, SLUG, cand(1), "single", 1, du.dispatch_policy.load(env.repo))
    assert res.held == "claimed" and res.detail == "remote: c-9" and res.unit is None and res.declined is False
    assert "in-progress" not in env.labels_of(1)


def test_start_is_not_held_by_a_claim_of_another_item(env):
    env.issue(1)
    dispatch_claims.update(SLUG, "c-9", lambda r: r.update(key="issue-2", status=dispatch_claims.LANDING))
    assert dispatch_claims.live_key(SLUG, "issue-1") is None
