"""Spec 302 acceptance tests: waiting for a drain ends when the last unit has ended (AC-302.1 to AC-302.6).

Seam: the world of spec 167 (`dispatch_world`), driven through `cplat.main(["dispatch", ...])`; the clock is `ds.now` (the world's
fake clock). The loops of the two waits run on a scripted clock: `dispatch_drain_wait.wait(repo, slug, since, timeout, *, sleep, clock)`
and `dispatch_view.wait_result(slug, timeout, *, repo, sleep, clock)` (design.md "Contract"; plan.md task 4), so 60 seconds take no
time and a hook in `sleep` ends a unit or lifts the drain between two looks.

Times are local `HH:MM`; the world's clock starts on 2026-11-10 12:00, so `since` of a drain begun at once is `12:00`.
"""
import contextlib
import datetime as dt
import json
import re

import pytest

import dispatch_state as ds
from dispatch_world import SLUG, world  # noqa: F401  (fixture)

DRAINING = "draining: running units finish, nothing new starts"
USE = "(cplat dispatch pause --drain --wait [--timeout S])"
GONE = "GONE: no dispatcher process runs (cplat dispatch start)"
LIFTED = "LIFTED: the drain was lifted before it was over"
DRAIN_PAGE = "| drained_since | string | yes | When the current drain was over (UTC), null when no drain is over. |"


class Time:
    """A scripted clock: `sleep` moves it and calls the test's hook first."""

    def __init__(self, hook=None):
        self.t, self.looks, self.hook = 1000.0, 0, hook

    def clock(self):
        return self.t

    def sleep(self, seconds):
        self.looks += 1
        assert self.looks < 2000, "the wait never ended"
        if self.hook:
            self.hook(self, self.looks)
        self.t += seconds

    def passed(self, start=1000.0):
        return self.t - start


def at(hour, minute=0, day=10):
    return dt.datetime(2026, 11, day, hour, minute)


def units_running(world, n=1, slots=None, then="escalate"):
    """`n` local units that run until they are released; each ends with `then`."""
    world.policy(slots=slots or n)
    for i in range(1, n + 1):
        world.issue(i, title=f"issue {i}", labels=["triaged", "bug"], created=f"2026-11-0{i}T08:00:00Z")
        world.behave(f"issue-{i}.1", then=then, reason="3 CI fix rounds without progress")
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    for i in range(1, n + 1):
        assert world.calls_of(f"issue-{i}.1")


def end_unit(world, unit):
    world.release(unit)
    assert world.wait_ended(unit)
    assert world.run("start", "--once").rc == 0


def since_of(world):
    return world.state()["drain"]["since"]


def entry(unit, item, outcome, ended, reason=None, pr=None):
    return {"unit": unit, "item": item, "kind": "fix", "mode": "single", "outcome": outcome, "pr": pr, "tokens": 10, "reason": reason,
            "started_at": "2026-11-10T11:00:00", "ended_at": ended, "run_id": f"run-{unit}"}


def seed_history(world, *entries):
    world.write_state(history=list(entries))


def drained_now(world, *entries):
    """A drain begun and over at 12:00 with nothing running, then `entries` in the history."""
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    seed_history(world, *entries)


THREE = (entry("issue-7.1", "#7", "done", "2026-11-10T12:05:00", pr="https://github.com/acme/shop-api/pull/7"),
         entry("spec-012.1", "spec-012", "escalated", "2026-11-10T12:06:00", reason="3 CI fix rounds without progress"),
         entry("issue-9.1", "#9", "lost", "2026-11-10T12:07:00", reason="lost"))
THREE_LINES = ["  issue-7.1 #7 shipped", "  spec-012.1 spec-012 escalated: 3 CI fix rounds without progress", "  issue-9.1 #9 failed: lost"]


@contextlib.contextmanager
def loop_held():
    """A dispatcher process that runs: the loop lock is held (as in test_193_verbs)."""
    with ds.loop_lock(SLUG):
        yield


def unsettle(world):
    """Take `written` from the drain record, as if no cycle had seen the drain end: only a reader that settles writes it again."""
    assert ds.load(SLUG)["drain"]["written"]
    ds.update(SLUG, lambda st: st["drain"].update(written=None))


