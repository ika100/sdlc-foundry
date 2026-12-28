"""Spec 254 acceptance tests: `cplat next` shows a spec PR that did not land as one stopped item whose choice lands it in the foreground
and resumes the ship (AC-254.7).

Seams as in test_252_next: the pure `nextstate.groups` / `deferred_stops`, `nextquestions.build` and `nextscreen.render` on a hand-made
state, and `nextstate.collect` with every other source stubbed and `spec_land_bg.next_items` replaced.
"""
import needs
import nextquestions
import nextscreen
import nextstate
import pytest

from support237 import mod
from test_252_next import stubbed, state  # noqa: F401  (fixture, helper)

SLUG = "acme/shop-api"
SPEC = "007-price-alerts"
URL = "https://github.com/acme/shop-api/pull/41"
ID = f"spec-land:{SLUG}:{SPEC}"


def spec_land(reason="did not land: RED: ci failed on lint") -> dict:
    return {"id": ID, "kind": "spec-land", "stage": "Spec", "group": "stopped",
            "object": needs._obj("spec", SLUG, spec=SPEC, url=URL), "since": "2026-12-15T09:32:25",
            "what": f"spec PR {URL}", "reason": reason, "command": f"cplat spec land {SPEC}", "resume": "/component:ship 7",
            "cwd_repo": SLUG, "consequence": None, "way_back": None}


def escalation() -> dict:
    return {"id": f"escalation:{SLUG}:{SPEC}", "kind": "escalation", "stage": "Build", "group": "stopped", "since": "2026-12-15T09:40:00Z",
            "reason": f"spec PR {URL} did not land: RED: ci failed on lint", "command": "/component:ship 7",
            "object": needs._obj("spec", SLUG, spec=SPEC), "cwd_repo": SLUG, "consequence": None, "way_back": None, "what": "spec 7"}


def questions(st):
    qs, _page = nextquestions.build(st, shown_at="2026-12-15T10:00:00Z", later=[])
    return qs


def test_the_spec_land_kind_is_a_stopped_kind_after_the_follow_up_ac_254_7():  # AC-254.7
    assert nextstate.GROUP_OF.get("spec-land") == "stopped"
    assert nextstate.KINDS.index("spec-land") == nextstate.KINDS.index("follow-up") + 1


def test_a_spec_pr_that_did_not_land_is_the_one_stopped_group_ac_254_7():  # AC-254.7
    group, shown, _also, _n = nextstate.groups(state([spec_land()]))
    assert group == "stopped" and [i["id"] for i in shown] == [ID]


def test_the_escalation_of_the_same_spec_is_dropped_so_one_item_shows_ac_254_7():  # AC-254.7
    group, shown, _also, _n = nextstate.groups(state([escalation(), spec_land()]))
    assert [i["id"] for i in shown] == [ID]
    other = {**escalation(), "id": f"escalation:{SLUG}:008-other", "object": needs._obj("spec", SLUG, spec="008-other")}
    _g, shown2, _a, _n = nextstate.groups(state([escalation(), other, spec_land()]))
    assert sorted(i["id"] for i in shown2 if i["kind"] == "escalation") == [other["id"]]


def test_its_question_offers_the_foreground_land_then_the_resume_ac_254_7():  # AC-254.7
    [q] = [q for q in questions(state([spec_land()])) if q["id"] == ID]
    assert q["header"] == "Spec PR"
    assert q["question"] == f"spec PR {URL} did not land: RED: ci failed on lint. Land it again and resume the ship?"
    first = q["options"][0]
    assert first["id"] == "land-again" and first["steps"] == [f"cplat spec land {SPEC}", "/component:ship 7"]
    assert [o["id"] for o in q["options"]][-1] == "later" and "show-details" in [o["id"] for o in q["options"]]


def test_its_action_is_the_merge_of_the_spec_pr_ac_254_7():  # AC-254.7
    assert nextquestions.actions(spec_land()) == [{"what": "merge", "target": f"spec PR {URL}", "undo": None}]


def test_the_screen_shows_the_spec_pr_and_what_happened_ac_254_7():  # AC-254.7
    text = " ".join(nextscreen.render(state([spec_land()]))["screen"].split())
    assert f"spec PR {URL}" in text and "did not land: RED: ci failed on lint" in text


def test_a_second_kind_of_stop_names_the_spec_pr_in_its_also_line_ac_254_7():  # AC-254.7
    other = {**escalation(), "id": "escalation:acme/shop-api:008-other", "object": needs._obj("spec", SLUG, spec="008-other")}
    text = " ".join(nextscreen.render(state([other, spec_land()]))["screen"].split())
    assert "spec PR not landed" in text


def test_putting_the_spec_pr_off_keeps_it_among_the_held_stops_ac_254_7():  # AC-254.7
    st = state([spec_land()])
    assert [i["id"] for i in nextstate.deferred_stops(st, [ID])] == [ID]


def test_collect_reads_the_spec_land_items_of_the_repo_ac_254_7(stubbed, monkeypatch):  # noqa: F811  # AC-254.7
    bg = mod("spec_land_bg")
    asked = []
    monkeypatch.setattr(bg, "next_items", lambda root, slug: asked.append((root, slug)) or [spec_land()])
    st = nextstate.collect(stubbed)
    assert asked == [(stubbed, SLUG)]
    assert [(i["id"], i["group"]) for i in st["items"] if i["kind"] == "spec-land"] == [(ID, "stopped")]


def test_collect_shows_nothing_when_no_land_failed_ac_254_7(stubbed, monkeypatch):  # noqa: F811  # AC-254.7
    bg = mod("spec_land_bg")
    monkeypatch.setattr(bg, "next_items", lambda root, slug: [])
    assert [i for i in nextstate.collect(stubbed)["items"] if i["kind"] == "spec-land"] == []
