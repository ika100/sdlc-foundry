"""Spec 252 acceptance tests: `cplat next` shows a follow-up PR that did not merge as one stopped item with a retry (AC-252.4).

Seams: the pure `nextstate.groups` / `deferred_stops`, `nextquestions.build` and `nextscreen.render` on a hand-made state (as
test_next_deferred_stop_1350 does), and `nextstate.collect` with every other source stubbed and `sysrelease_waiter.next_items` replaced.
"""
import needs
import nextquestions
import nextscreen
import nextstate
import pytest

from support237 import mod

SLUG = "acme/shop-api"
URL = "https://github.com/acme/shop-api/pull/6"
ID = f"follow-up:{SLUG}:v0.4.0"


def follow_up(reason="not merged: RED: ci failed on lint") -> dict:
    return {"id": ID, "kind": "follow-up", "stage": "Release", "group": "stopped",
            "object": needs._obj("pr", SLUG, component="shop-api", version="v0.4.0", url=URL),
            "since": "2026-12-12T09:32:25", "what": f"release follow-up {URL}", "reason": reason,
            "command": f"cplat pr wait {URL} --merge -R {SLUG}", "cwd_repo": SLUG, "consequence": None, "way_back": None}


def release() -> dict:
    return {"id": f"release:{SLUG}:first", "kind": "release", "stage": "Release", "since": "2026-12-12T08:00:00Z",
            "reason": "5 changes since the start", "command": "/component:release", "cwd_repo": SLUG,
            "object": needs._obj("release", SLUG, version=None), "way_back": None, "group": "release",
            "what": "release", "consequence": {"changes": ["a"] * 5, "since_tag": None, "sections": {"Fixed": [], "Added": [], "Changed": ["a"] * 5}}}


def state(items) -> dict:
    for i in items:
        i["group"] = nextstate.GROUP_OF.get(i["kind"], "release")      # as `nextstate.collect` assigns it
    return {"repo": SLUG, "shape": "service-python", "system": None, "items": items, "running": [], "slots": None, "parked": 0,
            "channels": None, "estimates": {}, "abandoned": False, "build": None, "unavailable": []}


def questions(st, later=()):
    qs, _page = nextquestions.build(st, shown_at="2026-12-12T10:00:00Z", later=list(later))
    return qs


def test_the_follow_up_kind_is_a_stopped_kind_ac_252_4():  # AC-252.4
    assert nextstate.GROUP_OF.get("follow-up") == "stopped"
    assert "follow-up" in nextstate.KINDS
    assert nextstate.KINDS.index("follow-up") == nextstate.KINDS.index("deploy") + 1


def test_a_follow_up_that_did_not_merge_is_the_one_stopped_group_ac_252_4():  # AC-252.4
    group, shown, _also, _n = nextstate.groups(state([follow_up()]))
    assert group == "stopped" and [i["id"] for i in shown] == [ID]


def test_its_question_asks_to_try_again_with_the_pr_wait_command_ac_252_4():  # AC-252.4
    qs = [q for q in questions(state([follow_up()])) if q["id"] == ID]
    assert len(qs) == 1
    q = qs[0]
    assert q["header"] == "Follow-up"
    assert q["question"] == f"release follow-up {URL} not merged: RED: ci failed on lint. Try again?"
    first = q["options"][0]
    assert first["id"] == "try-again" and first["steps"] == [f"cplat pr wait {URL} --merge -R {SLUG}"]
    assert first["recommended"] is True
    assert [o["id"] for o in q["options"]][-1] == "later"
    assert "show-details" in [o["id"] for o in q["options"]]


def test_its_action_is_the_merge_of_the_follow_up_pr_ac_252_4():  # AC-252.4
    assert nextquestions.actions(follow_up()) == [{"what": "merge", "target": f"follow-up PR {URL}", "undo": None}]


