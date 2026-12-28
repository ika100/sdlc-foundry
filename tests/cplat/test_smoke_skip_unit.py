"""Unit tests for the smoke skip of a component without a URL (spec 258, t5): edge cases beside the acceptance tests."""
from __future__ import annotations

import smoke

LINE = "report: no URL (scheduled), smoke skipped"


def test_skip_line_round_trips_through_is_skip():
    assert smoke.is_skip(smoke.skip_line("nightly-report", "scheduled"))


def test_is_skip_rejects_the_ordinary_no_url_reasons():
    assert not smoke.is_skip("shop has no dev URL (not exposed in dev)")
    assert not smoke.is_skip("report: no URL, smoke skipped")


def test_skipped_result_keeps_the_unchecked_criteria():
    res = smoke.skipped("staging", LINE, ["AC-1.1", "AC-1.2"])
    assert res.criteria == {"AC-1.1": "unchecked", "AC-1.2": "unchecked"}
    assert res.skip and not res.ok and res.row() == "skipped (no URL)"


def test_ship_finish_adds_the_skip_line_once(monkeypatch, tmp_path):
    import ship
    monkeypatch.setattr(ship, "_smoke_state", lambda *a, **kw: None)
    monkeypatch.setattr(ship.staging_deploy, "promote", lambda *a, **kw: (True, []))
    monkeypatch.setattr(ship, "_done", lambda repo, st, lines: (True, lines))
    ok, lines = ship._smoke_finish(tmp_path, {}, smoke.skipped("dev", LINE, []), ["a", LINE])
    assert ok and lines.count(LINE) == 1
    assert lines[-1] == "Smoke (dev): skipped (no URL)"
    assert not any(ln.startswith("NOT VERIFIED") for ln in lines)
