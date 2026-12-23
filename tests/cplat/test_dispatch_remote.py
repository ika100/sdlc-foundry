"""Spec 265 t13: the ends of remote units on the dispatcher (expiry, outcome actions, landing, needs)."""
import contextlib
import datetime as dt
import json

import pytest

import dispatch_claims as dc
import dispatch_remote as dr
import dispatch_state as ds
import dispatch_units as du
import runs
import usage_readings
from dispatch_world import world  # noqa: F401  (fixture)

SLUG = "acme/shop-api"
PR = "https://github.com/acme/shop-api/pull/7"


@pytest.fixture()
def env(world, monkeypatch):
    world._patch_clock()
    world.policy(slots=2, budget={"tokens_per_day": 20_000_000, "per_unit": {"cost": 20}})
    world.issue(1)
    monkeypatch.setattr(dr, "origin_head", lambda repo, branch: "a" * 40)

    @contextlib.contextmanager
    def fake_checkout(repo, slug, name, branch, commit):
        yield world.tmp
    monkeypatch.setattr(dc, "checkout", fake_checkout)
    monkeypatch.setattr(dr, "spawn_land", lambda repo, slug, rec: 4242)
    return world


def put(env, cid="issue-1.1-aaaaaaaa", n=1, **fields):
    started = env.now
    rec = {"schema": 1, "claim_id": cid, "unit": cid.rsplit("-", 1)[0], "key": f"issue-{n}", "item": f"#{n}", "kind": "fix",
           "mode": "single", "branch": f"fix/issue-{n}", "spec": None, "tracks": [], "issues": [n], "slot": 1, "run_id": None,
           "claimed_at": started.isoformat(timespec="seconds"), "status": "out",
           "lease_expires_at": (started + dt.timedelta(hours=6)).isoformat(timespec="seconds"),
           "booked": {"tokens": 1234, "usd": 1.0}, "pr": None, "head_commit": None}
    rec.update(fields)
    dc.update(SLUG, cid, lambda r: rec)
    return dc.load(SLUG, cid)


def outcome(rec, name, **fields):
    return {"claim_id": rec["claim_id"], "outcome": name, **fields}


def later(env, minutes):
    env.set_now(env.now + dt.timedelta(minutes=minutes))


def kinds():
    return [e["kind"] for e in ds.load(SLUG)["events"]]


# ---------------- AC-265.7: the outcome's actions ----------------

def test_ready_to_land_merged_is_done_with_no_slot_held(env, monkeypatch):  # AC-265.7
    rec = put(env)
    seen = []
    monkeypatch.setattr(du.prmod, "wait", lambda *a, **k: seen.append(dc.load(SLUG, rec["claim_id"])["status"]) or (True, ["merged"]))
    step = dr.end(env.repo, SLUG, rec, outcome(rec, "ready-to-land", pull_request=PR, head_commit="b" * 40))
    assert step.lines == [f"landing {rec['unit']}: {PR}", f"done {rec['unit']}: {PR}"]
    assert seen == ["landing"]
    got = dc.load(SLUG, rec["claim_id"])
    assert got["status"] == "done" and got["landed"] == "merged" and got["land_pid"] is None and got["pr"] == PR
    assert kinds() == ["done"] and ds.load(SLUG)["history"][0]["outcome"] == "done"


def test_ready_to_land_red_escalates_with_the_red_event(env, monkeypatch):  # AC-265.7
    rec = put(env)
    monkeypatch.setattr(du, "codescan_verdict", lambda wt, pr: None)
    monkeypatch.setattr(du.prmod, "wait", lambda *a, **k: (False, ["== check: ci | fail", "boom failed"]))
    step = dr.end(env.repo, SLUG, rec, outcome(rec, "ready-to-land", pull_request=PR))
    assert step.lines[0].startswith("landing ") and step.lines[1].startswith(f"escalated {rec['unit']}:")
    assert kinds() == ["red"] and "needs-decision" in env.labels_of(1)
    assert dc.load(SLUG, rec["claim_id"])["status"] == "escalated"