def begin_unsettled(world):
    """A drain begun without any verb that settles it (no `pause`, no cycle): `written` is unset and nothing runs."""
    world._patch_clock()
    ds.pause(SLUG, drain=True)
    assert ds.load(SLUG)["drain"]["written"] is None


def queued_under_drain(world):
    """An item that waits in the queue for a free slot while a drain is over."""
    world.policy(slots=1)
    world.issue(1, title="issue 1", labels=["triaged", "bug"])
    assert world.run("pause", "--drain").rc == 0
    assert world.run("start", "--once").rc == 0
    assert (world.state().get("last_cycle") or {}).get("queue"), "the fixture needs a full queue"


# ---------------------------------------------------------------- AC-302.1: the wait ends with the drain

def test_a_drain_that_is_already_over_returns_at_once_without_a_dispatcher_ac_302_1(world):  # AC-302.1
    world.policy(slots=1)
    r = world.run("pause", "--drain", "--wait")
    assert r.rc == 0, r
    assert r.lines == [DRAINING, "DRAINED: since 12:00"], r


def test_the_same_output_and_exit_while_a_dispatcher_process_runs_ac_302_1(world):  # AC-302.1
    world.policy(slots=1)
    with loop_held():
        r = world.run("pause", "--drain", "--wait")
        assert r.rc == 0 and r.lines == [DRAINING, "DRAINED: since 12:00"], r
        seed_history(world, *THREE)
        again = world.run("pause", "--drain", "--wait")
    assert again.rc == 0 and again.lines == [DRAINING, "DRAINED: since 12:00", *THREE_LINES], again


def test_the_wait_settles_a_drain_itself_when_no_cycle_did_ac_302_1(world):  # AC-302.1
    import dispatch_drain_wait
    world.policy(slots=1)
    begin_unsettled(world)
    tm = Time()
    code, lines = dispatch_drain_wait.wait(world.repo, SLUG, since_of(world), 540, sleep=tm.sleep, clock=tm.clock)
    assert code == 0 and lines[0] == "DRAINED: since 12:00", lines
    assert tm.looks <= 1 and world.state()["drain"]["written"]


@pytest.mark.parametrize("seconds, expected", [(None, 540), (1, 1), (7200, 7200)])
def test_the_time_limit_is_540_by_default_and_1_to_7200_are_allowed_ac_302_2(world, monkeypatch, seconds, expected):  # AC-302.2
    import dispatch_drain_wait
    seen = []
    monkeypatch.setattr(dispatch_drain_wait, "wait", lambda repo, slug, since, timeout, **kw: (seen.append(timeout), (0, ["DRAINED: since 12:00"]))[1])
    world.policy(slots=1)
    r = world.run("pause", "--drain", "--wait", *(["--timeout", str(seconds)] if seconds else []))
    assert r.rc == 0, r
    assert seen == [expected]


def test_it_lists_the_ended_units_one_line_each_and_exits_0_also_for_an_escalation_or_failure_ac_302_1(world):  # AC-302.1
    drained_now(world, entry("issue-3.1", "#3", "done", "2026-11-10T11:00:00"), *THREE)     # the first one ended before the drain began
    r = world.run("pause", "--drain", "--wait")
    assert r.rc == 0, r
    assert r.lines == [DRAINING, "DRAINED: since 12:00", *THREE_LINES], r


def test_a_stuck_unit_counts_as_escalated_and_any_other_outcome_as_failed_ac_302_1(world):  # AC-302.1
    drained_now(world, entry("issue-1.1", "#1", "stuck", "2026-11-10T12:01:00", reason="ended twice\nwithout finishing"),
                entry("issue-2.1", "#2", "failed", "2026-11-10T12:02:00", reason="the tests crash"),
                entry("issue-3.1", "#3", "abandoned", "2026-11-10T12:03:00"))
    r = world.run("pause", "--drain", "--wait")
    assert r.rc == 0, r
    assert r.lines[2:] == ["  issue-1.1 #1 escalated: ended twice without finishing", "  issue-2.1 #2 failed: the tests crash",
                           "  issue-3.1 #3 failed: abandoned"], r


