"""Spec 264 t2: a caller hold in `steering.caller_holds` holds a dispatcher candidate with reason `hold` (AC-264.2)."""
import dispatch_backlog
import dispatch_policy
import dispatch_ready
import dispatch_state
import dispatch_view as dv

from dispatch_world import SLUG, world  # noqa: F401  (fixture)

REASON = "worker lost twice"


def _judge(world, caller_holds, units=None, skipped=None, **policy):
    world.policy(**policy)
    pol = dispatch_policy.load(world.repo)
    snap = dispatch_backlog.snapshot(world.repo, SLUG, max_age=0)
    cands = dispatch_backlog.candidates(snap, pol)
    st = dispatch_state.load(SLUG)
    st["steering"] = {**(st.get("steering") or {}), "caller_holds": caller_holds, "skipped": skipped or {}}
    return {v.item: v for v in dispatch_ready.judge(cands, snap, st, units or [], pol)}


def _hold(reason=REASON):
    return {"reason": reason, "since": "2026-11-10T12:00:00Z"}


def test_an_issue_with_a_caller_hold_is_held_with_the_callers_reason(world):  # AC-264.2
    world.issue(1)
    world.issue(2)
    by = _judge(world, {"issue-1": _hold()})
    assert (by["#1"].verdict, by["#1"].reason, by["#1"].detail) == ("held", "hold", REASON)
    assert by["#2"].ready
    assert dispatch_ready.text(by["#1"]) == f"held: {REASON}"


def test_a_spec_with_a_caller_hold_is_held(world):  # AC-264.2
    world.spec(7)
    (v,) = _judge(world, {"spec-007": _hold()}, sources=["specs"]).values()
    assert (v.verdict, v.reason, v.detail) == ("held", "hold", REASON)


def test_a_caller_hold_wins_over_skipped(world):  # AC-264.2
    world.issue(1)
    by = _judge(world, {"issue-1": _hold()}, skipped={"issue-1": {"reason": "later", "at": "x"}})
    assert (by["#1"].reason, by["#1"].detail) == ("hold", REASON)


def test_reasons_start_with_hold():
    assert dispatch_ready.REASONS[0] == "hold"


def test_a_state_without_the_caller_holds_key_judges_as_before(world):  # AC-264.2
    world.issue(1)
    world.policy()
    pol = dispatch_policy.load(world.repo)
    snap = dispatch_backlog.snapshot(world.repo, SLUG, max_age=0)
    st = dispatch_state.load(SLUG)
    st["steering"].pop("caller_holds", None)
    vs = dispatch_ready.judge(dispatch_backlog.candidates(snap, pol), snap, st, [], pol)
    assert [v.verdict for v in vs] == ["ready"]


def test_an_item_with_a_running_unit_is_no_candidate_so_it_goes_on(world):  # AC-264.2
    world.issue(1)
    unit = {"unit": "issue-1.1", "key": "issue-1", "kind": "fix", "status": "running", "branch": "fix/issue-1"}
    assert "#1" not in _judge(world, {"issue-1": _hold()}, units=[unit])


def test_the_views_print_held_with_the_exact_reason(tmp_path, monkeypatch):  # AC-264.2
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    row = {"item": "#1", "key": "issue-1", "kind": "fix", "title": "t", "verdict": "held", "reason": "hold", "detail": REASON,
           "mode": None, "slot": None, "premise": None, "approve": None}
    assert dv._held_text(row) == f"held: {REASON}"
    doc = dv.plan_doc(tmp_path, SLUG, dispatch_policy.load(tmp_path), [row])
    assert f"#1  fix  held: {REASON}  -  -  premise -  t" in dv.render_plan(doc)