def test_ready_to_land_closed_is_a_decision(env, monkeypatch):  # AC-265.7
    rec = put(env)
    monkeypatch.setattr(du.prmod, "wait", lambda *a, **k: (_ for _ in ()).throw(du.prmod.Closed("closed unmerged")))
    dr.end(env.repo, SLUG, rec, outcome(rec, "ready-to-land", pull_request=PR))
    assert dc.load(SLUG, rec["claim_id"])["landed"] == "closed"
    assert any("closed unmerged" in c for c in env.comments_of(1))


def test_land_without_a_branch_head_is_merge_failed(env, monkeypatch):  # AC-265.7
    rec = put(env, pr=PR)
    monkeypatch.setattr(dr, "origin_head", lambda repo, branch: None)
    assert dr.land(env.repo, SLUG, rec["claim_id"]) == 1
    assert dc.load(SLUG, rec["claim_id"])["landed"] == "merge-failed"


def test_done_records_the_delivery(env):  # AC-265.7
    rec = put(env)
    step = dr.end(env.repo, SLUG, rec, outcome(rec, "done", pull_request=PR))
    assert step.lines == [f"done {rec['unit']}: {PR}"]
    got = dc.load(SLUG, rec["claim_id"])
    assert got["status"] == "done" and got["outcome"] == "done"
    [entry] = ds.load(SLUG)["history"]
    assert entry["tokens"] == 1234 and entry["pr"] == PR


def test_escalated_labels_comments_and_names_the_remote_slot(env):  # AC-265.7
    rec = put(env)
    step = dr.end(env.repo, SLUG, rec, outcome(rec, "escalated", escalation={"cause": "decision", "reason": "which currency?"}))
    assert step.lines == [f"escalated {rec['unit']}: which currency?"]
    assert "needs-decision" in env.labels_of(1)
    assert any("Log: remote slot " + rec["claim_id"] in c for c in env.comments_of(1))
    assert dc.load(SLUG, rec["claim_id"])["status"] == "escalated"


def test_the_first_unfinished_leaves_the_item_ready_and_abandons_the_run(env):  # AC-265.7
    rec = put(env, run_id=runs.start("dispatch", repo=SLUG))
    step = dr.end(env.repo, SLUG, rec, outcome(rec, "unfinished"))
    assert step.needs == [] and "needs-decision" not in env.labels_of(1)
    assert dc.load(SLUG, rec["claim_id"])["status"] == "unfinished"
    assert [h["outcome"] for h in ds.load(SLUG)["history"]] == ["unfinished"]
    assert ds.load(SLUG)["steering"]["holds"] == {}


def test_the_second_unfinished_in_a_row_is_stuck_with_one_need(env):  # AC-265.7
    first = put(env, "issue-1.1-aaaaaaaa", status="unfinished", ended_at="2026-11-10T12:00:00")
    second = put(env, "issue-1.2-bbbbbbbb", claimed_at=(env.now + dt.timedelta(minutes=5)).isoformat(timespec="seconds"))
    step = dr.end(env.repo, SLUG, second, outcome(second, "unfinished"))
    [need] = step.needs
    assert need["kind"] == "stuck"
    assert need["reason"] == f"unit {second['unit']} ended twice without finishing (cause environment); log: remote slot {second['claim_id']}"
    assert dc.load(SLUG, second["claim_id"])["status"] == "stuck" and kinds() == ["stuck"]
    assert first["status"] == "unfinished"


def test_a_usage_limit_end_counts_for_nothing(env):  # AC-265.7
    put(env, "issue-1.1-aaaaaaaa", status="usage-limit", ended_at="2026-11-10T12:00:00")
    rec = put(env, "issue-1.2-bbbbbbbb", claimed_at=(env.now + dt.timedelta(minutes=5)).isoformat(timespec="seconds"))
    reset = (dt.datetime.now() + dt.timedelta(hours=2)).astimezone().replace(microsecond=0)
    step = dr.end(env.repo, SLUG, rec, outcome(rec, "usage-limit", reset_at=reset.isoformat()))
    assert step.needs == []
    limit = usage_readings.limit()
    assert limit and limit["reset_known"] is True and abs(limit["until"] - reset.timestamp()) < 2
    assert "remote slot of " + rec["claim_id"] in limit["message"]
    assert dc.load(SLUG, rec["claim_id"])["status"] == "usage-limit"
    third = put(env, "issue-1.3-cccccccc", claimed_at=(env.now + dt.timedelta(minutes=9)).isoformat(timespec="seconds"))
    assert dr.end(env.repo, SLUG, third, outcome(third, "unfinished")).needs == []      # a usage-limit end resets nothing