def test_the_time_has_the_date_in_front_when_it_is_not_today_ac_302_1(world):  # AC-302.1
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    world.set_now(at(9, 30, day=11))
    r = world.run("pause", "--drain", "--wait")
    assert r.rc == 0 and r.lines[1] == "DRAINED: since 2026-11-10 12:00", r


def test_the_wait_returns_within_30_seconds_after_the_last_unit_ended_ac_302_1(world):  # AC-302.1
    import dispatch_drain_wait
    units_running(world)
    assert world.run("pause", "--drain").rc == 0
    since = since_of(world)
    ended_at = []

    def hook(clock, n):
        if n == 3:
            end_unit(world, "issue-1.1")
            ended_at.append(clock.t)
    tm = Time(hook)
    code, lines = dispatch_drain_wait.wait(world.repo, SLUG, since, 540, sleep=tm.sleep, clock=tm.clock)
    assert code == 0, lines
    assert ended_at and tm.t - ended_at[0] <= 30
    assert lines[0].startswith("DRAINED: since ")
    assert lines[1].startswith("  issue-1.1 #1 escalated: "), lines


def test_an_escalation_does_not_end_the_wait_and_stays_unseen_for_dispatch_wait_ac_302_1(world):  # AC-302.1
    import dispatch_drain_wait
    units_running(world, n=2)
    assert world.run("pause", "--drain").rc == 0
    since = since_of(world)

    def hook(clock, n):
        if n == 2:
            end_unit(world, "issue-1.1")                        # escalates: the other unit still runs
        if n == 6:
            end_unit(world, "issue-2.1")
    tm = Time(hook)
    code, lines = dispatch_drain_wait.wait(world.repo, SLUG, since, 540, sleep=tm.sleep, clock=tm.clock)
    assert code == 0 and tm.looks >= 6, (code, lines)
    assert sorted(ln.split()[0] for ln in lines[1:]) == ["issue-1.1", "issue-2.1"]
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 1 and r.lines[0].startswith("ESCALATED:") and "issue-1.1" in r.lines[0], r


def test_pause_is_a_detached_wait_under_headless_only_with_wait_ac_302_1(world, monkeypatch):  # AC-302.1
    import waitdetach
    monkeypatch.setenv("CPLAT_HEADLESS", "1")
    monkeypatch.delenv("CPLAT_WAIT_CHILD", raising=False)
    monkeypatch.chdir(world.repo)
    assert waitdetach.wanted(["dispatch", "pause", "--drain", "--wait"])
    assert waitdetach._matches(["dispatch", "pause", "--drain", "--wait"]) is not None
    assert waitdetach._matches(["dispatch", "pause", "--drain"]) is None
    assert not waitdetach.wanted(["dispatch", "pause", "--drain"])
    assert not waitdetach.wanted(["dispatch", "pause"])
    assert not waitdetach.wanted(["dispatch", "resume"])


# ---------------------------------------------------------------- AC-302.2: the time limit

def test_a_drain_that_is_not_over_ends_with_timeout_and_exit_2_ac_302_2(world):  # AC-302.2
    units_running(world)
    r = world.run("pause", "--drain", "--wait", "--timeout", "1")
    assert r.rc == 2, r
    assert r.lines[0] == DRAINING and r.lines[1] == "TIMEOUT: 1 unit(s) running after 1s", r
    assert re.fullmatch(r"  issue-1\.1 #1 \S+ since \d\d:\d\d", r.lines[2]), r
    assert world.state()["steering"]["paused"] == "drain"       # the drain goes on


def test_the_same_command_waits_again_for_the_same_drain_with_all_its_ended_units_ac_302_2(world):  # AC-302.2
    units_running(world, n=2)
    assert world.run("pause", "--drain", "--wait", "--timeout", "1").rc == 2
    since = since_of(world)
    end_unit(world, "issue-1.1")
    r = world.run("pause", "--drain", "--wait", "--timeout", "1")
    assert r.rc == 2 and r.lines[1] == "TIMEOUT: 1 unit(s) running after 1s", r
    assert "  issue-1.1 #1 escalated: 3 CI fix rounds without progress" in r.lines, r
    assert since_of(world) == since                               # a drain that runs keeps its since
    end_unit(world, "issue-2.1")
    r = world.run("pause", "--drain", "--wait", "--timeout", "1")
    assert r.rc == 0 and r.lines[1] == "DRAINED: since 12:00", r
    assert [ln.split()[0] for ln in r.lines[2:]] == ["issue-1.1", "issue-2.1"], r


