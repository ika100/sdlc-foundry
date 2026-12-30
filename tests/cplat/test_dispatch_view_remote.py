"""Module-level tests of dispatch_view for remote claims (spec 265: AC-265.1, AC-265.8, AC-265.9), from claim records made through dispatch_claims."""
import datetime as dt

import pytest

import dispatch_claims as dc
import dispatch_gate
import dispatch_policy
import dispatch_state as ds
import dispatch_view as dv
import runs

SLUG = "acme/shop-api"
NOW = dt.datetime(2026, 11, 10, 12, 0, 0)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(ds, "now", lambda: NOW)
    monkeypatch.setattr(runs, "_safe_buffer", lambda: [])
    return tmp_path


def claim(cid, n, status="out", lease="2026-11-10T14:30:00", **fields):
    rec = {"schema": 1, "claim_id": cid, "repo": SLUG, "unit": f"issue-{n}.1", "item": f"#{n}", "key": f"issue-{n}", "kind": "fix",
           "slot": n, "status": status, "claimed_at": "2026-11-10T11:00:00", "lease_expires_at": lease, **fields}
    dc.update(SLUG, cid, lambda r: {**r, **rec})
    return rec


def _slots(home, slots):
    import yaml
    (home / ".platform").mkdir(exist_ok=True)
    (home / ".platform" / "dispatch.yml").write_text(yaml.safe_dump({"slots": slots}))
    return dispatch_policy.load(home)


def test_a_building_and_a_landing_claim_are_listed_and_counted_ac_265_1(home):  # AC-265.1
    claim("c1", 1, pr=None)
    claim("c2", 2, status="landing", pr="https://github.com/acme/shop-api/pull/7")
    pol = _slots(home, 2)
    slots = dv.slots_doc(SLUG, pol)
    assert [(r["claim_id"], r["phase"], r["pr"], r["slot"]) for r in slots["remote"]] == [
        ("c1", "building", None, 1), ("c2", "landing", "https://github.com/acme/shop-api/pull/7", 2)]
    assert set(slots["remote"][0]) == {"claim_id", "unit", "item", "kind", "slot", "phase", "claimed_at", "lease_expires_at", "pr"}
    assert slots["running"] == 2 and slots["free"] == 1 and "expired" not in slots      # a landing claim holds no build slot
    doc = dv.status_doc(home, SLUG, pol)
    assert [r["claim_id"] for r in doc["slots"]["remote"]] == ["c1", "c2"] and doc["slots"]["expired"] == []


def test_the_text_lines_and_the_slots_line_ac_265_1(home):  # AC-265.1
    claim("c1", 1)
    claim("c2", 2, status="landing", pr="https://github.com/acme/shop-api/pull/7")
    pol = _slots(home, 3)
    text = dv.render_status(dv.status_doc(home, SLUG, pol))
    assert "slots: 1 of 3 building, 1 landing" in text
    assert "  remote: c1 #1 (lease until 14:30)" in text and "  remote: c2 #2 landing https://github.com/acme/shop-api/pull/7" in text
    plan = dv.render_plan(dv.plan_doc(home, SLUG, pol, []))
    assert "  remote: c1 #1 (lease until 14:30)" in plan


def test_a_lapsed_lease_is_not_live_and_is_listed_as_expired_ac_265_8(home):  # AC-265.8
    claim("c1", 1, lease="2026-11-10T11:30:00")                                   # still "out" but the lease has passed
    claim("c3", 3, status="lost", ended_at="2026-11-10T11:45:00")
    claim("c4", 4, status="lost", ended_at="2026-11-09T11:45:00")                 # yesterday: not shown
    pol = _slots(home, 1)
    doc = dv.status_doc(home, SLUG, pol)
    assert doc["slots"]["remote"] == [] and [e["claim_id"] for e in doc["slots"]["expired"]] == ["c3"]
    assert doc["slots"]["expired"][0] == {"claim_id": "c3", "unit": "issue-3.1", "item": "#3", "expired_at": "2026-11-10T11:45:00"}
    assert dv.slots_doc(SLUG, pol)["free"] == 1
    assert "  lease expired: c3" in dv.render_status(doc) and "c4" not in dv.render_status(doc)


