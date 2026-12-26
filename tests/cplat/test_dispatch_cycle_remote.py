"""Spec 265 t14: the cycle pass with a starter, remote claims in the slot count and the holds (AC-265.1, AC-265.2, AC-265.9)."""
import pytest

import dispatch_claims
import dispatch_cycle
import dispatch_units as du
from dispatch_world import world  # noqa: F401  (fixture)

SLUG = "acme/shop-api"


@pytest.fixture()
def env(world):
    world._patch_clock()
    world.policy(slots=2)
    for n in (1, 2, 3):
        world.issue(n, title=f"issue {n}", labels=["triaged", "bug"], created=f"2026-11-0{n}T08:00:00Z")
    return world


def policy(env):
    return du.dispatch_policy.load(env.repo)


def claim(cid, key, status=dispatch_claims.BUILDING, slot=1):
    dispatch_claims.update(SLUG, cid, lambda r: r.update(key=key, status=status, slot=slot, unit=f"{key}.1",
                                                         lease_expires_at="2999-01-01T00:00:00"))


def schedule(env, **kw):
    """The scheduling pass as the claim command runs it: acting, with a given starter."""
    repo, pol = env.repo, policy(env)
    import dispatch_backlog
    import dispatch_budget
    import dispatch_gate
    import dispatch_state as ds
    snap = dispatch_backlog.snapshot(repo, SLUG, max_age=0, fetch=False)
    units = ds.all_units(SLUG)
    state = ds.load(SLUG)
    usage = dispatch_budget.book(SLUG, units)
    gate = dispatch_gate.gate(SLUG, pol, state, usage)
    ordered, held, filler = dispatch_cycle._judge(repo, SLUG, pol, snap, state, units, gate)
    return dispatch_cycle._schedule(repo, SLUG, pol, snap, state, units, ordered, held, usage, act=True, gate=gate, filler=filler, **kw)


def fake_starter(log, declined=()):
    def start(repo, slug, cand, mode, slot, pol):
        log.append((cand.item, slot))
        if cand.item in declined:
            return du.Start(declined=True)
        return du.Start(unit={"unit": f"{cand.key}.1", "status": "running", "slot": slot})
    return start


def test_a_starter_replaces_the_local_start_and_limit_ends_the_pass_ac_265_1(env):  # AC-265.1
    log = []
    sched = schedule(env, starter=fake_starter(log), limit=1)
    assert log == [("#1", 1)] and sched.started == ["issue-1.1"]
    assert [e.v.item for e in sched.entries if e.v.ready and not e.started] == ["#2", "#3"]


def test_a_declined_start_keeps_the_item_ready_and_the_slot_free_ac_265_1(env):  # AC-265.1
    log = []
    sched = schedule(env, starter=fake_starter(log, declined={"#1"}), limit=1)
    assert log == [("#1", 1), ("#2", 1)]                       # the slot of the declined item went to the next one
    assert sched.declined == ["#1"] and sched.started == ["issue-2.1"]
    assert [e.v.item for e in sched.entries if e.v.ready and not e.started] == ["#1", "#3"]


def test_remote_claims_occupy_slots_ac_265_2(env):  # AC-265.2
    claim("c-1", "issue-1", slot=1)
    claim("c-2", "issue-2", slot=2)
    log = []
    sched = schedule(env, starter=fake_starter(log))
    assert log == [] and sched.started == []


def test_a_landing_claim_holds_no_slot_but_its_item_stays_held_ac_265_2(env):  # AC-265.2
    claim("c-1", "issue-1", status=dispatch_claims.LANDING, slot=1)
    log = []
    sched = schedule(env, starter=fake_starter(log), limit=2)
    assert [item for item, _ in log] == ["#2", "#3"]
    held = {e.v.item: (e.v.reason, e.v.detail) for e in sched.entries if not e.v.ready}
    assert held["#1"] == ("claimed", "remote: c-1")


def test_a_live_claim_holds_its_item_as_claimed_with_the_claim_id_ac_265_2(env):  # AC-265.2
    claim("c-7", "issue-3", slot=2)
    res = dispatch_cycle.run_cycle(env.repo, policy(env), announce=False)
    assert {"item": "#3", "reason": "claimed", "detail": "remote: c-7"} == {k: h[k] for h in res.held if h["item"] == "#3" for k in ("item", "reason", "detail")}
    assert len(res.started) == 1                                # slots=2, one taken by the claim


def test_the_cycle_without_claims_starts_as_before_ac_265_9(env):  # AC-265.9
    env.behave(mode="wait")
    res = dispatch_cycle.run_cycle(env.repo, policy(env), announce=False)
    assert res.started == ["issue-1.1", "issue-2.1"]