# ---------------------------------------------------------------- AC-302.3: gone, lifted, wrong use

def gone_after(world, alive, timeout=600):
    """Issue 1 still runs and issue 2 ended during the drain."""
    import dispatch_drain_wait
    units_running(world, n=2)
    assert world.run("pause", "--drain").rc == 0
    end_unit(world, "issue-2.1")
    tm = Time()
    world.mp.setattr(ds, "loop_alive", lambda slug: alive(tm.passed()))
    code, lines = dispatch_drain_wait.wait(world.repo, SLUG, since_of(world), timeout, sleep=tm.sleep, clock=tm.clock)
    return code, lines, tm


def test_no_dispatcher_for_60_seconds_ends_with_gone_the_open_and_the_ended_units_ac_302_3(world):  # AC-302.3
    code, lines, tm = gone_after(world, lambda s: False)
    assert code == 3, lines
    assert 60 <= tm.passed() < 70, tm.passed()
    assert lines[0] == GONE
    assert re.fullmatch(r"  issue-1\.1 #1 \S+ since \d\d:\d\d", lines[1]), lines
    assert lines[-1] == "  issue-2.1 #2 escalated: 3 CI fix rounds without progress", lines


def test_a_dispatcher_that_is_back_within_the_minute_does_not_end_the_wait_ac_302_3(world):  # AC-302.3
    code, lines, tm = gone_after(world, lambda s: 30 <= s < 40)   # gone, back for 10 s, gone again: a restart
    assert code == 3 and lines[0] == GONE, lines
    assert tm.passed() >= 100, tm.passed()                        # the 60 seconds start again when the loop held the lock
    assert lines[-1] == "  issue-2.1 #2 escalated: 3 CI fix rounds without progress", lines


def lift_by_resume(world):
    assert world.run("resume").rc == 0


def lift_by_pause(world):
    assert world.run("pause").rc == 0


def lift_by_build(world):
    with loop_held():
        assert world.run("build", "--slots", "2").rc == 0


@pytest.mark.parametrize("lift", [lift_by_resume, lift_by_pause, lift_by_build], ids=["resume", "pause", "build"])
def test_a_drain_lifted_before_it_is_over_ends_with_lifted_and_exit_1_ac_302_3(world, lift):  # AC-302.3
    import dispatch_drain_wait
    units_running(world, n=2)
    assert world.run("pause", "--drain").rc == 0
    since = since_of(world)

    def hook(clock, n):
        if n == 2:
            end_unit(world, "issue-1.1")
        if n == 4:
            lift(world)
    tm = Time(hook)
    code, lines = dispatch_drain_wait.wait(world.repo, SLUG, since, 540, sleep=tm.sleep, clock=tm.clock)
    assert code == 1, lines
    assert lines[0] == LIFTED and lines[1].startswith("  issue-1.1 #1 escalated: "), lines
    assert len(lines) == 2


def remote_claim(world):
    """A remote claim that holds one slot of the repo."""
    import support_265 as s265
    s265.fix_world(world, slots=2)
    return s265.claim(world)


def test_a_remote_claim_counts_as_an_open_unit_and_then_as_an_ended_one_ac_302_3(world):  # AC-302.3
    import dispatch_drain_wait
    import support_265 as s265
    doc = remote_claim(world)
    assert world.run("pause", "--drain").rc == 0
    since = since_of(world)
    tm = Time()
    world.mp.setattr(ds, "loop_alive", lambda slug: False)
    code, lines = dispatch_drain_wait.wait(world.repo, SLUG, since, 600, sleep=tm.sleep, clock=tm.clock)
    assert code == 3 and lines[0] == GONE, lines
    assert re.fullmatch(rf"  remote {re.escape(doc['claim_id'])} \S+ lease until \d\d:\d\d", lines[1]), lines
    assert s265.report(world, s265.outcome(doc, "done")).rc == 0
    code, lines = dispatch_drain_wait.wait(world.repo, SLUG, since, 600, sleep=tm.sleep, clock=tm.clock)
    assert code == 0 and lines[0] == "DRAINED: since 12:00", lines
    assert [ln for ln in lines[1:] if ln.startswith(f"  {doc['unit']} ") and ln.endswith(" shipped")], lines


