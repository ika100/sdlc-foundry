"""Spec 271 acceptance tests: the dispatcher watchdog (AC-271.2 to AC-271.5, AC-271.7, AC-271.9, AC-271.10, AC-271.13).

Contract: design.md "Contract" (`dispatch_watchdog.check`, `reminders`, `digest_lines` through the digest, the notify events).
The seams are the public functions of the contract, the dispatcher state in a temporary XDG home, a fake clock
(`dispatch_state.now`, `notify.now`) and recording `desktop_send` / `gh`.
"""
import copy
import datetime as dt
import importlib
import json
import time

import pytest
import yaml

import dispatch_cycle as dc
import dispatch_gate
import dispatch_notify as dn
import dispatch_policy as dp
import dispatch_state as ds
import notify
import notify_config
from dispatch_world import world  # noqa: F401  (fixture)

SLUG = "o/n"
H = dt.timedelta(hours=1)
FIX_ROW = {"item": "spec-266", "kind": "fix", "mode": "single"}
SHIP_ROW = {"item": "spec-266", "kind": "ship", "mode": "single"}


def at(hour, minute=0, day=21):
    return dt.datetime(2026, 12, day, hour, minute)


def stamp(when):
    return when.isoformat(timespec="seconds")


class Home:
    def __init__(self, tmp_path, monkeypatch):
        self.repo = tmp_path / "repo"
        (self.repo / ".platform").mkdir(parents=True)
        (self.repo / ".platform" / "dispatch.yml").write_text("slots: 4\nbudget:\n  tokens_per_day: 20000000\n")
        self.config = tmp_path / "config" / "sdlc-foundry" / "notify.yaml"
        self.config.parent.mkdir(parents=True)
        self.now = at(9)
        self.desktop, self.gh_calls = [], []
        monkeypatch.setattr(ds, "now", lambda: self.now)
        monkeypatch.setattr(notify, "now", lambda: self.now)
        monkeypatch.setattr(notify, "desktop_send", lambda title, text: self.desktop.append((title, text)) or f"d{len(self.desktop)}")
        monkeypatch.setattr(notify, "desktop_withdraw", lambda ref: None)
        monkeypatch.setattr(notify, "gh", self._gh)

    def _gh(self, args):
        self.gh_calls.append(list(args))
        if args[:2] == ["issue", "list"]:
            return "[]"
        if args[:2] == ["issue", "create"]:
            return f"https://github.com/{SLUG}/issues/{len(self.gh_calls)}\n"
        return ""

    def at(self, hour, minute=0, day=21):
        self.now = at(hour, minute, day)

    def policy(self, **watchdog):
        pol = dp.load(self.repo)
        if watchdog:
            pol.values["watchdog"] = {**pol.values.get("watchdog", {}), **watchdog}
        return pol

    def check(self, dw, *, queue=(), held=(), total=4, free=3, why_not=None, started=(), units=(), max_running=None, policy=None):
        out = dc.CycleResult(queue=list(queue), held=list(held), why_not=why_not, started=list(started))
        ds.update(SLUG, lambda st: st.update(last_cycle={"at": stamp(self.now), "queue": out.queue, "held": out.held,
                                                          "slots": {"total": total, "running": total - free, "free": free}}))
        gate = dispatch_gate.Gate(why_not=why_not, max_running=max_running)
        return dw.check(self.repo, SLUG, policy or self.policy(), out, gate, list(units))

    def state(self):
        return ds.load(SLUG)["watchdog"]


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield Home(tmp_path, monkeypatch)
    monkeypatch.undo()
    time.tzset()


class _Module:
    """`dispatch_watchdog`, imported when a test first uses it, so that a missing module fails the test, not its setup."""

    def __getattr__(self, name):
        return getattr(importlib.import_module("dispatch_watchdog"), name)


@pytest.fixture()
def dw():
    return _Module()


def unit(name="spec-265.1", kind="ship", mode="single", started=None, status="running", **extra):
    return {"unit": name, "item": name.split(".")[0], "key": name.split(".")[0], "kind": kind, "mode": mode, "status": status,
            "started_at": stamp(started or at(9)), "ended_at": None, "run_id": f"run-{name}", "spec": "265-some-spec",
            "log": f"/tmp/{name}.log", "worktree": "", "pid": 1, **extra}