def test_the_screen_shows_the_follow_up_and_what_happened_ac_252_4():  # AC-252.4
    doc = nextscreen.render(state([follow_up()]))
    text = " ".join(doc["screen"].split())
    assert f"release follow-up {URL}" in text
    assert "not merged: RED: ci failed on lint" in text


def test_a_second_kind_of_stop_names_the_follow_up_in_its_also_line_ac_252_4():  # AC-252.4
    second = {**follow_up(), "id": f"follow-up:{SLUG}:v0.3.0", "since": "2026-12-12T09:00:00"}
    other = {"id": "escalation:acme/shop-api:spec-3", "kind": "escalation", "stage": "Build", "group": "stopped", "since": "2026-12-12T08:00:00Z",
             "reason": "CI is red", "command": "/component:ship 3", "object": needs._obj("spec", SLUG, spec="003-x"), "cwd_repo": SLUG,
             "consequence": None, "way_back": None, "what": "spec 3"}
    doc = nextscreen.render(state([other, second]))
    assert "release follow-up not merged" in " ".join(doc["screen"].split())


def test_putting_the_follow_up_off_holds_no_release_back_ac_252_4():  # AC-252.4
    st = state([follow_up(), release()])
    assert nextstate.GROUP_OF.get("follow-up") == "stopped"       # a stopped item that Later leaves out of the held ones
    assert nextstate.deferred_stops(st, [ID]) == []
    assert nextstate.held(st, [ID]) == []
    assert nextstate.groups(st, [ID])[0] == "release"


@pytest.fixture()
def stubbed(monkeypatch, tmp_path):
    """`nextstate.collect` with every source but the follow-up one answering nothing."""
    import dispatch_state
    import nextbuild
    import notify_config
    import runlist
    import shapecmd
    import spec as specmod
    import tokens
    monkeypatch.setattr(dispatch_state, "slug_of", lambda repo: SLUG)
    monkeypatch.setattr(shapecmd, "resolve", lambda repo: "service-python")
    monkeypatch.setattr(specmod, "scan", lambda repo: ([], []))
    monkeypatch.setattr(runlist, "collect", lambda *a, **k: {"runs": []})
    monkeypatch.setattr(needs, "collect_repo", lambda repo: {"system": "shop-api", "items": [], "unavailable": []})
    monkeypatch.setattr(needs, "collect", lambda repo: {"system": "shop-api", "items": [], "unavailable": []})
    monkeypatch.setattr(tokens, "holder", lambda repo: (None, None))
    monkeypatch.setattr(notify_config, "load", lambda: None)
    monkeypatch.setattr(nextstate, "_release_items", lambda *a, **k: [])
    monkeypatch.setattr(nextstate, "_ship_items", lambda *a, **k: [])
    monkeypatch.setattr(nextstate, "_tag_roadmap", lambda *a, **k: None)
    monkeypatch.setattr(nextbuild, "collect", lambda *a, **k: None)
    monkeypatch.setattr(nextstate, "_notified", lambda *a, **k: None)
    monkeypatch.setattr(nextstate, "_estimates", lambda *a, **k: {})
    return tmp_path


def test_collect_reads_the_follow_up_items_of_the_repo_ac_252_4(stubbed, monkeypatch):  # AC-252.4
    waiter = mod("sysrelease_waiter")
    asked = []
    monkeypatch.setattr(waiter, "next_items", lambda slug: asked.append(slug) or [follow_up()])
    st = nextstate.collect(stubbed)
    assert asked == [SLUG]
    assert [(i["id"], i["group"]) for i in st["items"] if i["kind"] == "follow-up"] == [(ID, "stopped")]


def test_collect_shows_nothing_when_no_follow_up_is_red_ac_252_4(stubbed, monkeypatch):  # AC-252.4
    waiter = mod("sysrelease_waiter")
    monkeypatch.setattr(waiter, "next_items", lambda slug: [])
    st = nextstate.collect(stubbed)
    assert [i for i in st["items"] if i["kind"] == "follow-up"] == []