def test_a_drain_wait_on_a_remote_claim_times_out_with_its_lease_line_ac_302_2(world):  # AC-302.2
    doc = remote_claim(world)
    r = world.run("pause", "--drain", "--wait", "--timeout", "1")
    assert r.rc == 2 and r.lines[1] == "TIMEOUT: 1 unit(s) running after 1s", r
    assert re.fullmatch(rf"  remote {re.escape(doc['claim_id'])} \S+ lease until \d\d:\d\d", r.lines[2]), r


def test_a_drain_wait_ends_when_the_last_remote_claim_reported_ac_302_1(world):  # AC-302.1
    import support_265 as s265
    doc = remote_claim(world)
    assert world.run("pause", "--drain").rc == 0
    assert s265.report(world, s265.outcome(doc, "done")).rc == 0
    r = world.run("pause", "--drain", "--wait", "--timeout", "1")
    assert r.rc == 0 and r.lines[1] == "DRAINED: since 12:00", r
    assert [ln for ln in r.lines[2:] if ln.startswith(f"  {doc['unit']} ") and ln.endswith(" shipped")], r


def test_a_drain_lifted_and_begun_again_is_another_drain_ac_302_3(world):  # AC-302.3
    import dispatch_drain_wait
    units_running(world)
    assert world.run("pause", "--drain").rc == 0
    since = since_of(world)

    def hook(clock, n):
        if n == 2:
            assert world.run("resume").rc == 0
            world.set_now(at(12, 30))
            assert world.run("pause", "--drain").rc == 0
    tm = Time(hook)
    code, lines = dispatch_drain_wait.wait(world.repo, SLUG, since, 540, sleep=tm.sleep, clock=tm.clock)
    assert code == 1 and lines[0] == LIFTED, lines


@pytest.mark.parametrize("argv, message", [
    (["pause", "--wait"], f"ERROR: --wait needs --drain {USE}"),
    (["pause", "--drain", "--timeout", "5"], f"ERROR: --timeout needs --wait {USE}"),
    (["pause", "--drain", "--wait", "--timeout", "0"], "ERROR: --timeout 0 is not allowed (allowed: 1..7200 seconds)"),
    (["pause", "--drain", "--wait", "--timeout", "7201"], "ERROR: --timeout 7201 is not allowed (allowed: 1..7200 seconds)"),
    (["pause", "--drain", "--wait", "--timeout", "soon"], "ERROR: --timeout soon is not allowed (allowed: 1..7200 seconds)"),
])
def test_wrong_use_exits_1_names_the_use_and_begins_no_drain_ac_302_3(world, argv, message):  # AC-302.3
    r = world.run(*argv)
    assert r.rc == 1, r
    assert message in r.err.splitlines(), r
    assert r.out == ""
    st = world.state()
    assert (st.get("steering") or {}).get("paused") is None and not st.get("drain"), st


# ---------------------------------------------------------------- AC-302.4: `cplat dispatch wait`

def test_wait_ends_with_idle_and_the_drain_when_it_is_over_although_the_queue_is_full_ac_302_4(world):  # AC-302.4
    queued_under_drain(world)
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 0, r
    assert r.lines[0].startswith("IDLE:") and "drained since 12:00" in r.lines[0], r


def test_wait_lists_the_ended_units_after_the_first_line_ac_302_4(world):  # AC-302.4
    queued_under_drain(world)
    seed_history(world, *THREE)
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 0 and r.lines[0].startswith("IDLE:") and "drained since 12:00" in r.lines[0], r
    assert r.lines[1:4] == THREE_LINES, r