def finished(n, hours=1.0, kind="ship", mode="single", outcome="done"):
    start = at(1, day=15) + n * dt.timedelta(hours=3)
    ds.history_add(SLUG, {"unit": f"old-{n}.1", "item": f"old-{n}", "kind": kind, "mode": mode, "outcome": outcome, "pr": None,
                          "tokens": 1, "reason": None, "started_at": stamp(start),
                          "ended_at": stamp(start + dt.timedelta(hours=hours)), "run_id": f"r{n}"})


# ---------------- AC-271.2 idle ----------------

def test_idle_is_raised_after_30_minutes_of_cycles_and_not_before(home, dw):  # AC-271.2
    for minute in (0, 29):
        home.at(9, minute)
        assert home.check(dw, queue=[FIX_ROW]) == []
    home.at(9, 30)
    [need] = home.check(dw, queue=[FIX_ROW])
    assert need["kind"] == "idle" and need["id"].startswith(f"idle:{SLUG}:")
    assert need["reason"] == "idle: 1 of 4 slots used for 30 min while 1 items wait (spec-266: not started)"
    assert need["command"] == "cplat dispatch status" and need["object"]["repo"] == SLUG and need["object"]["type"] == "dispatch"
    assert need["consequence"] == {"used": 1, "slots": 4, "waiting": ["spec-266"]}
    home.at(9, 45)
    assert home.check(dw, queue=[FIX_ROW]) == [need]        # raised once, kept unchanged while the span holds


def test_a_start_resets_the_idle_span(home, dw):  # AC-271.2
    home.at(9, 0)
    home.check(dw, queue=[FIX_ROW])
    home.at(9, 20)
    assert home.check(dw, queue=[FIX_ROW], started=["spec-266.1"]) == []
    home.at(9, 25)
    home.check(dw, queue=[FIX_ROW])
    home.at(9, 54)
    assert home.check(dw, queue=[FIX_ROW]) == []             # 29 min since the new span began
    home.at(9, 55)
    assert [n["kind"] for n in home.check(dw, queue=[FIX_ROW])] == ["idle"]


def test_idle_after_is_read_from_the_policy(home, dw):  # AC-271.2
    pol = home.policy(idle_after="1h")
    home.at(9, 0)
    home.check(dw, queue=[FIX_ROW], policy=pol)
    home.at(9, 30)
    assert home.check(dw, queue=[FIX_ROW], policy=pol) == []
    home.at(10, 0)
    assert [n["kind"] for n in home.check(dw, queue=[FIX_ROW], policy=pol)] == ["idle"]


def test_full_slots_are_not_idle(home, dw):  # AC-271.2
    for minute in (0, 40, 59):
        home.at(9, minute)
        assert home.check(dw, queue=[FIX_ROW], total=4, free=0) == []


def test_a_ship_row_without_ship_room_does_not_count_and_ship_slots_widens_it(home, dw):  # AC-271.2
    running = [unit("spec-265.1", kind="ship")]
    for hour in (9, 10):
        home.at(hour)
        assert home.check(dw, queue=[SHIP_ROW], units=running) == []
    pol = home.policy()
    pol.values["ship_slots"] = 2                              # spec 270: one more ship unit has room
    home.at(11, 0)
    home.check(dw, queue=[SHIP_ROW], units=running, policy=pol)
    home.at(11, 30)
    assert [n["kind"] for n in home.check(dw, queue=[SHIP_ROW], units=running, policy=pol)] == ["idle"]


def test_a_ship_busy_item_counts_as_waiting_and_its_reason_is_named(home, dw):  # AC-271.2
    held = [{"item": "spec-266", "reason": "ship-busy", "detail": "spec-265 ships"}]
    home.at(9, 0)
    home.check(dw, queue=[{**FIX_ROW, "item": "spec-267"}], held=held)
    home.at(9, 30)
    [need] = home.check(dw, queue=[{**FIX_ROW, "item": "spec-267"}], held=held)
    assert need["reason"] == ("idle: 1 of 4 slots used for 30 min while 2 items wait "
                              "(spec-267: not started; spec-266: ship-busy (spec-265 ships))")
    assert need["consequence"]["waiting"] == ["spec-267", "spec-266"]