def test_a_usage_limit_without_a_reset_is_unknown(env):  # AC-265.7
    rec = put(env)
    dr.end(env.repo, SLUG, rec, outcome(rec, "usage-limit", reset_at=None))
    assert usage_readings.limit()["reset_known"] is False


# ---------------- AC-265.8: lease expiry ----------------

def test_a_live_lease_is_left_alone(env):  # AC-265.8
    rec = put(env)
    later(env, 30)
    assert dr.expire(env.repo, SLUG).lines == []
    assert dc.load(SLUG, rec["claim_id"])["status"] == "out"


def test_a_lost_lease_frees_the_slot_releases_the_claim_and_counts_unfinished(env):  # AC-265.8
    rec = put(env)
    later(env, 361)
    step = dr.expire(env.repo, SLUG)
    assert step.lines == [f"lease expired {rec['unit']}: {rec['claim_id']}"] and step.needs == []
    got = dc.load(SLUG, rec["claim_id"])
    assert got["status"] == "lost" and got["ended_at"]
    assert dc.live(SLUG) == [] and dc.unknown_today(SLUG) == [rec["unit"]]
    assert [h["outcome"] for h in ds.load(SLUG)["history"]] == ["lost"]
    assert any("Released" in c and rec["claim_id"] in c for c in env.comments_of(1))
    assert dr.expire(env.repo, SLUG).lines == []                                   # once


def test_a_lost_lease_abandons_the_run_record(env, monkeypatch):  # AC-265.8
    seen = []
    monkeypatch.setattr(runs, "finish", lambda run_id, outcome, **kw: seen.append((run_id, outcome, kw)))
    put(env, run_id="r-1")
    later(env, 361)
    dr.expire(env.repo, SLUG)
    [(run_id, outcome_name, kw)] = seen
    assert (run_id, outcome_name) == ("r-1", "abandoned")
    assert kw["fields"]["remote"] == {"claim_id": "issue-1.1-aaaaaaaa", "outcome": "lost", "reason": "lease ran out"}


def test_a_second_lost_lease_in_a_row_is_stuck_with_one_need(env):  # AC-265.8
    env.set_now(env.now.replace(hour=1))                                            # both losses fall on the same day
    put(env, "issue-1.1-aaaaaaaa")
    later(env, 361)
    assert dr.expire(env.repo, SLUG).needs == []
    second = put(env, "issue-1.2-bbbbbbbb")
    later(env, 361)
    step = dr.expire(env.repo, SLUG)
    [need] = step.needs
    assert need["kind"] == "stuck" and need["reason"] == "slot lost twice"
    got = dc.load(SLUG, second["claim_id"])
    assert got["status"] == "lost" and got["stuck"] is True and dc.unknown_today(SLUG) == ["issue-1.1", "issue-1.2"]
    assert kinds() == ["stuck"] and "needs-decision" in env.labels_of(1)
    assert dr.expire(env.repo, SLUG).needs == []
    third = put(env, "issue-1.3-cccccccc")                                          # after a resume the count starts again
    later(env, 361)
    assert dr.expire(env.repo, SLUG).needs == [] and dc.load(SLUG, third["claim_id"])["status"] == "lost"


def test_a_lost_lease_after_an_unfinished_end_is_stuck_with_that_reason(env):  # AC-265.8
    put(env, "issue-1.1-aaaaaaaa", status="unfinished", ended_at="2026-11-10T12:00:00")
    second = put(env, "issue-1.2-bbbbbbbb", claimed_at=(env.now + dt.timedelta(minutes=5)).isoformat(timespec="seconds"))
    later(env, 400)
    [need] = dr.expire(env.repo, SLUG).needs
    assert need["reason"] == f"unit {second['unit']} ended twice without finishing (cause environment); log: remote slot {second['claim_id']}"


