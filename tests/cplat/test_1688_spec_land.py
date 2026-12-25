"""#1688: the background land of a spec really runs, and a spec its own ship finished can still land."""
import land_merge
import pr
import spec
import spec_pr
from support254 import SPEC_ID, Bg, started
from test_254_land import w  # noqa: F401  (fixture)
from test_spec_pr import run


def _status(root, status):
    p = root / "docs" / "specs" / SPEC_ID / "spec.md"
    p.write_text(p.read_text().replace("status: approved", f"status: {status}", 1))
    assert spec.find(root, SPEC_ID).status == status


def test_the_background_land_hands_gh_the_pr_number_as_text(w, monkeypatch):
    bg = Bg(monkeypatch)
    rec = started(w.root, bg)
    assert isinstance(rec["pr"], int)                    # the record keeps GitHub's number
    seen = []
    monkeypatch.setattr(pr, "wait", lambda root, number, *a, **kw: seen.append(number) or (True, []))
    ok, _ = spec_pr.land(w.root, spec.find(w.root, SPEC_ID), background=True)
    assert ok and seen == ["41"]


def test_land_again_works_for_a_spec_its_own_ship_finished(w, monkeypatch):
    bg = Bg(monkeypatch)
    started(w.root, bg)
    bg.live.clear()
    _status(w.root, "done")
    assert run(w, "land", SPEC_ID) == 0
    assert w.waits[0][1]["mode"] is land_merge.REMOTE


def test_a_done_spec_without_a_land_record_is_still_refused(w, monkeypatch, capsys):
    Bg(monkeypatch)
    _status(w.root, "done")
    assert run(w, "land", SPEC_ID) == 1 and "not approved" in capsys.readouterr().err and w.waits == []


def test_a_finished_spec_does_not_stop_its_own_land(w, monkeypatch):
    bg = Bg(monkeypatch)
    started(w.root, bg)
    _status(w.root, "done")
    assert bg.m.unchanged(w.root, SPEC_ID) == (True, [])
