"""Spec 282 acceptance tests: the dispatcher's events (AC-282.7 remote claims, AC-282.8 a drain, AC-282.10 a failed write) and the
guard AC-282.11 (`cplat dispatch wait` is as before).

Seam: the world of spec 167 (`dispatch_world`) and the helpers of spec 265 (`support_265`); the events are read with `cplat events`
from the same state home. Contract: design.md "Writers" (claim rows, `drained`), "The drain record".
"""
import datetime as dt

import pytest

import support_265 as s265
import support_282 as s
from dispatch_world import SLUG, world  # noqa: F401  (fixture)


def claimed(world, **policy):
    s265.fix_world(world, **policy)
    return s265.claim(world)


def claim_events(doc):
    return [(e["outcome"], e["run_kind"], e["repo"]) for e in s.retained() if e["ref"] == doc["claim_id"]]


def drained():
    return [e for e in s.retained() if e["kind"] == "drained"]


def issue_running(world, unit="issue-1.1", slots=1):
    """One local unit that runs until it is released and then escalates."""
    world.policy(slots=slots)
    world.issue(1, title="issue 1", labels=["triaged", "bug"], created="2026-11-01T08:00:00Z")
    world.behave(unit, then="escalate")
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    assert world.calls_of(unit)


def end_unit(world, unit="issue-1.1"):
    world.release(unit)
    assert world.wait_ended(unit)


# ---------------------------------------------------------------- AC-282.7: a remote claim

@pytest.mark.parametrize("name, extra", [
    ("done", {}),
    ("escalated", {"escalation": {"cause": "decision", "reason": "which currency do we show?"}}),
    ("unfinished", {}),
    ("usage-limit", {"reset_at": (dt.datetime.now() + dt.timedelta(hours=2)).astimezone().isoformat(timespec="seconds")}),
])
def test_an_accepted_outcome_writes_one_run_ended_with_the_claim_id_and_the_reported_outcome_ac_282_7(world, name, extra):  # AC-282.7
    doc = claimed(world)
    r = s265.report(world, s265.outcome(doc, name, **extra))
    assert r.rc == 0, r
    assert claim_events(doc) == [(name, "dispatch", SLUG)]


def test_ready_to_land_writes_the_outcome_and_then_done_when_the_landing_ends_ac_282_7(world):  # AC-282.7
    doc = claimed(world, slots=1)
    head = s265.push_branch(world, "fix/issue-42", "fix.txt")
    url = world.pr(100, "fix/issue-42", closes=[42])
    assert s265.report(world, s265.outcome(doc, "ready-to-land", head_commit=head, pull_request=url)).rc == 0
    assert s265.pr_state(world, 100) == "MERGED"
    assert claim_events(doc) == [("ready-to-land", "dispatch", SLUG), ("done", "dispatch", SLUG)]


def test_a_landing_that_does_not_merge_ends_with_escalated_ac_282_7(world):  # AC-282.7
    doc = claimed(world)
    head = s265.push_branch(world, "fix/issue-42", "fix.txt")
    url = world.pr(100, "fix/issue-42", closes=[42])
    world.set_default_checks([[{"name": "ci", "bucket": "fail"}]])
    assert s265.report(world, s265.outcome(doc, "ready-to-land", head_commit=head, pull_request=url)).rc == 0
    assert [o for o, _, _ in claim_events(doc)] == ["ready-to-land", "escalated"]


def test_a_lease_that_ran_out_writes_one_lost_event_ac_282_7(world):  # AC-282.7
    doc = claimed(world, slots=1)
    s265.later(world, 361)
    for _ in range(2):                                          # however often it is looked at
        world.run("status"), world.run("plan")
    assert claim_events(doc) == [("lost", "dispatch", SLUG)]


def test_a_stale_report_after_a_lost_lease_writes_none_ac_282_7(world):  # AC-282.7
    doc = claimed(world, slots=1)
    s265.later(world, 361)
    world.run("status")
    r = s265.report(world, s265.outcome(doc, "escalated", escalation={"cause": "decision", "reason": "late news"}))
    assert r.rc == 3, r
    assert claim_events(doc) == [("lost", "dispatch", SLUG)]


def test_a_repeated_report_writes_none_ac_282_7(world):  # AC-282.7
    doc = claimed(world)
    o = s265.outcome(doc, "done")
    assert s265.report(world, o).rc == 0
    again = s265.report(world, o)
    assert again.rc == 0 and "already reported" in again.out
    assert claim_events(doc) == [("done", "dispatch", SLUG)]


