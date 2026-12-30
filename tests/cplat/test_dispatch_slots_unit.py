"""Unit tests of dispatch_slots, Pace.week_burn and Gate.pace (spec 270, task t2)."""
import datetime as dt
from types import SimpleNamespace

import pytest

import dispatch_budget as db
import dispatch_claims
import dispatch_gate
import dispatch_pace as dpace
import dispatch_ready
import dispatch_slots as dslots
import dispatch_state as ds
from dispatch_policy import PLAN_DEFAULTS, Policy

NOW = dt.datetime(2026, 11, 18, 12, 0, 0)
H = 3600


def _plan(*tasks):
    body = "".join(f"  - {t}\n" for t in tasks)
    return f"---\nspec_id: 1-x\nshape: platform\ntasks:\n{body}---\n"


def _policy(**values):
    return Policy(values={"slots": 4, "ship_slots": 3, **values})


# ---------------- plan files and overlap ----------------

def test_plan_files_skip_done_and_gitops_tasks_and_normalise():
    text = _plan("{id: t1, title: a, files: [./a.py], covers: [], done: true}",
                 "{id: t2, title: b, files: [./b.py, d/], covers: []}",
                 "{id: t3, title: c, files: [g.yaml], covers: [], repo: gitops}")
    assert dslots.plan_files(text) == frozenset({"b.py", "d/"})


def test_plan_files_of_an_unreadable_plan_is_none():
    assert dslots.plan_files(None) is None
    assert dslots.plan_files("") is None
    assert dslots.plan_files("no front matter") is None
    assert dslots.plan_files("---\ntasks: [unclosed\n---\n") is None
    assert dslots.plan_files("---\ntasks: []\n---\n") is None


def test_all_tasks_done_gives_an_empty_set_that_overlaps_nothing():
    text = _plan("{id: t1, title: a, files: [a.py], covers: [], done: true}")
    assert dslots.plan_files(text) == frozenset()


def test_overlap_by_file_directory_entry_existing_directory_and_glob(tmp_path):
    (tmp_path / "pkg").mkdir()
    o = dslots.overlapping
    assert o(frozenset({"a.py", "b.py"}), frozenset({"b.py"})) == ["b.py"]
    assert o(frozenset({"docs/y.md", "docs/x.md", "z"}), frozenset({"docs/"})) == ["docs/x.md", "docs/y.md"]
    assert o(frozenset({"pkg/m.py"}), frozenset({"pkg"}), tmp_path) == ["pkg/m.py"]
    assert o(frozenset({"pkg/m.py"}), frozenset({"pkg"})) == []                 # not a directory without the checkout
    assert o(frozenset({"s/a.py", "s/b.txt"}), frozenset({"s/*.py"})) == ["s/a.py"]
    assert o(frozenset({"docsx/a"}), frozenset({"docs/"})) == []
    assert o(frozenset({"docs/"}), frozenset({"docs/a.md"})) == ["docs/"]       # the directory entry of the candidate


def test_overlap_names_the_first_holder_with_at_most_three_sorted_paths():
    a = dslots.Holder("spec-1.1", "spec-1", "unit", frozenset({"x.py"}))
    b = dslots.Holder("spec-2.1", "spec-2", "unit", frozenset({"d/"}))
    ships = dslots.ShipSlots(total=3, configured=True, cap=3, cap_reason=None, holders=[a, b])
    assert ships.overlap(frozenset({"d/5", "d/4", "d/3", "d/2", "x.py"})) == "spec-1.1: x.py"
    assert ships.overlap(frozenset({"d/5", "d/4", "d/3", "d/2"})) == "spec-2.1: d/2, d/3, d/4"
    assert ships.overlap(frozenset()) is None


# ---------------- ship holders ----------------

def _unit(name, status="running", started="2026-11-18T10:00:00", kind="ship", worktree=None, spec=None):
    return {"unit": name, "item": name.split(".")[0], "kind": kind, "status": status, "started_at": started,
            "worktree": worktree, "spec": spec}


def _gate():
    return dispatch_gate.Gate()