def test_a_pace_band_that_caps_the_running_units_is_named_as_the_reason(home, dw):  # AC-271.2
    running = [unit("spec-265.1", kind="fix")]
    home.at(9, 0)
    home.check(dw, queue=[FIX_ROW], units=running, max_running=1)
    home.at(9, 30)
    [need] = home.check(dw, queue=[FIX_ROW], units=running, max_running=1)
    assert need["reason"].endswith("(spec-266: pace band (at most 1 running))")


def test_the_reasons_cover_at_most_the_first_three_waiting_rows(home, dw):  # AC-271.2
    queue = [{**FIX_ROW, "item": f"spec-{n}"} for n in (301, 302, 303, 304)]
    home.at(9, 0)
    home.check(dw, queue=queue)
    home.at(9, 30)
    [need] = home.check(dw, queue=queue)
    assert "while 4 items wait (spec-301: not started; spec-302: not started; spec-303: not started)" in need["reason"]


def test_the_idle_need_is_written_to_the_needs_file_until_it_closes(home, dw):  # AC-271.2
    home.at(9, 0)
    home.check(dw, queue=[FIX_ROW])
    home.at(9, 30)
    need = home.check(dw, queue=[FIX_ROW])
    dn.write_needs(SLUG, [], issues=[], watchdog=need)
    assert [i["kind"] for i in json.loads(ds.needs_path(SLUG).read_text())["items"]] == ["idle"]
    dn.write_needs(SLUG, [], issues=[], watchdog=None)       # None keeps the items already in the file
    assert [i["kind"] for i in json.loads(ds.needs_path(SLUG).read_text())["items"]] == ["idle"]
    dn.write_needs(SLUG, [], issues=[], watchdog=[])         # a list replaces them
    assert ds.read_json(ds.needs_path(SLUG)) in (None, {"items": []})


# ---------------- AC-271.3 idle closes ----------------

@pytest.mark.parametrize("closing", [
    {"queue": [], "held": []},
    {"queue": [FIX_ROW], "started": ["spec-266.1"]},
    {"queue": [FIX_ROW], "why_not": "paused"},
])
def test_an_open_idle_need_is_closed_and_logged(home, dw, closing):  # AC-271.3
    home.at(9, 0)
    home.check(dw, queue=[FIX_ROW])
    home.at(9, 30)
    assert len(home.check(dw, queue=[FIX_ROW])) == 1
    home.at(9, 40)
    assert home.check(dw, **closing) == []
    assert home.state()["log"] == [{"kind": "idle", "item": "spec-266", "start": stamp(at(9, 0)), "end": stamp(at(9, 40))}]
    assert home.state()["spans"] == [{"start": stamp(at(9, 0)), "end": stamp(at(9, 40))}]


@pytest.mark.parametrize("why_not", ["daily budget reached", "paused", "drain", "usage unknown"])
def test_a_hold_is_not_idle_and_raises_no_need(home, dw, why_not):  # AC-271.3
    for minute in (0, 30, 59):
        home.at(9, minute)
        assert home.check(dw, queue=[FIX_ROW], why_not=why_not) == []
    home.at(11, 0)
    assert home.check(dw, queue=[FIX_ROW], why_not=why_not) == []
    assert home.state()["log"] == []


# ---------------- AC-271.4 / AC-271.5 slow ----------------

def test_a_unit_over_twice_the_median_is_slow(home, dw):  # AC-271.4
    for n in range(4):
        finished(n, hours=1.0)
    running = unit(started=at(9, 0))
    home.now = at(10, 54)
    assert home.check(dw, units=[running]) == []             # 1.9 h, under 2 x 1.0 h
    home.now = at(11, 6)
    [need] = home.check(dw, units=[running])
    assert need["kind"] == "slow" and need["id"] == f"slow:{SLUG}:spec-265.1"
    assert need["reason"] == "slow: spec-265.1 running 2.1 h in phase running (usual 1.0 h); log: /tmp/spec-265.1.log"
    assert need["object"]["run_id"] == "run-spec-265.1" and need["object"]["log"] == "/tmp/spec-265.1.log"
    assert need["command"] == "cplat dispatch status" and need["consequence"] == {"threshold_h": 2.0}