@pytest.mark.parametrize("which", range(3))
def test_a_refused_report_writes_none_ac_282_7(world, which):  # AC-282.7
    doc = claimed(world)
    bad = ["{{ not json",
           s265.outcome({**doc, "claim_id": "issue-99.1-deadbeef"}),
           s265.outcome(doc, admission_value="other")][which]
    assert s265.report(world, bad).rc == 1
    assert [e for e in s.retained() if e["run_kind"] == "dispatch"] == []


def test_neither_the_claim_nor_the_outcome_document_carries_events_and_the_slots_stay_there_ac_282_7(world):  # AC-282.7
    s265.route_clones(world)
    s265.install_slot(world, {"then": "done"})
    s265.fix_world(world)
    doc = s265.claim(world)
    r, out = s265.build(world, doc)
    assert r.rc == 0, r
    outcome = s265.load(out)
    for document in (doc, outcome):
        assert not [k for k in document if "event" in k or k in ("position", "seq", "list")], sorted(document)
    assert s.retained() == []                                  # nothing at all from the slot's machine reached this list


# ---------------------------------------------------------------- AC-282.8: a drain

def test_a_drain_with_nothing_running_writes_drained_at_once_ac_282_8(world):  # AC-282.8
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    [e] = drained()
    assert (e["repo"], e["ref"], e["run_kind"], e["outcome"]) == (SLUG, None, None, "done")


def test_one_drain_never_writes_two_events_ac_282_8(world):  # AC-282.8
    world.policy(slots=1)
    world.run("pause", "--drain")
    for argv in (["pause", "--drain"], ["status"], ["plan"], ["start", "--once"], ["start", "--once"]):
        world.run(*argv)
    assert len(drained()) == 1


def test_a_drain_writes_drained_in_the_cycle_that_sees_the_last_unit_end_ac_282_8(world):  # AC-282.8
    issue_running(world)
    assert world.run("pause", "--drain").rc == 0
    assert drained() == []                                      # a unit still runs
    world.run("start", "--once")
    assert drained() == []
    end_unit(world)
    r = world.run("start", "--once")
    assert r.rc == 0, r
    assert len(drained()) == 1
    for argv in (["start", "--once"], ["status"], ["plan"], ["pause", "--drain"]):
        world.run(*argv)
    assert len(drained()) == 1


def test_a_drain_ended_by_resume_before_it_drained_writes_none_ac_282_8(world):  # AC-282.8
    issue_running(world)
    world.run("pause", "--drain")
    assert world.run("resume").rc == 0
    end_unit(world)
    for _ in range(2):
        world.run("start", "--once")
    assert drained() == []


@pytest.mark.parametrize("verb", ["status", "plan"])
def test_without_a_loop_the_next_status_or_plan_writes_drained_once_the_remote_claim_ended_ac_282_8(world, verb):  # AC-282.8
    doc = claimed(world, slots=2)
    assert world.run("pause", "--drain").rc == 0
    assert drained() == []                                      # a remote slot still builds
    assert world.run(verb).rc == 0 and drained() == []
    assert s265.report(world, s265.outcome(doc, "done")).rc == 0
    assert world.run(verb).rc == 0
    assert len(drained()) == 1
    world.run(verb)
    assert len(drained()) == 1


def test_a_drain_ends_the_same_when_its_event_cannot_be_written_ac_282_10(world):  # AC-282.10
    world.policy(slots=1)
    s.block_events()
    r = world.run("pause", "--drain")
    assert r.rc == 0 and "draining" in r.out and not s.notes(r.out)
    assert len(s.notes(r.err)) == 1
    assert world.run("status", "--json").json()["paused"] == "drain"


def test_a_report_ends_the_same_when_its_event_cannot_be_written_ac_282_10(world):  # AC-282.10
    doc = claimed(world, slots=1)
    s.block_events()
    r = s265.report(world, s265.outcome(doc, "done"))
    assert r.rc == 0 and f"reported {doc['claim_id']}: done" in r.out and not s.notes(r.out)
    assert len(s.notes(r.err)) == 2  # two events: the claim's and its run record's run-ended (design A11)
    assert [c["claim_id"] for c in world.run("status", "--json").json()["slots"]["remote"]] == []     # the slot is free as without events


