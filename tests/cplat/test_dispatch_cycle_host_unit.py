"""Spec 270 t11 (AC-270.11): the cycle, the filler and `evaluate` hold the next start as `host busy`.

Seams as in test_dispatch_cycle_ship_slots_unit.py; `host_load.read` is replaced and counts its calls.
"""
from types import SimpleNamespace

import pytest

import dispatch_agent
import dispatch_backlog
import dispatch_budget
import dispatch_cycle as dc
import dispatch_gate
import dispatch_ready
import dispatch_slots
import dispatch_state as ds
import dispatch_units as du
import host_load
import run_slot

BUSY = "load 14.2 of 12, 3.1 GiB free"


def candidate(kind, n):
    item = f"spec-{n:03d}" if kind == "ship" else f"#{n}"
    spec = {"plan": None} if kind == "ship" else None
    return dispatch_backlog.Candidate(key=item, item=item, kind=kind, title=f"t{n}", labels=[], created="", text="", number=n,
                                      spec=spec, spec_id=f"{n:03d}-s" if kind == "ship" else None)


@pytest.fixture
def env(monkeypatch, tmp_path):
    state: dict = {}
    calls = SimpleNamespace(started=[], agent=0, reads=0, busy=BUSY)

    def fake_start(repo, slug, cand, mode, slot, pol, filler=False):
        calls.started.append(cand.item)
        return du.Start(unit={"unit": f"{cand.key}.1", "status": "running"})

    def agent(*a, **k):
        calls.agent += 1
        return {"mode": "single", "verdict": "holds", "tokens": None}

    def read(policy):
        calls.reads += 1
        return SimpleNamespace(busy=lambda: calls.busy)

    monkeypatch.setattr(ds, "load", lambda slug: state)
    monkeypatch.setattr(du, "start", fake_start)
    monkeypatch.setattr(dispatch_agent, "mode", agent)
    monkeypatch.setattr(dispatch_agent, "premise", agent)
    monkeypatch.setattr(dispatch_backlog, "as_spec", lambda spec: spec)
    monkeypatch.setattr(dispatch_budget, "book_agent", lambda *a, **k: None)
    monkeypatch.setattr(dispatch_budget, "usage_today", lambda slug: dispatch_budget.Usage("d", 0))
    monkeypatch.setattr(dispatch_gate, "gate", lambda *a, **k: dispatch_gate.Gate())
    monkeypatch.setattr(run_slot, "holders", lambda slug: [])
    monkeypatch.setattr(dispatch_slots, "_show", lambda repo, branch, spec: None)
    monkeypatch.setattr(host_load, "read", read)
    return SimpleNamespace(state=state, calls=calls, tmp=tmp_path, monkeypatch=monkeypatch)


def policy():
    return SimpleNamespace(values={"slots": 4, "budget": {}, "priority": []}, defaulted=["ship_slots"])


def schedule(env, units, *cands, gate=None):
    snap = SimpleNamespace(issues=[{"number": c.number, "comments": []} for c in cands if c.kind == "fix"], main_sha="x")
    verdicts = [dispatch_ready.Verdict(c, "ready") for c in cands]
    return dc._schedule(env.tmp, "slug", policy(), snap, env.state, units, verdicts, [], dispatch_budget.Usage("d", 0), act=True,
                        gate=gate or dispatch_gate.Gate())


def reasons(sched):
    return {e.v.item: (e.v.reason, e.v.detail) for e in sched.entries if not e.v.ready}


def test_a_busy_host_holds_the_first_ship_and_calls_no_agent_ac_270_11(env):  # AC-270.11
    sched = schedule(env, [], candidate("ship", 1))
    assert reasons(sched) == {"spec-001": ("host busy", BUSY)}
    assert env.calls.started == [] and env.calls.agent == 0


def test_a_busy_host_holds_the_first_fix_and_calls_no_agent_ac_270_11(env):  # AC-270.11
    sched = schedule(env, [], candidate("fix", 7))
    assert reasons(sched) == {"#7": ("host busy", BUSY)}
    assert env.calls.started == [] and env.calls.agent == 0


