"""Spec 265 acceptance tests: the report command (AC-265.7, AC-265.8, AC-265.12 report side) and lost leases.

Seam: `cplat dispatch claim` then `cplat dispatch report-claim <outcome file>` on the dispatcher's machine, in the world of spec 167.
The outcomes are written by hand from the design's table (`support_265.outcome`). The slot is not involved here: its branch is made
in the bare origin by `support_265.push_branch`, the pull request in the fake gh.
"""
import datetime as dt
import json
import time

import pytest

import runs
import support_265 as s
import usage_readings
from dispatch_world import world  # noqa: F401  (fixture)


def claimed(world, **policy):
    s.fix_world(world, **policy)
    return s.claim(world)


def remote_ids(world):
    return [c["claim_id"] for c in world.run("status", "--json").json()["slots"]["remote"]]


def points(doc, found=None):
    found = [] if found is None else found
    if isinstance(doc, dict):
        if "at" in doc and "used" in doc:
            found.append(doc)
        for v in doc.values():
            points(v, found)
    elif isinstance(doc, list):
        for v in doc:
            points(v, found)
    return found


# ---------------------------------------------------------------- AC-265.7: the bookkeeping

def test_the_report_books_usage_readings_and_run_records_and_frees_the_slot_ac_265_7(world):  # AC-265.7
    doc = claimed(world)
    before = s.tokens_used(world)
    at = int(time.time()) - 3 * 3600                                           # taken hours ago on the slot: it keeps its own time
    reading = {"five_hour": [{"at": at, "used": 40, "resets_at": at + 5 * 3600}], "seven_day": []}
    o = s.outcome(doc, "done", readings=reading, run_record=[{"run_id": "r-slot-1", "kind": "headless", "started_at": "2026-11-10T12:00:00"}])
    s.assert_not_released(world)
    r = s.report(world, o)
    assert r.rc == 0 and f"reported {doc['claim_id']}: done" in r.out, r
    s.assert_released(world)                                                   # the GitHub claim goes with the report
    assert s.tokens_used(world) - before == s.BOOKED_TOKENS
    assert [p for p in points(usage_readings.readings()) if p["at"] == at and p["used"] == 40 and "headless" in json.dumps(p)]
    assert "r-slot-1" in [rec.get("run_id") for rec in runs._read_buffer()]
    assert remote_ids(world) == [] and world.plan()["slots"]["free"] == 2
    assert world.worktree("issue-42").exists() is False and world.calls() == []


def test_in_mode_cost_the_reported_cost_is_booked_ac_265_7(world):  # AC-265.7
    doc = claimed(world, budget={"usd_per_day": 50})
    before = world.plan()["cost"]["used_usd"]
    assert s.report(world, s.outcome(doc, "done")).rc == 0
    assert world.plan()["cost"]["used_usd"] - before == pytest.approx(1.25)


def test_in_mode_cost_a_missing_cost_is_priced_from_the_price_table_ac_265_7(world):  # AC-265.7
    import usage_cost
    prices = usage_cost.load_prices()
    model = sorted(prices.models)[0]
    tokens = {"input": 1_000_000, "output": 200_000, "cache_read": 500_000, "cache_write": 100_000}
    expected = usage_cost.model_cost(prices, model, **tokens)
    assert expected and expected > 0
    doc = claimed(world, budget={"usd_per_day": 500})
    before = world.plan()["cost"]["used_usd"]
    usage = {"tokens": tokens, "by_model": {model: tokens}, "model": model, "cost_usd": None, "complete": True}
    assert s.report(world, s.outcome(doc, "done", usage=usage)).rc == 0
    # cost_doc rounds to 2 decimals (test_210_gate): compare at that precision (person, 2026-12-22)
    assert world.plan()["cost"]["used_usd"] - before == pytest.approx(round(expected, 2), abs=0.01)


def test_incomplete_usage_is_booked_as_unknown_like_a_local_unit_ac_265_7(world):  # AC-265.7
    doc = claimed(world)
    usage = {"tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}, "by_model": {}, "model": None,
             "cost_usd": None, "complete": False}
    assert s.report(world, s.outcome(doc, "done", usage=usage)).rc == 0
    plan = world.plan()
    assert plan["tokens"]["unknown"] == ["issue-42.1"] and plan["starts"]["allowed"] is False