def test_wait_returns_within_30_seconds_when_the_drain_becomes_over_ac_302_4(world):  # AC-302.4
    import dispatch_view
    units_running(world)
    world.issue(5, title="issue 5", labels=["triaged", "bug"], created="2026-11-05T08:00:00Z")   # queued behind the running unit
    assert world.run("pause", "--drain").rc == 0
    ended_at = []

    def hook(clock, n):
        if n == 3:
            end_unit(world, "issue-1.1")
            for e in ds.events_unseen(SLUG, ("escalated", "red", "stuck")):      # an escalation this wait showed already
                ds.mark_seen(SLUG, e["seq"])
            ended_at.append(clock.t)
    tm = Time(hook)
    code, lines = dispatch_view.wait_result(SLUG, 540, repo=world.repo, sleep=tm.sleep, clock=tm.clock)
    assert ended_at, "the unit never ended"
    assert code == 0, (code, lines)
    assert lines[0].startswith("IDLE:") and "drained since " in lines[0], lines
    assert lines[1] == "  issue-1.1 #1 escalated: 3 CI fix rounds without progress", lines
    assert 0 <= tm.t - ended_at[0] <= 30


def test_an_escalation_not_shown_yet_still_ends_the_wait_first_with_exit_1_ac_302_4(world):  # AC-302.4
    units_running(world)
    assert world.run("pause", "--drain").rc == 0
    end_unit(world, "issue-1.1")
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 1 and r.lines[0].startswith("ESCALATED:") and "issue-1.1" in r.lines[0], r
    again = world.run("wait", "--timeout", "1")
    assert again.rc == 0 and again.lines[0].startswith("IDLE:") and "drained since " in again.lines[0], again
    assert again.lines[1] == "  issue-1.1 #1 escalated: 3 CI fix rounds without progress", again


def test_wait_exits_3_during_a_drain_when_the_dispatcher_is_gone_ac_302_4(world):  # AC-302.4
    import dispatch_view
    units_running(world, n=2)
    assert world.run("pause", "--drain").rc == 0
    end_unit(world, "issue-2.1")
    assert world.run("wait", "--timeout", "1").rc == 1            # shows the escalation of issue-2.1 first
    tm = Time()
    world.mp.setattr(ds, "loop_alive", lambda slug: False)
    code, lines = dispatch_view.wait_result(SLUG, 600, repo=world.repo, sleep=tm.sleep, clock=tm.clock)
    assert code == 3 and 60 <= tm.passed() < 70, (code, tm.passed(), lines)
    assert lines[0] == GONE
    assert re.fullmatch(r"  issue-1\.1 #1 \S+ since \d\d:\d\d", lines[1]), lines
    assert lines[-1] == "  issue-2.1 #2 escalated: 3 CI fix rounds without progress", lines


def test_wait_settles_a_drain_itself_when_no_cycle_did_ac_302_4(world):  # AC-302.4
    queued_under_drain(world)
    unsettle(world)
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 0 and r.lines[0].startswith("IDLE:") and "drained since 12:00" in r.lines[0], r


def test_the_idle_line_has_the_date_in_front_when_the_drain_ended_on_another_day_ac_302_4(world):  # AC-302.4
    queued_under_drain(world)
    world.set_now(at(9, 30, day=11))
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 0 and r.lines[0].startswith("IDLE:") and "drained since 2026-11-10 12:00" in r.lines[0], r


def test_when_the_drain_is_lifted_wait_goes_on_as_a_normal_wait_ac_302_4(world):  # AC-302.4
    import dispatch_view
    units_running(world)
    assert world.run("pause", "--drain").rc == 0

    def hook(clock, n):
        if n == 2:
            assert world.run("resume").rc == 0
    tm = Time(hook)
    world.mp.setattr(ds, "loop_alive", lambda slug: False)        # a gone dispatcher does not end a wait without a drain
    code, lines = dispatch_view.wait_result(SLUG, 120, repo=world.repo, sleep=tm.sleep, clock=tm.clock)
    assert code == 2 and lines[0] == "TIMEOUT: 1 unit(s) running after 120s", (code, lines)


