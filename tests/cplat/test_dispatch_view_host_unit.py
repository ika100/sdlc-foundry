"""Unit tests of the host line and the host object in `dispatch status` (spec 270 t12, AC-270.11)."""
import datetime as dt
from pathlib import Path

import pytest
import yaml

import dispatch_policy
import dispatch_state as ds
import dispatch_view as dv
import host_load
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


def _lines(home, probe, monkeypatch, **raw):
    monkeypatch.setenv(host_load.PROBE_ENV, probe)
    return dv.render_status(dv.status_doc(home, SLUG, _policy(home, **raw))).splitlines()


def test_the_line_shows_a_known_free_memory(home, monkeypatch):
    assert "host: load 3.2 of 12, 18.4 GiB free" in _lines(home, "3.2,18.4", monkeypatch, slots=2, host={"max_load": 12})


def test_the_line_shows_a_question_mark_for_an_unknown_free_memory(home, monkeypatch):
    assert "host: load 3.2 of 12, ? GiB free" in _lines(home, "3.2,?", monkeypatch, slots=2, host={"max_load": 12})


def test_the_line_comes_after_the_slots_and_idle_lines(home, monkeypatch):
    lines = _lines(home, "3.2,18.4", monkeypatch, slots=2, host={"max_load": 12})
    slots = next(i for i, x in enumerate(lines) if x.startswith("slots:"))
    idle = next(i for i, x in enumerate(lines) if x.startswith("idle:"))
    assert idle == slots + 1
    assert lines[idle + 1] == "host: load 3.2 of 12, 18.4 GiB free"


def test_the_line_follows_the_ship_units_line(home, monkeypatch):
    lines = _lines(home, "3.2,18.4", monkeypatch, slots=3, ship_slots=2, host={"max_load": 12})
    slots = next(i for i, x in enumerate(lines) if x.startswith("slots:"))
    ship = next(i for i, x in enumerate(lines) if x.startswith("ship units:"))
    assert slots < ship
    assert lines[ship + 1] == "host: load 3.2 of 12, 18.4 GiB free"


def test_the_status_document_fits_the_json_page(home, monkeypatch):
    monkeypatch.setenv(host_load.PROBE_ENV, "14.2,3.1")
    doc = dv.status_doc(home, SLUG, _policy(home, slots=2, host={"max_load": 12}))
    assert doc["host"] == {"load": 14.2, "max_load": 12, "free_gib": 3.1, "min_free_gib": 4, "busy": True}
    page = jo.parse_page((ROOT / jo.PAGE).read_text())
    assert jo.check_output(page["cplat dispatch status --json"], doc) == []