def test_a_lost_lease_ends_the_same_when_its_event_cannot_be_written_ac_282_10(world):  # AC-282.10
    doc = claimed(world, slots=1)
    s.block_events()
    s265.later(world, 361)
    r = world.run("status")
    assert r.rc == 0 and f"lease expired: {doc['claim_id']}" in r.out and not s.notes(r.out)
    assert len(s.notes(r.err)) == 2  # two events: the claim's and its run record's run-ended (design A11)
    again =world.run("status")
    assert again.rc == 0 and s.notes(again.err) == []                                   # the lease is lost once


def test_a_landing_ends_the_same_when_its_events_cannot_be_written_ac_282_10(world):  # AC-282.10
    doc = claimed(world, slots=1)
    head = s265.push_branch(world, "fix/issue-42", "fix.txt")
    url = world.pr(100, "fix/issue-42", closes=[42])
    s.block_events()
    r = s265.report(world, s265.outcome(doc, "ready-to-land", head_commit=head, pull_request=url))
    assert r.rc == 0, r
    assert s265.pr_state(world, 100) == "MERGED"
    assert len(s.notes(r.err)) >= 2                    # one note per event: the outcome's, the landing's (and the merge's)


# ---------------------------------------------------------------- AC-282.11: `cplat dispatch wait` is as before

def escalate_once(world):
    world.policy(slots=1)
    world.issue(1, title="issue 1")
    world.behave("issue-1.1", mode="now", then="escalate", reason="escalated: tests keep failing")
    world.run("start", "--once")
    world.wait_ended("issue-1.1")
    world.run("start", "--once")


def test_wait_reports_an_escalation_once_and_then_idle_ac_282_11(world):  # AC-282.11 (guard)
    escalate_once(world)
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 1 and r.lines[0].startswith("ESCALATED:") and "issue-1.1" in r.lines[0] and "tests keep failing" in r.lines[0], r
    again = world.run("wait", "--timeout", "1")
    assert again.rc == 0 and again.lines[0].startswith("IDLE:"), again


def test_other_readers_of_the_dispatcher_do_not_hide_an_event_from_wait_ac_282_11(world):  # AC-282.11 (guard)
    escalate_once(world)
    for argv in (["status", "--json"], ["report", "--json"], ["inbox", "--json"], ["plan", "--json"]):
        world.run(*argv)                                         # no reader but `wait` marks an event as seen
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 1 and r.lines[0].startswith("ESCALATED:") and "tests keep failing" in r.lines[0], r
    assert world.run("wait", "--timeout", "1").lines[0].startswith("IDLE:")


def test_wait_reports_a_red_event_once_and_then_idle_ac_282_11(world):  # AC-282.11 (guard)
    doc = claimed(world, slots=1)
    head = s265.push_branch(world, "fix/issue-42", "fix.txt")
    url = world.pr(100, "fix/issue-42", closes=[42])
    world.set_default_checks([[{"name": "ci", "bucket": "fail"}]])
    assert s265.report(world, s265.outcome(doc, "ready-to-land", head_commit=head, pull_request=url)).rc == 0
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 1 and r.lines[0].startswith("RED:") and "#42" in r.lines[0] and "/pull/100" in r.lines[0], r
    again = world.run("wait", "--timeout", "1")
    assert again.rc == 0 and again.lines[0].startswith("IDLE:"), again


def test_wait_exits_2_with_timeout_and_the_running_units_ac_282_11(world):  # AC-282.11 (guard)
    issue_running(world)
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 2, r
    assert r.lines[0] == "TIMEOUT: 1 unit(s) running after 1s", r


def test_followers_that_read_events_disturb_no_other_reader_and_not_wait_ac_282_3(world):  # AC-282.3
    escalate_once(world)
    for _ in range(3):                                          # followers read everything, from several positions
        r = s.cli()
        assert r.rc == 0
        for e in r.events:
            assert s.cli("--after", e["position"]).rc == 0
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 1 and r.lines[0].startswith("ESCALATED:") and "tests keep failing" in r.lines[0], r
    for _ in range(2):
        s.cli()
    again = world.run("wait", "--timeout", "1")
    assert again.rc == 0 and again.lines[0].startswith("IDLE:"), again


def test_the_event_of_a_drain_does_not_change_what_wait_shows_ac_282_8(world):  # AC-282.8
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0 and len(drained()) == 1
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 0 and r.lines[0].startswith("IDLE:"), r