def test_the_second_ready_item_stays_in_the_queue_unheld_ac_270_11(env):  # AC-270.11
    sched = schedule(env, [], candidate("fix", 7), candidate("ship", 2))
    assert reasons(sched) == {"#7": ("host busy", BUSY)}
    second = sched.entries[1]
    assert second.v.ready and second.slot is None and not second.started
    assert env.calls.started == [] and env.calls.reads == 1


def test_a_host_that_is_not_busy_starts_as_before_ac_270_11(env):  # AC-270.11
    env.calls.busy = None
    sched = schedule(env, [], candidate("ship", 1), candidate("fix", 2))
    assert env.calls.started == ["spec-001", "#2"]
    assert reasons(sched) == {}


def test_no_free_slot_does_not_read_the_host_ac_270_11(env):
    units = [{"unit": f"u{n}", "key": f"u{n}", "kind": "fix", "status": "running", "slot": n} for n in range(1, 5)]
    sched = schedule(env, units, candidate("fix", 7))
    assert env.calls.reads == 0 and reasons(sched) == {}


def test_the_filler_window_starts_nothing_on_a_busy_host_ac_270_11(env):  # AC-270.11
    sched = dc.Schedule([], gate=dispatch_gate.Gate(filler=True))
    ships = dispatch_slots.build(env.tmp, "slug", policy(), env.state, [], dispatch_gate.Gate())
    env.monkeypatch.setattr(dc.dispatch_filler, "extra", lambda *a, **k: [])
    env.monkeypatch.setattr(dc.dispatch_filler, "window_rollover", lambda *a, **k: None)
    fillers = [dispatch_ready.Verdict(candidate("fix", 5), "ready"), dispatch_ready.Verdict(candidate("fix", 6), "ready")]
    dc._fill(env.tmp, "slug", policy(), SimpleNamespace(), env.state, [], fillers, [1, 2], ships,
             dispatch_budget.Usage("d", 0), sched, act=True)
    assert env.calls.started == []
    assert [(e.v.reason, e.v.ready) for e in sched.entries][0] == ("host busy", False)
    assert sched.entries[1].v.ready and not sched.entries[1].started
    assert env.calls.reads == 1


def test_a_running_unit_is_not_stopped_or_restarted_ac_270_11(env, monkeypatch):  # AC-270.11
    stops = []
    monkeypatch.setattr(du, "stop", lambda *a, **k: stops.append(a), raising=False)
    unit = {"unit": "spec-009.1", "key": "spec-009", "kind": "ship", "status": "running", "slot": 1, "worktree": str(env.tmp)}
    schedule(env, [unit], candidate("fix", 7))
    assert stops == [] and env.calls.started == [] and unit["status"] == "running"


def test_evaluate_shows_the_hold_ac_270_11(env, monkeypatch):  # AC-270.11
    mp = env.monkeypatch
    cand = candidate("ship", 1)
    mp.setattr(ds, "slug_of", lambda repo: "slug")
    mp.setattr(ds, "all_units", lambda slug: [])
    mp.setattr(dispatch_budget, "book", lambda slug, units: dispatch_budget.Usage("d", 0))
    mp.setattr(dispatch_backlog, "snapshot",
               lambda *a, **k: SimpleNamespace(issues=[], main_sha="x", unavailable={}, read_at="t", roadmap=""))
    mp.setattr(dc, "_judge", lambda *a, **k: ([dispatch_ready.Verdict(cand, "ready")], [], []))
    mp.setattr(dc.dispatch_view, "plan_doc", lambda repo, slug, pol, docs, **k: {"candidates": docs})
    doc = dc.evaluate(env.tmp, policy())
    [row] = doc["candidates"]
    assert row["verdict"] == "held" and row["reason"] == "host busy" and row["detail"] == BUSY
