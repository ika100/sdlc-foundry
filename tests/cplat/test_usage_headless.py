"""Unit tests for usage_headless / usage_readings.record_points (spec 262, t1)."""
import datetime as dt
import json

import pytest

import usage_headless as uh
import usage_readings as ur

NOW = 1_800_000_000.0
H5, D7 = 3 * 3600, 3 * 86400


def ev(five=None, seven=None):
    wins = {}
    for name, v in (("five_hour", five), ("seven_day", seven)):
        if v is not None:
            wins[name] = {"utilization": v[0], "resetsAt": v[1]}
    return {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": wins}}


@pytest.fixture()
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("CPLAT_SENSOR_NOW", raising=False)
    return tmp_path / "sdlc-foundry" / "usage"


def test_one_window_only():
    found = uh.points_of(ev(five=(0.42, NOW + H5)), NOW)
    assert found == {"five_hour": {"at": NOW, "used": 42.0, "resets_at": NOW + H5, "origin": "headless"}}


def test_both_windows():
    assert set(uh.points_of(ev((0.1, NOW + H5), (0.2, NOW + D7)), NOW)) == {"five_hour", "seven_day"}


@pytest.mark.parametrize("u", [-0.01, 1.01, True, "0.5", None])
def test_utilization_out_of_range_or_wrong_type(u):
    assert uh.points_of(ev(five=(u, NOW + H5)), NOW) == {}


def test_millisecond_reset_is_skipped():
    assert uh.points_of(ev(five=(0.5, (NOW + H5) * 1000)), NOW) == {}


def test_iso_reset_needs_an_offset():
    iso = dt.datetime.fromtimestamp(NOW + H5, dt.timezone.utc).isoformat()
    assert uh.points_of(ev(five=(0.5, iso)), NOW)["five_hour"]["resets_at"] == pytest.approx(NOW + H5)
    naive = dt.datetime.fromtimestamp(NOW + H5, dt.timezone.utc).replace(tzinfo=None).isoformat()
    assert uh.points_of(ev(five=(0.5, naive)), NOW) == {}


def test_bool_reset_is_skipped():
    assert uh.points_of(ev(five=(0.5, True)), NOW) == {}


def test_older_headless_point_does_not_replace_newer_statusline_last(state):
    state.mkdir(parents=True)
    last = {"at": NOW, "used": 10, "resets_at": NOW + H5}
    (state / "readings.json").write_text(json.dumps({"schema": 1, "five_hour": {"last": last, "history": [last]}}))
    ur.record_points({"five_hour": {"at": NOW - 100, "used": 99.0, "resets_at": NOW + H5}}, "headless")
    doc = json.loads((state / "readings.json").read_text())
    assert doc["five_hour"]["last"] == last and ur.origin_of(doc["five_hour"]["last"]) == "statusline"


def test_record_event_uses_the_sensor_clock_seam(state, monkeypatch):
    monkeypatch.setenv("CPLAT_SENSOR_NOW", str(NOW))
    assert uh.record_event(ev(five=(0.3, NOW + H5))) is True
    last = json.loads((state / "readings.json").read_text())["five_hour"]["last"]
    assert last["at"] == NOW and ur.origin_of(last) == "headless"


def test_unwritable_usage_dir_does_not_raise(state, capsys):
    state.parent.mkdir(parents=True)
    state.write_text("a file")
    assert uh.record_event(ev(five=(0.3, NOW + H5)), NOW) is False
    assert uh.record_stream(json.dumps(ev(five=(0.3, NOW + H5))), NOW) == 0
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_origin_of():
    assert ur.origin_of(None) is None
    assert ur.origin_of({"at": 1}) == "statusline"
    assert ur.origin_of({"origin": "headless"}) == "headless"
