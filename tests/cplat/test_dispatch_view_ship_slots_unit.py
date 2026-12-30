"""Module-level tests of dispatch_view for the ship units (spec 270: AC-270.1, AC-270.2, AC-270.8, AC-270.10)."""
import datetime as dt
from pathlib import Path

import pytest
import yaml

import dispatch_claims as dc
import dispatch_policy
import dispatch_state as ds
import dispatch_view as dv
import json_outputs
import runs

SLUG = "acme/shop-api"
NOW = dt.datetime(2026, 11, 10, 12, 0, 0)
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(ds, "now", lambda: NOW)
    monkeypatch.setattr(runs, "_safe_buffer", lambda: [])
    return tmp_path


def _policy(home, **values):
    (home / ".platform").mkdir(exist_ok=True)
    (home / ".platform" / "dispatch.yml").write_text(yaml.safe_dump(values))
    return dispatch_policy.load(home)


def _lines(home, pol):
    return dv.render_status(dv.status_doc(home, SLUG, pol)).splitlines()


def test_the_line_shows_when_ship_slots_is_set_ac_270_1(home):  # AC-270.1
    pol = _policy(home, slots=4, ship_slots=3)
    assert "ship units: 0 of 3" in _lines(home, pol)


def test_the_line_is_absent_without_ship_slots_ac_270_2(home):  # AC-270.2
    pol = _policy(home, slots=4)
    doc = dv.status_doc(home, SLUG, pol)
    assert doc["slots"]["ship"]["configured"] is False
    assert not [ln for ln in dv.render_status(doc).splitlines() if ln.startswith("ship units:")]


def test_the_pace_suffix_shows_when_pace_lowers_the_cap_ac_270_8(home):  # AC-270.8
    pol = _policy(home, slots=4, ship_slots=3)
    doc = dv.status_doc(home, SLUG, pol)
    doc["slots"]["ship"].update({"running": 1, "cap": 1, "cap_reason": "pace"})
    assert "ship units: 1 of 3 (pace)" in dv.render_status(doc).splitlines()
    doc["slots"]["ship"]["cap_reason"] = None
    assert "ship units: 1 of 3" in dv.render_status(doc).splitlines()


def test_a_remote_claim_is_counted_ac_270_10(home):  # AC-270.10
    rec = {"schema": 1, "claim_id": "c1", "repo": SLUG, "unit": "spec-9.1", "item": "spec-9", "key": "spec-9", "kind": "ship",
           "slot": 1, "status": "out", "claimed_at": "2026-11-10T11:00:00", "lease_expires_at": "2026-11-10T14:30:00"}
    dc.update(SLUG, "c1", lambda r: {**r, **rec})
    pol = _policy(home, slots=4, ship_slots=3)
    ship = dv.status_doc(home, SLUG, pol)["slots"]["ship"]
    assert ship["running"] == 1 and ship["claims"] == 1
    assert dv.plan_doc(home, SLUG, pol, [])["slots"]["ship"] == ship
    assert "ship units: 1 of 3" in _lines(home, pol)


def test_status_and_plan_documents_conform_to_the_page_ac_270_1(home):  # AC-270.1
    page = json_outputs.parse_page((ROOT / json_outputs.PAGE).read_text(), names=json_outputs.PUBLIC)
    pol = _policy(home, slots=4, ship_slots=3)
    for name, doc in (("cplat dispatch status --json", dv.status_doc(home, SLUG, pol)),
                      ("cplat dispatch plan --json", dv.plan_doc(home, SLUG, pol, []))):
        assert "ship" in doc["slots"]
        problems = json_outputs.check_output(page[name], doc)
        assert [p for p in problems if "host" not in p] == []      # the `host` rows are the status host task's (spec 270 t12)