def test_records_older_than_90_days_are_deleted(env):  # AC-265.8
    old = (env.now - dt.timedelta(days=91)).isoformat(timespec="seconds")
    put(env, "issue-1.1-aaaaaaaa", status="done", claimed_at=old, ended_at=old)
    young = put(env, "issue-2.1-bbbbbbbb", n=2, status="done")
    dr.expire(env.repo, SLUG)
    assert [r["claim_id"] for r in dc.records(SLUG)] == [young["claim_id"]]


# ---------------- landing: advance_landings, land_alive ----------------

def test_a_landing_claim_with_a_merged_result_is_done(env):  # AC-265.7
    rec = put(env, status="landing", pr=PR, land_pid=None, land_starts=1, landed="merged")
    step = dr.advance_landings(env.repo, SLUG)
    assert step.lines == [f"done {rec['unit']}: {PR}"] and dc.load(SLUG, rec["claim_id"])["status"] == "done"


def test_a_landing_claim_with_a_red_result_escalates(env):  # AC-265.7
    rec = put(env, status="landing", pr=PR, land_starts=1, landed="red", landed_summary="ci: tests failed", landed_cause="code")
    step = dr.advance_landings(env.repo, SLUG)
    assert step.lines == [f"escalated {rec['unit']}: ci: tests failed"] and kinds() == ["red"]


def test_a_landing_claim_without_a_result_is_spawned_again_once(env, monkeypatch):  # AC-265.7
    rec = put(env, status="landing", pr=PR, land_starts=1)
    monkeypatch.setattr(dr, "land_alive", lambda pid: False)
    assert dr.advance_landings(env.repo, SLUG).lines == [f"landing {rec['unit']}: {PR}"]
    got = dc.load(SLUG, rec["claim_id"])
    assert got["land_starts"] == 2 and got["land_pid"] == 4242 and got["status"] == "landing"
    monkeypatch.setattr(dr, "land_alive", lambda pid: pid == 4242)
    assert dr.advance_landings(env.repo, SLUG).lines == []                           # still running


def test_a_landing_claim_that_died_twice_is_stuck(env):  # AC-265.7
    rec = put(env, status="landing", pr=PR, land_starts=2)
    step = dr.advance_landings(env.repo, SLUG)
    [need] = step.needs
    assert need["kind"] == "stuck" and dc.load(SLUG, rec["claim_id"])["status"] == "stuck"


def test_a_failed_spawn_is_recorded_as_merge_failed(env, monkeypatch):  # AC-265.7
    rec = put(env, status="landing", pr=PR, land_starts=1)

    def boom(repo, slug, r):
        raise OSError("no exec")
    monkeypatch.setattr(dr, "spawn_land", boom)
    dr.advance_landings(env.repo, SLUG)
    assert dc.load(SLUG, rec["claim_id"])["landed"] == "merge-failed"


def test_land_alive_needs_a_report_or_land_claim_process(monkeypatch):  # AC-265.7
    assert dr.land_alive(None) is False and dr.land_alive(0) is False
    import os
    assert dr.land_alive(os.getpid()) is False                                       # the test runner is neither verb


# ---------------- needs ----------------

def test_publish_writes_the_gate_needs_and_the_given_ones_then_notifies(env, monkeypatch):  # AC-265.7
    calls = []
    monkeypatch.setattr(dr.dispatch_notify, "notify_pass", lambda repo, slug: calls.append(slug))
    need = dr.dispatch_notify.stuck_need(SLUG, {"unit": "issue-1.2", "item": "#1", "key": "issue-1", "run_id": None})
    dr.publish(env.repo, SLUG, du.dispatch_policy.load(env.repo), [need])
    doc = json.loads(ds.needs_path(SLUG).read_text())
    assert [i["id"] for i in doc["items"]] == [need["id"]] and calls == [SLUG]


def test_publish_prints_a_notification_failure_and_never_raises(env, monkeypatch, capsys):  # AC-265.7
    def boom(repo, slug):
        raise RuntimeError("smtp down")
    monkeypatch.setattr(dr.dispatch_notify, "notify_pass", boom)
    dr.publish(env.repo, SLUG, du.dispatch_policy.load(env.repo), [])
    assert "notify failed: smtp down" in capsys.readouterr().err
