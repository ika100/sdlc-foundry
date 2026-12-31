"""Spec 270 t3: the cycle, the filler and the preview schedule ship units through `dispatch_slots.ShipSlots`.

Seams: `du.start` is faked (it records the started items), the state is a dict behind `ds.load`, the units are plain dicts whose
worktrees hold a plan.md, the remote plan of a claim is the fake `dispatch_slots._show`.
"""
import datetime as dt
from types import SimpleNamespace

import pytest

import dispatch_agent
import dispatch_backlog
import dispatch_budget
import dispatch_claims
import dispatch_cycle as dc
import dispatch_gate
import dispatch_pace
import dispatch_ready
import dispatch_slots
import dispatch_state as ds
import dispatch_units as du
import run_slot

PLAN = "---\ntasks:\n  - {{id: t1, title: x, files: [{files}], covers: [AC-1.1], depends_on: []}}\n---\n"


def plan(*files):
    return PLAN.format(files=", ".join(files))


def policy(ship_slots=None, slots=4, budget=None):
    values = {"slots": slots, "budget": budget or {}, "priority": []}
    defaulted = ["ship_slots"]
    if ship_slots is not None:
        values["ship_slots"] = ship_slots
        defaulted = []
    return SimpleNamespace(values=values, defaulted=defaulted)


def candidate(n, *files, with_plan=True):
    spec = {"plan": plan(*files) if with_plan and files else None}
    return dispatch_backlog.Candidate(key=f"spec-{n:03d}", item=f"spec-{n:03d}", kind="ship", title=f"s{n}", labels=[], created="",
                                      text="", spec=spec, spec_id=f"{n:03d}-s")


def verdicts(*cands):
    return [dispatch_ready.Verdict(c, "ready") for c in cands]


@pytest.fixture
def env(monkeypatch, tmp_path):
    state: dict = {}
    started: list[str] = []

    def fake_start(repo, slug, cand, mode, slot, pol, filler=False):
        started.append(cand.item)
        return du.Start(unit={"unit": f"{cand.key}.1", "status": "running"})

    monkeypatch.setattr(ds, "load", lambda slug: state)
    monkeypatch.setattr(du, "start", fake_start)
    monkeypatch.setattr(dispatch_agent, "mode", lambda repo, spec: {"mode": "single"})
    monkeypatch.setattr(dispatch_backlog, "as_spec", lambda spec: spec)
    monkeypatch.setattr(dispatch_budget, "book_agent", lambda *a, **k: None)
    monkeypatch.setattr(dispatch_budget, "usage_today", lambda slug: dispatch_budget.Usage("d", 0))
    monkeypatch.setattr(dispatch_gate, "gate", lambda *a, **k: dispatch_gate.Gate())
    monkeypatch.setattr(run_slot, "holders", lambda slug: [])
    monkeypatch.setattr(dispatch_slots, "_show", lambda repo, branch, spec: None)
    return SimpleNamespace(state=state, started=started, tmp=tmp_path, monkeypatch=monkeypatch)


def running(env, n, *files, slot=None):
    """A running ship unit of spec n whose worktree holds a plan with `files`."""
    wt = env.tmp / f"wt{n}"
    d = wt / "docs" / "specs" / f"{n:03d}-s"
    d.mkdir(parents=True, exist_ok=True)
    if files:
        (d / "plan.md").write_text(plan(*files))
    return {"unit": f"spec-{n:03d}.1", "key": f"spec-{n:03d}", "kind": "ship", "status": "running", "slot": slot or n,
            "started_at": f"2026-11-10T0{n}:00:00", "worktree": str(wt), "spec": f"{n:03d}-s", "item": f"spec-{n:03d}"}


def schedule(env, pol, units, *cands, gate=None):
    snap = SimpleNamespace(issues=[], main_sha="x")
    gate = gate or dispatch_gate.Gate()
    usage = dispatch_budget.Usage("d", 0)
    return dc._schedule(env.tmp, "slug", pol, snap, env.state, units, verdicts(*cands), [], usage, act=True, gate=gate)


def held(sched):
    return {e.v.item: (e.v.reason, e.v.detail) for e in sched.entries if not e.v.ready}


def test_ship_slots_two_starts_two_units_and_holds_the_third_ship_busy_ac_270_1(env):  # AC-270.1
    sched = schedule(env, policy(2), [], candidate(1), candidate(2), candidate(3))
    assert env.started == ["spec-001", "spec-002"]
    assert held(sched) == {"spec-003": ("ship-busy", "spec-001, spec-002")}
    assert sched.ships.doc()["running"] == 2


def test_running_units_count_against_ship_slots_ac_270_1(env):  # AC-270.1
    sched = schedule(env, policy(2), [running(env, 1)], candidate(2), candidate(3))
    assert env.started == ["spec-002"]
    assert held(sched) == {"spec-003": ("ship-busy", "spec-001.1, spec-002")}


def test_without_ship_slots_the_second_is_held_with_the_one_id_ac_270_2(env):  # AC-270.2
    sched = schedule(env, policy(), [], candidate(1), candidate(2))
    assert env.started == ["spec-001"]
    assert held(sched) == {"spec-002": ("ship-busy", "spec-001")}