def test_the_baseline_is_the_last_ten_done_units_of_the_same_kind_and_mode(home, dw):  # AC-271.4
    for n in range(10):
        finished(n, hours=4.0)                                # old and long: pushed out of the last 10 ...
    for n in range(10, 20):
        finished(n, hours=1.0)                                # ... by ten short ones
    for n in range(20, 30):
        finished(n, hours=9.0, kind="fix")
        finished(n + 100, hours=9.0, mode="multi")
        finished(n + 200, hours=9.0, outcome="escalated")
    home.now = at(11, 6)
    [need] = home.check(dw, units=[unit(started=at(9, 0))])
    assert "(usual 1.0 h)" in need["reason"] and need["consequence"] == {"threshold_h": 2.0}


def test_slow_factor_comes_from_the_policy(home, dw):  # AC-271.4
    for n in range(4):
        finished(n, hours=1.0)
    running = unit(started=at(9, 0))
    home.now = at(11, 6)
    assert home.check(dw, units=[running], policy=home.policy(slow_factor=3)) == []
    home.now = at(12, 6)
    assert [n["kind"] for n in home.check(dw, units=[running], policy=home.policy(slow_factor=3))] == ["slow"]


def test_fewer_than_three_finished_units_use_the_five_hour_fallback(home, dw):  # AC-271.4
    finished(1, hours=1.0)
    finished(2, hours=1.0)
    running = unit(started=at(9, 0))
    home.now = at(13, 54)
    assert home.check(dw, units=[running]) == []
    home.now = at(14, 6)
    [need] = home.check(dw, units=[running])
    assert need["reason"] == "slow: spec-265.1 running 5.1 h in phase running (usual unknown); log: /tmp/spec-265.1.log"
    assert need["consequence"] == {"threshold_h": 5.0}


def test_a_slow_need_is_raised_once_per_unit_run(home, dw):  # AC-271.4
    running = unit(started=at(9, 0))
    home.now = at(14, 6)
    [first] = home.check(dw, units=[running])
    home.now = at(15, 0)
    assert home.check(dw, units=[running]) == [first]
    assert list(home.state()["slow"]) == ["spec-265.1"]
    other = unit("spec-267.1", started=at(9, 0))
    [a, b] = home.check(dw, units=[running, other])
    assert {a["id"], b["id"]} == {f"slow:{SLUG}:spec-265.1", f"slow:{SLUG}:spec-267.1"}


def test_a_paused_unit_never_raises_a_slow_need(home, dw):  # AC-271.4
    home.now = at(20, 0)
    assert home.check(dw, units=[unit(started=at(9, 0), status="paused")]) == []


@pytest.mark.parametrize("ended", ["done", "escalated", "stuck", "gone"])
def test_a_slow_need_closes_when_its_unit_ends(home, dw, ended):  # AC-271.5
    running = unit(started=at(9, 0))
    home.now = at(14, 6)
    assert len(home.check(dw, units=[running])) == 1
    home.now = at(14, 30)
    units = [] if ended == "gone" else [{**running, "status": ended, "ended_at": stamp(home.now)}]
    assert home.check(dw, units=units) == []
    assert home.state()["log"] == [{"kind": "slow", "item": "spec-265.1", "start": stamp(at(14, 6)), "end": stamp(at(14, 30))}]
    assert home.state()["slow"] == {}