def test_a_lost_claim_is_unknown_usage_but_never_holds_starts_ac_265_8(home):  # AC-265.8
    claim("c3", 3, status="lost", ended_at="2026-11-10T11:45:00")
    claim("c5", 5, status="lost", ended_at="2026-11-10T11:50:00", stale_reported=True)
    ds.update(SLUG, lambda st: st.setdefault("unknown", {}).update({"issue-9.1": "2026-11-10"}))
    pol = _slots(home, 1)
    assert dv.tokens_doc(SLUG, pol)["unknown"] == ["issue-3.1", "issue-9.1"]
    assert "usage unknown: issue-3.1, issue-9.1" in dv.render_status(dv.status_doc(home, SLUG, pol))
    ds.update(SLUG, lambda st: st["unknown"].clear())
    assert dv.tokens_doc(SLUG, pol)["unknown"] == ["issue-3.1"]
    gate = dv._gate(SLUG, pol, ds.load(SLUG), None)
    assert gate.why_not != "usage unknown" and dv.starts_doc(SLUG, pol)["why_not"] != "usage unknown"
    assert isinstance(gate, dispatch_gate.Gate)


def test_report_names_the_units_of_lost_leases_per_day_ac_265_8(home):  # AC-265.8
    claim("c3", 3, status="lost", ended_at="2026-11-10T11:45:00")
    claim("c4", 4, status="lost", ended_at="2026-11-09T11:45:00")
    claim("c5", 5, status="lost", ended_at="2026-11-09T12:00:00", stale_reported=True)
    ds.days_held(SLUG, "2026-11-08", "#9", "blocked")
    doc = dv.report_doc(SLUG)
    assert {d["day"]: d["usage_unknown"] for d in doc["days"]} == {"2026-11-10": ["issue-3.1"], "2026-11-09": ["issue-4.1"],
                                                                   "2026-11-08": []}
    text = dv.render_report(doc)
    assert "2026-11-10  delivered 0  escalated 0  held 0  tokens 0  usage unknown: issue-3.1" in text
    assert "2026-11-08  delivered 0  escalated 0  held 1  tokens 0\n" in text + "\n"


def test_wait_counts_building_claims_as_running_ac_265_1(home):  # AC-265.1
    claim("c1", 1)
    assert dv.check(SLUG)[0] is None
    code, lines = dv.check(SLUG, 5)
    assert code == 2 and lines[0] == "TIMEOUT: 1 unit(s) running after 5s" and "  remote c1 #1 lease until 14:30" in lines
    dc.update(SLUG, "c1", lambda r: r.update(status="landing"))
    assert dv.check(SLUG)[0] == 0                                                 # a landing claim is no running unit
    dc.update(SLUG, "c1", lambda r: r.update(status="done"))
    assert dv.check(SLUG)[0] == 0


def test_without_claim_records_the_documents_and_text_are_as_before_ac_265_9(home):  # AC-265.9
    pol = _slots(home, 1)
    ship = {"total": 1, "running": 0, "claims": 0, "cap": 1, "cap_reason": None, "configured": False}
    assert dv.slots_doc(SLUG, pol) == {"total": 1, "running": 0, "free": 1, "manual": [], "ship": ship}
    doc = dv.status_doc(home, SLUG, pol)
    assert set(doc["slots"]) == {"total", "ship", "units", "manual"}
    text = dv.render_status(doc)
    assert "remote" not in text and "lease expired" not in text and "slots: 0 of 1 in use" in text
    assert dv.tokens_doc(SLUG, pol)["unknown"] == []
    assert dv.render_report(dv.report_doc(SLUG)) == "nothing to report"
    assert dv.check(SLUG)[0] == 0