def test_a_reached_limit_raises_one_budget_need_and_no_hold_need_ac_265_7(world):  # AC-265.7
    doc = claimed(world, budget={"tokens_per_day": 40_000})
    assert s.desktop_with(world, "budget") == 0
    assert s.report(world, s.outcome(doc, "done")).rc == 0
    for _ in range(2):
        world.run("status"), world.run("plan"), world.run("start", "--once")
    assert len(s.inbox(world, "budget")) == 1 and "hold" not in s.inbox_kinds(world)
    assert s.desktop_with(world, "budget") == 1                                  # notified once
    assert world.run("claim").json()["claim"] is None


def test_ready_to_land_lands_the_pull_request_without_a_local_checkout_ac_265_7(world, monkeypatch):  # AC-265.7
    import contextlib

    import dispatch_claims
    import dispatch_units
    import merge_lock
    doc = claimed(world, slots=1)
    head = s.push_branch(world, "fix/issue-42", "fix.txt")
    url = world.pr(100, "fix/issue-42", closes=[42])
    real, seen = merge_lock.held, []

    @contextlib.contextmanager
    def spy(*args, **kwargs):                    # the merge lock: asked for, and while it is held the claim is landing
        with real(*args, **kwargs) as got:
            record = dispatch_claims.load("acme/shop-api", doc["claim_id"])
            rows = dispatch_claims.slot_rows("acme/shop-api")
            seen.append((record["status"], dispatch_units.occupied(rows, 1)))
            yield got

    monkeypatch.setattr(merge_lock, "held", spy)
    r = s.report(world, s.outcome(doc, "ready-to-land", head_commit=head, pull_request=url))
    assert r.rc == 0, r
    assert seen and all(status == "landing" and busy == 0 for status, busy in seen)       # a landing claim holds no build slot
    assert s.pr_state(world, 100) == "MERGED" and world.issue_of(42)["state"] == "CLOSED"
    assert [e["item"] for e in s.delivered(world)] == ["#42"]
    assert not world.worktree("issue-42").exists() and world.calls() == []
    assert world.run("status", "--json").json()["slots"]["remote"] == []


def test_a_red_pull_request_is_not_landed_and_escalates_ac_265_7(world):  # AC-265.7
    doc = claimed(world)
    head = s.push_branch(world, "fix/issue-42", "fix.txt")
    url = world.pr(100, "fix/issue-42", closes=[42])
    world.set_default_checks([[{"name": "ci", "bucket": "fail"}]])
    r = s.report(world, s.outcome(doc, "ready-to-land", head_commit=head, pull_request=url))
    assert r.rc == 0, r
    assert s.pr_state(world, 100) != "MERGED" and [e["item"] for e in s.escalated(world)] == ["#42"]


def test_done_records_the_delivery_ac_265_7(world):  # AC-265.7
    doc = claimed(world)
    assert s.report(world, s.outcome(doc, "done", pull_request="https://github.com/acme/shop-api/pull/7")).rc == 0
    [d] = s.delivered(world)
    assert d["item"] == "#42" and d["unit"] == "issue-42.1" and d["pr"].endswith("/pull/7")


def test_escalated_labels_comments_and_raises_the_escalation_need_ac_265_7(world):  # AC-265.7
    doc = claimed(world)
    o = s.outcome(doc, "escalated", escalation={"cause": "decision", "reason": "which currency do we show?"})
    assert s.report(world, o).rc == 0
    assert "needs-decision" in world.labels_of(42) and any("which currency" in c for c in world.comments_of(42))
    assert len(s.inbox(world, "escalation")) == 1 and [e["item"] for e in s.escalated(world)] == ["#42"]
    assert remote_ids(world) == []
    s.assert_released(world)
    for _ in range(2):
        world.run("status"), world.run("start", "--once")
    assert s.desktop_with(world, "escalat") == 1                                # notified once (AC-167.8)


def test_unfinished_makes_the_item_ready_again_and_the_second_one_in_a_row_is_stuck_ac_265_7(world):  # AC-265.7
    doc = claimed(world, slots=1)
    assert s.report(world, s.outcome(doc, "unfinished")).rc == 0
    assert world.cand(world.plan(), "#42")["verdict"] == "ready" and s.inbox(world, "stuck") == []
    second = s.claim(world)
    assert second["unit"] == "issue-42.2"
    assert s.report(world, s.outcome(second, "unfinished")).rc == 0
    [need] = s.inbox(world, "stuck")
    assert "42" in json.dumps(need)
    for _ in range(2):
        world.run("status"), world.run("start", "--once")
    assert s.desktop_with(world, "stuck") == 1                                  # notified once
    assert s.claim(world)["claim"] is None                                      # a stuck item is not handed out again