def test_without_a_drain_a_full_queue_keeps_the_wait_running_ac_302_4(world):  # AC-302.4 (guard)
    world.policy(slots=1)
    world.issue(1, title="issue 1", labels=["triaged", "bug"])
    world.behave(mode="wait")
    world.issue(2, title="issue 2", labels=["triaged", "bug"], created="2026-11-02T08:00:00Z")
    assert world.run("start", "--once").rc == 0
    r = world.run("wait", "--timeout", "1")
    assert r.rc == 2 and r.lines[0] == "TIMEOUT: 1 unit(s) running after 1s", r


# ---------------------------------------------------------------- AC-302.5: status

def head(world, *argv):
    r = world.run("status", *argv)
    assert r.rc == 0, r
    return r.lines[0]


def test_status_says_since_when_a_drain_is_over_ac_302_5(world):  # AC-302.5
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    assert head(world) == "dispatcher: not running  [drain]  drained since 12:00"


def drained_since(world):
    """The `drained_since` of `status --json`; a missing field is no null."""
    return world.run("status", "--json").json().get("drained_since", "missing")


def test_status_is_as_before_while_units_run_ac_302_5(world):  # AC-302.5
    units_running(world)
    assert world.run("pause", "--drain").rc == 0
    assert head(world) == "dispatcher: not running  [drain]"
    assert drained_since(world) is None


def test_a_plain_pause_after_the_drain_was_over_shows_no_drained_since_ac_302_5(world):  # AC-302.5
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    assert "drained since 12:00" in head(world)                    # the drain is over ...
    assert drained_since(world) not in (None, "missing")
    assert world.run("pause").rc == 0                              # ... and a plain pause lifts it
    assert "drained since" not in head(world)
    assert drained_since(world) is None


def test_the_status_line_settles_a_drain_no_cycle_settled_ac_302_5(world):  # AC-302.5
    world.policy(slots=1)
    begin_unsettled(world)
    assert head(world) == "dispatcher: not running  [drain]  drained since 12:00"
    assert drained_since(world) not in (None, "missing")


def test_the_status_line_with_a_running_dispatcher_ac_302_5(world):  # AC-302.5
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    with loop_held():
        assert re.fullmatch(r"dispatcher: running \(pid [^)]*\)  \[drain\]  drained since 12:00", head(world)), head(world)


def test_the_status_line_has_the_date_in_front_when_the_drain_ended_on_another_day_ac_302_5(world):  # AC-302.5
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    world.set_now(at(9, 30, day=11))
    assert head(world) == "dispatcher: not running  [drain]  drained since 2026-11-10 12:00"


def test_status_json_has_drained_since_as_a_utc_time_or_null_ac_302_5(world):  # AC-302.5
    units_running(world)
    assert drained_since(world) is None
    assert world.run("pause", "--drain").rc == 0
    assert drained_since(world) is None                           # a unit still runs
    end_unit(world, "issue-1.1")
    written = world.state()["drain"]["written"]
    assert drained_since(world) == written and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", written)
    assert world.run("resume").rc == 0
    assert drained_since(world) is None


def test_the_page_of_public_json_outputs_lists_drained_since_ac_302_5():  # AC-302.5
    from pathlib import Path
    page = (Path(__file__).resolve().parents[2] / "docs" / "JSON-OUTPUTS.md").read_text()
    assert DRAIN_PAGE in page.splitlines()


# ---------------------------------------------------------------- AC-302.6: the notice

def notices(world):
    return [t for t, _ in world.desktop if t.startswith("drained:")]


def notice(since="12:00", a=0, b=0, c=0):
    return f"drained: {SLUG}: no unit runs since {since} ({a} shipped, {b} escalated, {c} failed)"


def notify_yaml(world, text):
    import notify_config
    path = notify_config.default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_drained_is_an_event_for_the_desktop_not_for_github_ac_302_6():  # AC-302.6
    import notify_config
    assert "drained" in notify_config.EVENTS and "drained" in notify_config.DESKTOP_INSTANT
    assert "drained" not in notify_config.GITHUB_INSTANT


def test_the_next_cycle_sends_one_notice_to_the_desktop_only_and_never_a_second_ac_302_6(world):  # AC-302.6
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    assert world.run("start", "--once").rc == 0
    assert notices(world) == [notice()], world.desktop
    assert (world.posts, world.mails) == ([], []) and not [c for c in world.notify_gh if c[:2] == ["issue", "create"]]
    for _ in range(2):
        assert world.run("start", "--once").rc == 0
    assert notices(world) == [notice()]