def test_an_overlapping_spec_is_held_while_a_later_one_starts_ac_270_4(env):  # AC-270.4
    sched = schedule(env, policy(3), [running(env, 1, "src/a.py", "src/b.py")], candidate(2, "src/b.py"), candidate(3, "src/c.py"))
    assert env.started == ["spec-003"]
    assert held(sched) == {"spec-002": ("overlaps", "spec-001.1: src/b.py")}


def test_a_spec_without_a_plan_starts_ac_270_4(env):  # AC-270.4
    schedule(env, policy(2), [running(env, 1, "src/a.py")], candidate(2, with_plan=False))
    assert env.started == ["spec-002"]


def test_a_live_claim_counts_as_a_holder_and_its_overlap_holds_ac_270_10(env, monkeypatch):  # AC-270.10
    claim = {"claim_id": "c-1", "item": "spec-009", "kind": "ship", "branch": "feature/9", "spec": "009-s",
             "status": dispatch_claims.BUILDING, "lease_expires_at": "2999-01-01T00:00:00", "reported_at": None}
    monkeypatch.setattr(dispatch_claims, "live", lambda slug, now=None: [claim])
    monkeypatch.setattr(dispatch_slots, "_show", lambda repo, branch, spec: plan("src/shared.py"))
    sched = schedule(env, policy(3), [], candidate(1, "src/shared.py"), candidate(2, "src/x.py"))
    assert env.started == ["spec-002"]
    assert held(sched) == {"spec-001": ("overlaps", "spec-009: src/shared.py")}
    full = schedule(env, policy(2), [], candidate(3), candidate(4))
    assert held(full) == {"spec-004": ("ship-busy", "spec-009, spec-003")}


def test_a_pace_cap_of_one_holds_the_next_unit_ac_270_8(env):  # AC-270.8
    window = dispatch_pace.Window(used=50.0, resets_at=(ds.now() + dt.timedelta(hours=24)).isoformat())
    pace = dispatch_pace.Pace(seven_day=window, week_burn=2.0, week_target=60.0)
    sched = schedule(env, policy(3), [running(env, 1)], candidate(2), gate=dispatch_gate.Gate(pace=pace))
    assert env.started == []
    assert held(sched) == {"spec-002": ("ship-busy", "spec-001.1")}
    assert sched.ships.doc()["cap"] == 1 and sched.ships.doc()["cap_reason"] == "pace"


def test_a_reservation_shortfall_holds_budget_ac_270_7(env):  # AC-270.7
    pol = policy(2, budget={"usd_per_day": 10, "per_unit": {"cost": 6}})
    sched = schedule(env, pol, [running(env, 1)], candidate(2))
    assert env.started == []
    [(reason, detail)] = held(sched).values()
    assert reason == "budget" and "daily budget" in detail


def test_the_filler_window_follows_the_same_rule_ac_270_1(env):  # AC-270.1
    sched = dc.Schedule([], gate=dispatch_gate.Gate(filler=True))
    ships = dispatch_slots.build(env.tmp, "slug", policy(1), env.state, [running(env, 1)], dispatch_gate.Gate())
    usage = dispatch_budget.Usage("d", 0)
    filler = dispatch_ready.Verdict(candidate(2), "ready")
    env.monkeypatch.setattr(dc.dispatch_filler, "extra", lambda *a, **k: [])
    env.monkeypatch.setattr(dc.dispatch_filler, "window_rollover", lambda *a, **k: None)
    dc._fill(env.tmp, "slug", policy(1), SimpleNamespace(), env.state, [], [filler], [1, 2], ships, usage, sched, act=True)
    assert env.started == []
    assert [(e.v.reason, e.v.detail) for e in sched.entries] == [("ship-busy", "spec-001.1")]


def _preview(env, pol, units, *cands):
    mp = env.monkeypatch
    mp.setattr(ds, "slug_of", lambda repo: "slug")
    mp.setattr(ds, "all_units", lambda slug: units)
    mp.setattr(du, "dead_escalating", lambda repo, slug, u: set())
    mp.setattr(dispatch_backlog, "snapshot", lambda *a, **k: SimpleNamespace())
    mp.setattr(dc, "_judge", lambda *a, **k: (verdicts(*cands), [], []))
    return dc.preview(env.tmp, pol)


def test_preview_after_names_the_busy_or_overlapping_holder_as_a_ref_ac_270_1(env):  # AC-270.1
    out = _preview(env, policy(2), [running(env, 1, "src/a.py")], candidate(2, "src/a.py"), candidate(3, "src/c.py"),
                   candidate(4, "src/d.py"))
    assert [(o["ref"], o["after"]) for o in out] == [("spec 2", "spec 1"), ("spec 3", None), ("spec 4", "spec 1")]


def test_preview_without_ship_slots_waits_for_the_first_ac_270_2(env):  # AC-270.2
    out = _preview(env, policy(), [], candidate(1), candidate(2))
    assert [o["after"] for o in out] == [None, "spec 1"]