def test_usage_limit_holds_starts_until_the_reset_and_is_no_unfinished_end_ac_265_7(world):  # AC-265.7
    doc = claimed(world, slots=1)
    reset = (dt.datetime.now() + dt.timedelta(hours=2)).astimezone().replace(microsecond=0)
    o = s.outcome(doc, "usage-limit", reset_at=reset.isoformat(timespec="seconds"))
    assert s.report(world, o).rc == 0
    limit = usage_readings.limit()
    assert limit and limit["reset_known"] is True and abs(limit["until"] - reset.timestamp()) < 2
    assert world.plan()["starts"]["allowed"] is False
    doc2 = world.run("claim").json()
    assert doc2["claim"] is None and s.inbox(world, "stuck") == []
    (usage_readings.us.usage_dir() / "limit.json").unlink()                     # the reset has passed
    assert world.cand(world.plan(), "#42")["verdict"] == "ready"
    assert s.claim(world)["unit"] == "issue-42.2"


# ---------------------------------------------------------------- AC-265.8: refusals, repeats, lost leases

def refusal_cases(doc):
    return [("{{ not json", "malformed outcome"),
            (s.outcome(doc, schema=2), "outcome schema 2 is not supported (expected 1)"),
            (s.outcome({**doc, "claim_id": "issue-99.1-deadbeef"}), "unknown claim issue-99.1-deadbeef for acme/shop-api"),
            ({k: v for k, v in s.outcome(doc).items() if k != "usage"}, "malformed outcome"),
            ({k: v for k, v in s.outcome(doc).items() if k != "admission_value"}, "admission_value: missing"),
            (s.outcome(doc, admission_value="other"), f"admission value of {doc['claim_id']} does not match its claim")]


@pytest.mark.parametrize("which", range(6))
def test_a_report_that_does_not_fit_is_refused_and_changes_nothing_ac_265_8(world, which):  # AC-265.8, AC-265.12
    doc = claimed(world)
    s2 = world.plan()
    used, fingerprint = s2["tokens"]["used"], world.fingerprint()
    bad, text = refusal_cases(doc)[which]
    r = s.report(world, bad)
    assert r.rc == 1 and text in r.err, r
    assert s.tokens_used(world) == used and remote_ids(world) == [doc["claim_id"]] and world.fingerprint() == fingerprint


def test_an_admission_value_must_be_presented_ac_265_12(world):  # AC-265.12
    s.fix_world(world)
    doc = s.claim(world, "--admit", s.install_admit(world, default={"admit": True, "value": "grant-9"}))
    assert doc["admission_value"] == "grant-9"
    bad = s.report(world, s.outcome(doc, "done", admission_value="grant-8"))
    assert bad.rc == 1 and remote_ids(world) == [doc["claim_id"]]
    assert s.report(world, s.outcome(doc, "done")).rc == 0 and remote_ids(world) == []


def test_a_report_already_taken_is_acknowledged_and_books_nothing_twice_ac_265_8(world):  # AC-265.8
    doc = claimed(world)
    o = s.outcome(doc, "done")
    assert s.report(world, o).rc == 0
    used = s.tokens_used(world)
    r = s.report(world, o)
    assert r.rc == 0 and f"already reported: {doc['claim_id']}" in r.out, r
    assert s.tokens_used(world) == used and len(s.delivered(world)) == 1


def test_a_lost_lease_frees_the_slot_counts_unfinished_and_never_holds_starts_ac_265_8(world):  # AC-265.8
    doc = claimed(world, slots=1)
    s.later(world, 31)
    assert remote_ids(world) == [doc["claim_id"]]                                # 30 minutes were not asked: the lease is 360
    s.later(world, 360)
    status = world.run("status")
    assert f"lease expired: {doc['claim_id']}" in status.out, status
    sj = world.run("status", "--json").json()
    assert [e["claim_id"] for e in sj["slots"]["expired"]] == [doc["claim_id"]] and sj["slots"]["remote"] == []
    assert sj["tokens"]["unknown"] == ["issue-42.1"]
    s.assert_released(world)                                                     # the lease ran out: the GitHub claim is released
    plan = world.plan()
    assert plan["slots"]["free"] == 1 and plan["tokens"]["unknown"] == ["issue-42.1"] and plan["starts"]["allowed"] is True
    assert world.cand(plan, "#42")["verdict"] == "ready"                         # an unfinished end: ready once more
    day = world.run("report", "--json").json()["days"][0]
    assert day["usage_unknown"] == ["issue-42.1"]
    assert "usage unknown: issue-42.1" in world.run("report").out