def test_the_watchdog_never_stops_restarts_or_kills_a_unit(home, dw, monkeypatch):  # AC-271.5
    import os
    import subprocess

    def refuse(*a, **k):
        raise AssertionError("the watchdog acted on a unit")
    monkeypatch.setattr(os, "kill", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    running = unit(started=at(9, 0))
    before = copy.deepcopy(running)
    home.now = at(20, 0)
    assert len(home.check(dw, units=[running])) == 1
    assert running == before


# ---------------- AC-271.10 reminders ----------------

def escalation(spec="265-some-spec", issue=None, since="2026-12-21T04:05:00Z", kind="escalation"):
    return {"id": f"{kind}:{SLUG}:{spec}:1", "kind": kind, "stage": "Build", "since": since,
            "object": {"type": "run", "repo": SLUG, "spec": spec, "run_id": "run-1", "issue": issue, "component": None,
                       "version": None, "pr": None, "url": None},
            "reason": "stopped: which database?", "command": "cplat dispatch answer spec-265 '<answer>'", "cwd_repo": SLUG}


KINDS = ("escalation", "stuck", "budget")


def remind(home, dw, items, when, *, notify_state=None, unavailable=(), kinds=KINDS):
    home.now = when
    return dw.reminders(SLUG, {"items": items, "unavailable": list(unavailable)}, kinds, dw.settings(home.policy()),
                        notify_config.load(), notify_state or {"events": {}}, when)


def test_a_need_open_for_two_hours_is_reminded_with_the_exact_text(home, dw):  # AC-271.10
    need = escalation()
    assert remind(home, dw, [need], at(4, 10)) == []          # first seen: the first notice is not a reminder
    assert remind(home, dw, [need], at(6, 9)) == []
    [r] = remind(home, dw, [need], at(6, 10))
    assert r["id"] == f"reminder:{need['id']}:1" and r["kind"] == "reminder"
    assert r["reason"] == "reminder 1: 265-some-spec waits for you since 2026-12-21 04:05 (2.1 h)"
    assert r["detail"] == need["reason"] and r["command"] == need["command"] and r["cwd_repo"] == SLUG
    assert r["object"] == need["object"] and r["since"] == need["since"] and r["stage"] == "Build"
    assert remind(home, dw, [need], at(6, 11))[0]["id"] == r["id"]   # at most once per remind_after


def test_an_issue_need_is_named_by_its_number(home, dw):  # AC-271.10
    need = escalation(spec=None, issue=42, kind="stuck")
    remind(home, dw, [need], at(4, 10))
    [r] = remind(home, dw, [need], at(6, 10))
    assert r["reason"].startswith("reminder 1: #42 waits for you since 2026-12-21 04:05")


def test_at_most_three_reminders_per_need_every_remind_after(home, dw):  # AC-271.10
    need = escalation()
    remind(home, dw, [need], at(4, 10))
    ids = [remind(home, dw, [need], at(h, 10)) for h in (6, 8, 10, 12, 14)]
    assert [[r["id"].rsplit(":", 1)[1] for r in rows] for rows in ids] == [["1"], ["2"], ["3"], ["3"], ["3"]]
    assert ids[1][0]["reason"] == "reminder 2: 265-some-spec waits for you since 2026-12-21 04:05 (4.1 h)"
    assert ds.load(SLUG)["watchdog"]["reminders"][need["id"]]["count"] == 3


def test_remind_after_comes_from_the_policy(home, dw):  # AC-271.10
    need = escalation()
    pol = home.policy(remind_after="30m")
    home.now = at(4, 10)
    args = (SLUG, {"items": [need], "unavailable": []}, KINDS, dw.settings(pol), notify_config.load(), {"events": {}})
    assert dw.reminders(*args, at(4, 10)) == []
    assert len(dw.reminders(*args, at(4, 40))) == 1


def test_no_reminder_in_quiet_hours_and_one_after_the_window(home, dw):  # AC-271.10
    home.config.write_text("quiet_hours: '03:00-07:00'\n")
    need = escalation()
    remind(home, dw, [need], at(4, 10))
    assert remind(home, dw, [need], at(6, 30)) == []         # due, but quiet
    [r] = remind(home, dw, [need], at(7, 0))
    assert r["id"].endswith(":1")


@pytest.mark.parametrize("record", [{"dropped": "stale"}])
def test_a_dropped_need_is_never_reminded(home, dw, record):  # AC-271.10
    need = escalation()
    state = {"events": {need["id"]: record}}
    remind(home, dw, [need], at(4, 10), notify_state=state)
    assert remind(home, dw, [need], at(12, 0), notify_state=state) == []


def test_a_need_of_a_kind_the_dispatcher_does_not_notify_is_not_reminded(home, dw):  # AC-271.10
    need = escalation()
    remind(home, dw, [need], at(4, 10), kinds=("stuck",))
    assert remind(home, dw, [need], at(12, 0), kinds=("stuck",)) == []


def test_an_answered_resumed_or_skipped_need_loses_its_reminders(home, dw):  # AC-271.10
    need = escalation()
    remind(home, dw, [need], at(4, 10))
    assert len(remind(home, dw, [need], at(6, 10))) == 1
    assert remind(home, dw, [], at(6, 20)) == []              # gone from the inbox
    assert ds.load(SLUG)["watchdog"]["reminders"] == {}
    assert remind(home, dw, [need], at(6, 30)) == []          # a need that comes back starts its clock again


def test_a_need_that_may_only_be_hidden_keeps_its_record(home, dw):  # AC-271.10
    need = escalation()
    remind(home, dw, [need], at(4, 10))
    remind(home, dw, [], at(5, 0), unavailable=[{"kinds": ["escalation"]}])
    assert need["id"] in ds.load(SLUG)["watchdog"]["reminders"]


def test_the_notify_pass_reminds_a_stuck_need_on_the_desktop_only_and_never_twice(home):  # AC-271.10
    stuck = dn.stuck_need(SLUG, {"unit": "issue-123.1", "item": "#123", "key": "issue-123", "run_id": "r1", "log": "/tmp/x.log"})
    stuck["since"] = "2026-12-21T08:30:00Z"
    doc = {"items": [stuck], "unavailable": []}

    def run(when):
        home.now = when
        dn.notify_pass(home.repo, SLUG, doc)
        return [t for t, _ in home.desktop if t.startswith("reminder")]

    assert run(at(9, 0)) == []
    assert [t for t, _ in home.desktop] == ["stuck: #123"]
    assert run(at(10, 59)) == []
    first = (run(at(11, 0)) or [None])[0]
    assert first == "reminder 1: #123 waits for you since 2026-12-21 08:30 (2.5 h)"
    assert run(at(11, 30)) == [first]                         # nothing new
    assert [t for t in run(at(13, 0))][-1].startswith("reminder 2: #123")
    doc["items"] = []
    before = len(home.desktop)
    run(at(15, 0))
    assert len(home.desktop) == before                        # answered: no more reminders


# ---------------- AC-271.2 quiet hours delay, never drop (A4) ----------------

def test_idle_slow_and_reminder_wait_for_the_end_of_quiet_hours(home):  # AC-271.2
    home.config.write_text("quiet_hours: '03:00-07:00'\n")
    cfg = notify_config.load()
    item = {"id": f"idle:{SLUG}:2026-12-21T02:00:00Z", "kind": "idle", "stage": "Build", "since": "2026-12-21T02:00:00Z",
            "object": {"type": "dispatch", "repo": SLUG}, "reason": "idle: 1 of 4 slots used for 30 min while 1 items wait (x: y)",
            "command": "cplat dispatch status", "cwd_repo": SLUG}
    path = dn.notify_path(SLUG)
    home.now = at(4, 0)
    out = notify.process(cfg, {"needs": {"items": [item]}}, path, kinds=("idle",), defer=("idle", "slow", "reminder"))
    assert home.desktop == [] and out[item["id"]]["quiet"]
    home.now = at(7, 0)
    out = notify.process(cfg, {"needs": {"items": [item]}}, path, kinds=("idle",), defer=("idle", "slow", "reminder"))
    assert [t for t, _ in home.desktop] == [item["reason"]] and out[item["id"]]["sent"]


# ---------------- AC-271.13 channels ----------------

def test_the_recommended_preset_sends_idle_and_slow_to_desktop_and_github_and_a_reminder_to_the_desktop_only(home):  # AC-271.13
    both = {"github": "instant", "slack": "off", "email": "off", "desktop": "instant"}
    desktop_only = {"github": "off", "slack": "off", "email": "off", "desktop": "instant"}
    for preset in (notify_config.recommended(), notify_config.load().events):
        assert preset.get("idle") == both and preset.get("slow") == both
        assert preset.get("reminder") == desktop_only


def test_a_platform_escalation_and_its_reminder_are_desktop_only(home):  # AC-271.13
    cfg = notify_config.load()
    assert notify_config.cells_for(cfg, "escalation", "platform")["github"] == "off"
    assert notify_config.cells_for(cfg, "escalation", "platform")["desktop"] == "instant"
    assert notify_config.cells_for(cfg, "reminder", "platform")["github"] == "off"
    assert notify_config.cells_for(cfg, "reminder", "platform")["desktop"] == "instant"
    assert notify_config.cells_for(cfg, "reminder", None)["github"] == "off"


def test_idle_and_slow_are_notified_on_desktop_and_as_a_github_issue_once_and_a_reminder_on_the_desktop_only(home):  # AC-271.13
    def make(kind):
        return {"id": f"{kind}:{SLUG}:x", "kind": kind, "stage": "Build", "since": "2026-12-21T08:00:00Z",
                "object": {"type": "dispatch", "repo": SLUG}, "reason": f"{kind}: the one line", "detail": "more",
                "command": "cplat dispatch status", "cwd_repo": SLUG}
    cfg = notify_config.load()
    for _ in range(2):
        for kind in ("idle", "slow", "reminder"):
            notify.process(cfg, {"needs": {"items": [make(kind)]}}, dn.notify_path(SLUG), kinds=(kind,))
    assert [t for t, _ in home.desktop] == ["idle: the one line", "slow: the one line", "reminder: the one line"]
    created = [c for c in home.gh_calls if c[:2] == ["issue", "create"]]
    assert ["idle: the one line" in c or "slow: the one line" in c for c in created] == [True, True]
    assert not [c for c in created if "reminder: the one line" in c]


def test_each_watchdog_event_can_be_set_in_notify_yaml_and_a_reminder_not_for_github(home):  # AC-271.13
    for event in ("idle", "slow", "reminder"):
        home.config.write_text(yaml.safe_dump({"events": {event: {"github": "off", "slack": "off", "email": "digest", "desktop": "off"}}}))
        cells = notify_config.cells_for(notify_config.load(), event, "platform")
        assert cells["github"] == "off" and cells["email"] == "digest" and cells["desktop"] == "off"
    home.config.write_text(yaml.safe_dump({"events": {e: {"github": "instant"} for e in ("idle", "slow", "reminder")}}))
    cfg = notify_config.load()
    assert [notify_config.cells_for(cfg, e, "platform")["github"] for e in ("idle", "slow", "reminder")] == ["instant", "instant", "off"]


@pytest.mark.parametrize("shape", [None, "platform"])
def test_an_explicit_reminder_github_instant_still_gives_no_github_cell(home, shape):  # AC-271.13
    home.config.write_text("events:\n  reminder:\n    github: instant\n    slack: instant\n")
    cells = notify_config.cells_for(notify_config.load(), "reminder", shape)
    assert cells["github"] == "off" and cells["slack"] == "instant" and cells["desktop"] == "instant"


def test_a_platform_repo_escalation_is_desktop_only_at_first_and_so_is_its_reminder(home):  # AC-271.13
    need = escalation(since="2026-12-21T08:30:00Z")
    need["object"]["shape"] = "platform"
    doc = {"items": [need], "unavailable": []}

    def created():
        return [c[c.index("--title") + 1] for c in home.gh_calls if c[:2] == ["issue", "create"]]

    dn.notify_pass(home.repo, SLUG, doc)
    assert [t for t, _ in home.desktop] == ["escalation: 265-some-spec"] and created() == []
    home.now = at(10, 59)
    dn.notify_pass(home.repo, SLUG, doc)
    assert created() == []
    home.now = at(11, 0)
    dn.notify_pass(home.repo, SLUG, doc)
    reminder = "reminder 1: 265-some-spec waits for you since 2026-12-21 08:30 (2.5 h)"
    assert created() == []
    assert [t for t, _ in home.desktop][-1] == reminder


# ---------------- AC-271.7 digest ----------------

def test_the_digest_has_a_watchdog_section_with_each_need_and_the_idle_hours(home, dw):  # AC-271.7
    day = at(0, 0)
    ds.update(SLUG, lambda st: st.update(watchdog={
        "idle": {"since": None, "need": None}, "slow": {}, "reminders": {},
        "log": [{"kind": "idle", "item": "spec-266", "start": "2026-12-21T09:31:00", "end": "2026-12-21T11:31:00"},
                {"kind": "slow", "item": "spec-265.1", "start": "2026-12-21T08:00:00", "end": "2026-12-21T12:30:00"},
                {"kind": "idle", "item": "spec-200", "start": "2026-12-19T09:00:00", "end": "2026-12-19T10:00:00"}],
        "spans": [{"start": "2026-12-21T09:31:00", "end": "2026-12-21T11:31:00"},
                  {"start": "2026-12-21T16:53:00", "end": "2026-12-21T17:23:00"},
                  {"start": "2026-12-19T09:00:00", "end": "2026-12-19T10:00:00"}]}))
    home.now = at(23, 0)
    body, _ = dn.digest_text(SLUG, day)
    lines = (body or "").splitlines()
    assert "Watchdog:" in lines
    i = lines.index("Watchdog:")
    assert lines[i + 1:i + 4] == [
        "- slow spec-265.1: 2026-12-21 08:00 to 2026-12-21 12:30 (4.5 h)",
        "- idle spec-266: 2026-12-21 09:31 to 2026-12-21 11:31 (2.0 h)",
        "- slots idle while work waited: 2.5 h"]
    assert "spec-200" not in body                             # ended before the last digest


def test_an_open_watchdog_need_shows_as_open_and_an_empty_section_is_left_out(home, dw):  # AC-271.7
    ds.update(SLUG, lambda st: st.update(watchdog={
        "idle": {"since": None, "need": None}, "reminders": {}, "log": [], "spans": [],
        "slow": {"spec-265.1": {"id": f"slow:{SLUG}:spec-265.1", "kind": "slow", "since": "2026-12-21T10:00:00Z",
                                 "reason": "slow: spec-265.1 running 3.0 h in phase running (usual 1.0 h); log: /x"}}}))
    home.now = at(13, 0)
    body, _ = dn.digest_text(SLUG, at(0, 0))
    assert "Watchdog:" in (body or "") and "- slow spec-265.1: 2026-12-21 10:00 to open (3.0 h)" in (body or "").splitlines()
    ds.update(SLUG, lambda st: st.update(watchdog={"idle": {}, "slow": {}, "reminders": {}, "log": [], "spans": []}))
    body, _ = dn.digest_text(SLUG, at(0, 0))
    assert body is None or "Watchdog" not in body


# ---------------- AC-271.2 / AC-271.4 wiring in the cycle ----------------

def test_each_cycle_runs_the_watchdog_and_notifies_its_need_once(world, monkeypatch):  # AC-271.2
    dw = importlib.import_module("dispatch_watchdog")
    world.policy()
    calls = []

    def fake(repo, slug, policy, out, gate, units):
        calls.append(slug)
        return [{"id": f"idle:{slug}:2026-12-21T09:00:00Z", "kind": "idle", "stage": "Build", "since": "2026-12-21T09:00:00Z",
                 "object": {"type": "dispatch", "repo": slug, "spec": None, "run_id": None, "issue": None, "component": None,
                            "version": None, "pr": None, "url": None},
                 "reason": "idle: 1 of 4 slots used for 30 min while 1 items wait (spec-266: not started)",
                 "command": "cplat dispatch status", "cwd_repo": slug, "consequence": {"used": 1, "slots": 4, "waiting": ["spec-266"]},
                 "way_back": None}]
    monkeypatch.setattr(dw, "check", fake)
    for _ in range(2):
        assert world.run("start", "--once").rc == 0
    assert len(calls) == 2
    idle = [t for t, _ in world.desktop if t.startswith("idle:")]
    assert idle == ["idle: 1 of 4 slots used for 30 min while 1 items wait (spec-266: not started)"]


def test_a_failing_watchdog_never_stops_the_cycle(world, monkeypatch):  # AC-271.2
    dw = importlib.import_module("dispatch_watchdog")
    world.policy()

    def boom(*a, **k):
        raise RuntimeError("boom\nsecond line")
    monkeypatch.setattr(dw, "check", boom)
    r = world.run("start", "--once")
    assert r.rc == 0, r


# ---------------- AC-271.9 guard: what stays ----------------

def test_a_stuck_notice_keeps_its_text_and_channels_and_a_quiet_cycle_sends_nothing(home):  # AC-271.9
    stuck = dn.stuck_need(SLUG, {"unit": "issue-123.1", "item": "#123", "key": "issue-123", "run_id": "r1", "log": "/tmp/x.log"})
    dn.notify_pass(home.repo, SLUG, {"items": [], "unavailable": []})
    assert home.desktop == [] and home.gh_calls == []         # a start, a landing or a clean end sends nothing
    dn.notify_pass(home.repo, SLUG, {"items": [stuck], "unavailable": []})
    assert [t for t, _ in home.desktop] == ["stuck: #123"]
    assert home.desktop[0][1] == stuck["reason"]
    created = [c for c in home.gh_calls if c[:2] == ["issue", "create"]]
    assert len(created) == 1 and created[0][created[0].index("--title") + 1] == "stuck: #123"
    dn.notify_pass(home.repo, SLUG, {"items": [stuck], "unavailable": []})
    assert len(home.desktop) == 1                              # still once


def test_the_spec_167_kinds_stay_in_the_dispatcher_lists(home):  # AC-271.9
    for kind in ("approve", "triage", "budget", "stuck", "escalation", "hold"):
        assert kind in dn.KINDS
    assert {"budget", "stuck", "hold"} <= set(dn.SYSTEM_KINDS)