def test_a_restart_of_the_dispatcher_sends_no_second_notice_ac_302_6(world):  # AC-302.6
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    assert world.run("start", "--once").rc == 0
    world.restart()
    assert world.run("start", "--once").rc == 0
    assert notices(world) == [notice()]


def test_the_notice_counts_the_ended_units_by_how_they_ended_ac_302_6(world):  # AC-302.6
    drained_now(world, entry("issue-1.1", "#1", "done", "2026-11-10T12:01:00"), entry("issue-2.1", "#2", "done", "2026-11-10T12:02:00"),
                entry("issue-3.1", "#3", "escalated", "2026-11-10T12:03:00", reason="x"), entry("issue-4.1", "#4", "failed", "2026-11-10T12:04:00"))
    assert world.run("start", "--once").rc == 0
    assert notices(world) == [notice(a=2, b=1, c=1)], world.desktop


def test_the_cycle_that_sees_the_last_unit_end_also_sends_the_notice_ac_302_6(world):  # AC-302.6
    units_running(world)
    assert world.run("pause", "--drain").rc == 0
    assert world.run("start", "--once").rc == 0
    assert notices(world) == []                                   # a unit still runs
    end_unit(world, "issue-1.1")
    assert notices(world) == [notice(b=1)], world.desktop


def test_the_notice_has_the_date_in_front_when_the_drain_ended_on_another_day_ac_302_6(world):  # AC-302.6
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    world.set_now(at(9, 30, day=11))
    assert world.run("start", "--once").rc == 0
    assert notices(world) == [notice("2026-11-10 12:00")], world.desktop


def test_a_plain_pause_sends_no_notice_ac_302_6(world):  # AC-302.6 (guard)
    world.policy(slots=1)
    assert world.run("pause").rc == 0
    assert world.run("start", "--once").rc == 0
    assert notices(world) == []


def test_notify_yaml_can_set_drained_for_every_channel_ac_302_6(world, monkeypatch):  # AC-302.6
    monkeypatch.setenv("CPLAT_SLACK_WEBHOOK_SHOP_DEV", "https://hooks.slack.test/services/T/B/X")
    notify_yaml(world, "slack:\n  channels: ['#shop-dev']\nevents:\n  drained:\n    slack: instant\n")
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    assert world.run("start", "--once").rc == 0
    assert notices(world) == [notice()]
    assert len(world.posts) == 1 and notice() in world.posts[0][1]["text"], world.posts


def test_in_quiet_hours_the_notice_is_delayed_to_the_end_of_the_window_ac_302_6(world):  # AC-302.6
    notify_yaml(world, "quiet_hours: '03:00-13:00'\n")
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    assert world.run("start", "--once").rc == 0
    assert notices(world) == []
    world.set_now(at(13, 30))
    assert world.run("start", "--once").rc == 0
    assert notices(world) == [notice()]


def test_a_drain_lifted_before_the_notice_was_sent_drops_it_ac_302_6(world):  # AC-302.6
    notify_yaml(world, "quiet_hours: '03:00-13:00'\n")
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    assert world.run("start", "--once").rc == 0
    assert world.run("resume").rc == 0
    world.set_now(at(13, 30))
    assert world.run("start", "--once").rc == 0
    assert notices(world) == []
    assert world.run("pause", "--drain").rc == 0                  # the next drain has a notice of its own
    assert world.run("start", "--once").rc == 0
    assert notices(world) == [notice("13:30")]


def test_the_notice_item_has_an_id_per_drain_in_the_notify_state_ac_302_6(world):  # AC-302.6
    import dispatch_notify
    import notify
    world.policy(slots=1)
    assert world.run("pause", "--drain").rc == 0
    since = since_of(world)
    assert world.run("start", "--once").rc == 0
    state = notify.load_state(dispatch_notify.notify_path(SLUG))
    assert f"drained:{SLUG}:{since}" in json.dumps(state)          # the id of the notice, wherever the state keeps it
    json.dumps(state)