def test_build_takes_unended_ship_units_in_start_order_and_reads_their_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    wt = tmp_path / "wt"
    (wt / "docs" / "specs" / "1-x").mkdir(parents=True)
    (wt / "docs" / "specs" / "1-x" / "plan.md").write_text(_plan("{id: t1, title: a, files: [a.py], covers: []}"))
    units = [_unit("spec-2.1", started="2026-11-18T11:00:00"), _unit("spec-1.1", worktree=str(wt), spec="1-x"),
             _unit("spec-3.1", status="done"), _unit("issue-4.1", kind="fix"), _unit("spec-5.1", status="stuck")]
    ships = dslots.build(tmp_path, "o/r", _policy(), {}, units, _gate(), now=NOW)
    assert [h.name for h in ships.holders] == ["spec-1.1", "spec-2.1"]
    assert ships.holders[0].files == frozenset({"a.py"}) and ships.holders[1].files is None
    assert (ships.total, ships.cap, ships.cap_reason) == (3, 3, None)
    assert dslots.build(tmp_path, "o/r", _policy(), {}, units, _gate(), now=NOW, read_plans=False).holders[0].files is None


def test_total_is_ship_slots_at_most_the_effective_slots():
    assert dslots.total(_policy(), {}) == 3
    assert dslots.total(_policy(), {"steering": {"slots": 1}}) == 1
    assert dslots.total(Policy(values={"slots": 4}), {}) == 1
    assert dslots.total(_policy(slots=2, ship_slots=2), {}) == 2
    assert dslots.total(_policy(slots=2, ship_slots=2), {"steering": {"slots": 1}}) == 1


def test_configured_follows_the_defaulted_list():
    p = _policy()
    p.defaulted.append("ship_slots")
    assert dslots.build(None, "o/r", p, {}, [], _gate(), now=NOW).configured is False  # type: ignore[arg-type]
    assert dslots.build(None, "o/r", _policy(), {}, [], _gate(), now=NOW).configured is True  # type: ignore[arg-type]


def test_busy_with_one_slot_names_the_one_unit_like_ship_busy_unit():
    units = [_unit("spec-259.1")]
    ships = dslots.ShipSlots(total=1, configured=False, cap=1, cap_reason=None, holders=[dslots.Holder("spec-259.1", "spec-259", "unit", None)])
    assert ships.busy() == dispatch_ready.ship_busy_unit(units) == "spec-259.1"
    ships.holders.clear()
    assert ships.busy() is None


def test_doc_counts_running_and_claims():
    holders = [dslots.Holder("spec-1.1", "spec-1", "unit", None), dslots.Holder("spec-2", "spec-2", "claim", None)]
    ships = dslots.ShipSlots(total=3, configured=True, cap=2, cap_reason="pace", holders=holders)
    assert ships.doc() == {"total": 3, "running": 2, "claims": 1, "cap": 2, "cap_reason": "pace", "configured": True}


# ---------------- remote claims ----------------

def _claim(item, *, kind="ship", expires=NOW + dt.timedelta(hours=1), reported=None, branch="feature/x", spec="1-x"):
    return {"claim_id": f"c-{item}", "status": "out", "item": item, "key": item, "kind": kind, "branch": branch, "spec": spec,
            "lease_expires_at": expires.isoformat(timespec="seconds"), "reported_at": reported}


def _write_claims(slug, *claims):
    for c in claims:
        dispatch_claims.update(slug, c["claim_id"], lambda rec, c=c: c)


def test_live_claims_are_ship_claims_under_a_lease_and_not_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    _write_claims("o/r", _claim("spec-1"), _claim("spec-2", expires=NOW - dt.timedelta(seconds=1)),
                  _claim("spec-3", reported="2026-11-18T11:00:00"), _claim("issue-4", kind="fix"))
    assert [c["item"] for c in dslots.live_claims("o/r", NOW)] == ["spec-1"]
    assert dslots.live_claims("o/none", NOW) == []


