"""Unit tests of the ship units in `dispatch status` and `plan` (spec 270 t4): the line, the pace suffix, the claims and the JSON page."""
import datetime as dt
from pathlib import Path

import pytest
import yaml

import dispatch_policy
import dispatch_state as ds
import dispatch_view as dv
import json_outputs as jo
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


def _policy(tmp_path, **raw):
    (tmp_path / ".platform").mkdir(exist_ok=True)
    (tmp_path / ".platform" / "dispatch.yml").write_text(yaml.safe_dump(raw))
    return dispatch_policy.load(tmp_path)


def _claim(lease: str, **fields) -> None:
    claim = {"kind": "ship", "item": "spec-009", "lease_expires_at": lease, **fields}
    ds.update(SLUG, lambda st: st.setdefault("claims", {}).update({"spec-009": claim}))


def test_the_line_shows_k_of_n_only_when_ship_slots_is_configured(home):
    on = dv.render_status(dv.status_doc(home, SLUG, _policy(home, slots=3, ship_slots=2)))
    assert "ship units: 0 of 2" in on.splitlines()
    off = dv.render_status(dv.status_doc(home, SLUG, _policy(home, slots=3)))
    assert not [ln for ln in off.splitlines() if ln.startswith("ship units:")]
    assert dv.status_doc(home, SLUG, _policy(home, slots=3))["slots"]["ship"]["configured"] is False


def test_the_line_names_pace_when_pace_lowers_the_cap():
    ship = {"total": 3, "running": 1, "claims": 0, "cap": 1, "cap_reason": "pace", "configured": True}
    assert dv._ship_line(ship) == "ship units: 1 of 3 (pace)"
    assert dv._ship_line({**ship, "cap": 3, "cap_reason": None}) == "ship units: 1 of 3"


def test_a_live_remote_claim_counts_as_a_running_ship_unit(home):
    _claim("2026-11-10T13:00:00")
    doc = dv.status_doc(home, SLUG, _policy(home, slots=3, ship_slots=2))
    assert doc["slots"]["ship"]["running"] == 1 and doc["slots"]["ship"]["claims"] == 1
    assert "ship units: 1 of 2" in dv.render_status(doc).splitlines()


def test_an_expired_or_reported_claim_does_not_count(home):
    _claim("2026-11-10T11:00:00")
    assert dv.status_doc(home, SLUG, _policy(home, slots=3, ship_slots=2))["slots"]["ship"]["running"] == 0
    _claim("2026-11-10T13:00:00", reported_at="2026-11-10T11:30:00")
    assert dv.status_doc(home, SLUG, _policy(home, slots=3, ship_slots=2))["slots"]["ship"]["running"] == 0


def test_the_status_and_plan_documents_fit_the_json_page(home):
    page = jo.parse_page((ROOT / jo.PAGE).read_text())
    policy = _policy(home, slots=3, ship_slots=2)
    status = dv.status_doc(home, SLUG, policy)
    plan = dv.plan_doc(home, SLUG, policy, [])
    assert status["slots"]["ship"] == plan["slots"]["ship"]
    assert jo.check_output(page["cplat dispatch status --json"], status) == []
    assert jo.check_output(page["cplat dispatch plan --json"], plan) == []
