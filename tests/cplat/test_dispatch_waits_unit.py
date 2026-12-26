"""Wait intervals of the dispatcher (spec 270, AC-270.9): open, close, gap and midnight rules of dispatch_waits.observe."""
import datetime as dt

import pytest

import dispatch_state as ds
import dispatch_waits as dw

SLUG = "acme/shop-api"


def at(h, m=0, day=10):
    return dt.datetime(2026, 11, day, h, m)


def hold(reason="ship-busy", item="spec-259"):
    return [{"item": item, "reason": reason, "detail": None, "spec": "259-parallel"}]


@pytest.fixture()
def written(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    out = []
    monkeypatch.setattr(dw.runs, "dispatch_wait",
                        lambda repo, item, spec, reason, start, end: out.append((repo, item, spec, reason, start, end)))
    return out


def test_a_hold_opens_and_closes_when_it_ends(written):
    dw.observe(SLUG, hold(), at(9))
    assert written == [] and ds.load(SLUG)["waits"]["spec-259"]["from"] == at(9).isoformat(timespec="seconds")
    dw.observe(SLUG, hold(), at(9, 5))
    dw.observe(SLUG, [], at(9, 10))
    assert written == [(SLUG, "spec-259", "259-parallel", "ship-busy", at(9), at(9, 10))]
    assert ds.load(SLUG)["waits"] == {}


def test_a_reason_change_gives_two_records(written):
    dw.observe(SLUG, hold("ship-busy"), at(9))
    dw.observe(SLUG, hold("overlaps"), at(9, 10))
    dw.observe(SLUG, [], at(9, 20))
    assert [(w[3], w[4], w[5]) for w in written] == [("ship-busy", at(9), at(9, 10)), ("overlaps", at(9, 10), at(9, 20))]


def test_a_gap_of_20_minutes_closes_at_seen(written):
    dw.observe(SLUG, hold(), at(9))
    dw.observe(SLUG, hold(), at(9, 5))
    dw.observe(SLUG, hold(), at(9, 25))
    assert [(w[4], w[5]) for w in written] == [(at(9), at(9, 5))]
    assert ds.load(SLUG)["waits"]["spec-259"]["from"] == at(9, 25).isoformat(timespec="seconds")


def test_a_wait_across_midnight_is_split(written):
    dw.observe(SLUG, hold(), at(23, 50))
    dw.observe(SLUG, hold(), at(23, 58))
    dw.observe(SLUG, hold(), at(0, 5, day=11))
    midnight = at(0, 0, day=11)
    assert [(w[4], w[5]) for w in written] == [(at(23, 50), midnight)]
    assert ds.load(SLUG)["waits"]["spec-259"]["from"] == midnight.isoformat(timespec="seconds")
    dw.observe(SLUG, [], at(0, 10, day=11))
    assert (written[-1][4], written[-1][5]) == (midnight, at(0, 10, day=11))


def test_other_reasons_are_ignored(written):
    dw.observe(SLUG, hold("budget"), at(9))
    dw.observe(SLUG, [], at(9, 5))
    assert written == [] and ds.load(SLUG)["waits"] == {}