def test_a_live_claim_holds_a_slot_after_the_local_units(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    _write_claims("o/r", _claim("spec-9", branch=""))
    ships = dslots.build(tmp_path, "o/r", _policy(), {}, [_unit("spec-1.1")], _gate(), now=NOW)
    assert [(h.name, h.source) for h in ships.holders] == [("spec-1.1", "unit"), ("spec-9", "claim")]
    assert ships.doc()["claims"] == 1


# ---------------- week_burn and the pace cap ----------------

def _readings(history, used=40.0, last_at=None):
    t = NOW.timestamp()
    resets7, resets5 = t + 3.5 * 86400, t + 3 * H
    last_at = t - 240 if last_at is None else last_at
    seven = {"last": {"at": last_at, "used": used, "resets_at": resets7},
             "history": [{"at": last_at - back, "used": u, "resets_at": r if r else resets7} for back, u, r in history]
             + [{"at": last_at, "used": used, "resets_at": resets7}]}
    five = {"last": {"at": last_at, "used": 10, "resets_at": resets5}, "history": [{"at": last_at, "used": 10, "resets_at": resets5}]}
    return {"five_hour": five, "seven_day": seven}


def _pace(readings):
    policy = Policy(values={"budget": {"mode": "plan", "plan": dict(PLAN_DEFAULTS)}})
    return dpace.pace(policy, NOW, readings=readings, tape=lambda a, b: 0, limit={"until": 0})


def test_week_burn_from_the_oldest_point_one_to_six_hours_back():
    p = _pace(_readings([(7 * H, 5.0, None), (5 * H, 25.0, None), (2 * H, 34.0, None)]))
    assert p.week_burn == pytest.approx(3.0)                     # (40 - 25) / 5 h; the point 7 h back is too old
    assert p.week_target == pytest.approx(PLAN_DEFAULTS["weekly_target"] * 100)


def test_week_burn_ignores_points_of_another_window_and_too_recent_ones():
    assert _pace(_readings([(3 * H, 10.0, 12345.0)])).week_burn is None      # another resets_at
    assert _pace(_readings([(1800, 39.0, None)])).week_burn is None          # half an hour back
    assert _pace(_readings([])).week_burn is None
    assert dpace.doc(_pace(_readings([(2 * H, 34.0, None)])), Policy(values={"budget": {"mode": "plan"}}))  # doc has no burn key
    assert "week_burn" not in dpace.doc(_pace(_readings([(2 * H, 34.0, None)])), Policy(values={"budget": {"mode": "plan"}}))


def test_pace_cap_is_clamped_to_one_over_the_target_and_total_under_it():
    over = _pace(_readings([(3 * H, 31.0, None)]))          # 3 points an hour
    assert dslots.pace_cap(over, 3, 2, NOW) == (1, "pace")
    under = _pace(_readings([(3 * H, 39.7, None)]))         # 0.1 points an hour
    assert dslots.pace_cap(under, 3, 1, NOW) == (3, None)
    assert dslots.pace_cap(None, 3, 1, NOW) == (3, None)
    assert dslots.pace_cap(_pace(_readings([])), 3, 1, NOW) == (3, None)


def test_pace_cap_between_one_and_total():
    # 84 h left, used 40, target 92: burn 1/h projects 124 > 92; with 1 running per = 1 -> floor(52 / 84) = 0 -> 1
    # with 6 running per = 1/6 -> floor(52 / 14) = 3
    p = _pace(_readings([(3 * H, 37.0, None)]))
    assert dslots.pace_cap(p, 4, 1, NOW) == (1, "pace")
    assert dslots.pace_cap(p, 4, 6, NOW) == (3, "pace")
    assert dslots.pace_cap(p, 3, 6, NOW) == (3, None)         # the cap reaches total: no pace reason


def test_gate_carries_the_pace_in_mode_plan_only(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    usage = db.Usage(day="2026-11-18", used=0)
    assert dispatch_gate.gate("o/r", Policy(values={"budget": {"mode": "cost"}}), ds.empty(), usage, now=NOW).pace is None
    plan = dispatch_gate.gate("o/r", Policy(values={"budget": {"mode": "plan", "plan": dict(PLAN_DEFAULTS)}}), ds.empty(), usage, now=NOW)
    assert isinstance(plan.pace, dpace.Pace)


# ---------------- cost reservation ----------------

def _budget(**kw):
    return _policy(budget={"usd_per_day": 20.0, "per_unit": kw})


def _holders(*names, source="unit"):
    return [dslots.Holder(n, n, source, None) for n in names]


def _ships(*holders):
    return dslots.ShipSlots(total=3, configured=True, cap=3, cap_reason=None, holders=list(holders))


def _state_with_history(costs):
    st = ds.empty()
    day = ds.today()
    st["ledger"][day] = {"units": {}, "usd": {}}
    for i, c in enumerate(costs):
        st["history"].append({"unit": f"spec-{i}.1", "kind": "ship", "started_at": ds.stamp(), "ended_at": ds.stamp()})
        st["ledger"][day]["usd"][f"spec-{i}.1"] = c
    return st


def test_no_reservation_without_a_limit_or_a_holder():
    usage = db.Usage(day="d", used=0, usd=0.0)
    assert dslots.budget_short("o/r", _policy(), {}, usage, _ships(*_holders("spec-1.1"))) is None
    assert dslots.budget_short("o/r", _budget(cost=5.0), ds.empty(), usage, _ships()) is None


def test_reservation_with_per_unit_cost_subtracts_what_a_holder_already_spent():
    policy = _budget(cost=5.0)
    st = {"counted_usd": {"spec-1.1": 3.0}}
    # reserve = 5 - 3 = 2; left = 20 - 10 - 2 = 8 >= 5
    assert dslots.budget_short("o/r", policy, st, db.Usage(day="d", used=0, usd=10.0), _ships(*_holders("spec-1.1"))) is None
    # left = 20 - 14 - 2 = 4 < 5
    short = dslots.budget_short("o/r", policy, st, db.Usage(day="d", used=0, usd=14.0), _ships(*_holders("spec-1.1")))
    assert short == "daily budget: $4.00 left after the running ship units, a ship unit needs about $5.00"


def test_reservation_counts_the_full_estimate_for_claims_and_cycle_holders():
    policy = _budget(cost=5.0)
    usage = db.Usage(day="d", used=0, usd=8.0)
    # reserve = 5 (claim) + 5 (cycle) = 10; left = 20 - 8 - 10 = 2 < 5
    ships = _ships(*_holders("spec-1", source="claim"), *_holders("spec-2", source="cycle"))
    assert dslots.budget_short("o/r", policy, {}, usage, ships) == \
        "daily budget: $2.00 left after the running ship units, a ship unit needs about $5.00"


def test_estimate_is_the_median_cost_of_ship_units_in_the_history():
    assert dslots.estimate_usd("o/r", _budget(), _state_with_history([2.0, 8.0, 4.0])) == 4.0
    assert dslots.estimate_usd("o/r", _budget(cost=7.5), _state_with_history([2.0])) == 7.5


def test_no_estimate_holds_with_one_ship_unit_at_a_time():
    st = ds.empty()
    st["history"].append({"unit": "issue-1.1", "kind": "fix", "ended_at": ds.stamp()})
    assert dslots.estimate_usd("o/r", _budget(), st) is None
    short = dslots.budget_short("o/r", _budget(), st, db.Usage(day="d", used=0, usd=0.0), _ships(*_holders("spec-1.1")))
    assert short == "daily budget: no estimate of a ship unit's cost yet; one ship unit at a time"


def test_the_history_estimate_feeds_the_reservation():
    st = _state_with_history([6.0])
    short = dslots.budget_short("o/r", _budget(), st, db.Usage(day="d", used=0, usd=10.0), _ships(*_holders("spec-9.1")))
    assert short == "daily budget: $4.00 left after the running ship units, a ship unit needs about $6.00"


def test_candidate_files_read_the_plan_of_the_snapshot_spec():
    cand = SimpleNamespace(spec={"plan": _plan("{id: t1, title: a, files: [a.py], covers: []}")})
    assert dslots.candidate_files(cand) == frozenset({"a.py"})
    assert dslots.candidate_files(SimpleNamespace(spec=None)) is None
