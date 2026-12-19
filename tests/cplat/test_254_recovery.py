"""Spec 254 recovery: the foreground `cplat spec land <id>` of a spec the ship has already moved to `building` (AC-254.7)."""
import land_merge
from support254 import SPEC_ID, Bg, started
from test_254_land import w  # noqa: F401  (fixture)
from test_spec_pr import run
import spec


def test_a_foreground_land_of_a_building_spec_with_a_record_recovers_ac_254_7(w, monkeypatch):  # AC-254.7
    bg = Bg(monkeypatch)
    started(w.root, bg)
    bg.live.clear()
    spec.set_status(spec.read(w.root / "docs" / "specs" / SPEC_ID), "building", None)
    assert run(w, "land", SPEC_ID) == 0
    [(args, kw)] = w.waits
    assert kw["mode"] is land_merge.REMOTE


def test_a_foreground_land_of_a_building_spec_without_a_record_still_refuses_ac_254_7(w, monkeypatch, capsys):  # AC-254.7
    Bg(monkeypatch)
    spec.set_status(spec.read(w.root / "docs" / "specs" / SPEC_ID), "building", None)
    assert run(w, "land", SPEC_ID) == 1
    assert "not approved" in capsys.readouterr().err and w.waits == []