def test_a_lease_of_30_minutes_runs_out_after_30_minutes_ac_265_8(world):  # AC-265.8
    s.fix_world(world, slots=1)
    doc = s.claim(world, "--lease", "30")
    s.later(world, 29)
    assert remote_ids(world) == [doc["claim_id"]]
    s.later(world, 2)
    assert remote_ids(world) == [] and f"lease expired: {doc['claim_id']}" in world.run("status").out
    s.assert_released(world)


def test_a_plain_cycle_expires_a_lease_too_ac_265_8(world):  # AC-265.8
    doc = claimed(world, slots=1)
    world.behave(mode="wait")
    s.later(world, 361)
    r = world.run("start", "--once")
    assert r.rc == 0, r
    sj = world.run("status", "--json").json()
    assert [e["claim_id"] for e in sj["slots"]["expired"]] == [doc["claim_id"]] and sj["slots"]["remote"] == []
    s.assert_released(world)


def test_an_outcome_for_a_claim_of_another_repo_is_refused_and_changes_nothing_ac_265_8(world):  # AC-265.8
    doc = claimed(world)
    other = world.state_home / "sdlc-foundry" / "dispatch" / "acme__other-repo" / "claims"
    other.mkdir(parents=True)
    foreign = {**doc, "claim_id": "issue-7.1-0badc0de", "unit": "issue-7.1", "item": "#7", "repo": "acme/other-repo"}
    (other / f"{foreign['claim_id']}.json").write_text(json.dumps({**foreign, "status": "out"}))
    used, fingerprint = s.tokens_used(world), world.fingerprint()
    r = s.report(world, s.outcome(foreign, "done"))
    assert r.rc == 1 and "unknown claim issue-7.1-0badc0de for acme/shop-api" in r.err, r
    assert s.tokens_used(world) == used and world.fingerprint() == fingerprint and remote_ids(world) == [doc["claim_id"]]
    assert json.loads((other / f"{foreign['claim_id']}.json").read_text())["status"] == "out"


def test_a_second_lost_lease_in_a_row_ends_the_item_stuck_with_one_need_ac_265_8(world):  # AC-265.8
    s.fix_world(world, slots=1)
    first = s.claim(world, "--lease", "30")
    s.later(world, 31)
    second = s.claim(world, "--lease", "30")                                     # the next claim command expires the first lease
    assert second["unit"] == "issue-42.2" and second["claim_id"] != first["claim_id"]
    s.later(world, 31)
    for _ in range(2):
        world.run("status"), world.run("plan")
    [need] = s.inbox(world, "stuck")
    assert "slot lost twice" in json.dumps(need)
    assert s.desktop_with(world, "stuck") == 1                                   # one notification, however often it is looked at
    assert [e["item"] for e in s.escalated(world)] == ["#42"] and "slot lost twice" in json.dumps(s.escalated(world))
    assert s.claim(world)["claim"] is None


def test_a_report_for_a_lost_claim_books_the_usage_and_changes_no_item_ac_265_8(world):  # AC-265.8
    doc = claimed(world, slots=1)
    s.later(world, 361)
    world.run("status")
    used = s.tokens_used(world)
    fingerprint = world.fingerprint()
    o = s.outcome(doc, "escalated", escalation={"cause": "decision", "reason": "late news"},
                  run_record=[{"run_id": "r-late-1", "kind": "headless"}])
    r = s.report(world, o)
    assert r.rc == 3 and f"stale claim {doc['claim_id']}: usage booked, outcome ignored" in s.lines_of(r), r
    assert s.tokens_used(world) - used == s.BOOKED_TOKENS
    assert world.fingerprint() == fingerprint and s.inbox(world, "escalation") == [] and "needs-decision" not in world.labels_of(42)
    assert "r-late-1" in [rec.get("run_id") for rec in runs._read_buffer()]
    assert world.plan()["tokens"]["unknown"] == []                              # the usage is known now
    again = s.report(world, o)
    assert again.rc == 0 and f"already reported: {doc['claim_id']}" in again.out and s.tokens_used(world) - used == s.BOOKED_TOKENS
