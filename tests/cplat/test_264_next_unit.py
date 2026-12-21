"""Spec 264 unit tests: `cplat next` shows a hand-made `hold` item (group, screen, question, waiting.entries)."""
import copy
import json

import nextcmd
import nextquestions
import nextscreen
import nextstate

REASON = "waiting for the vendor's \"held\" escalation fix"
SPEC = "042-some-slug"


def _hold(spec: str | None = SPEC, issue: int | None = None, reason: str = REASON) -> dict:
    key = f"spec-{spec.split('-')[0]}" if spec else f"issue-{issue}"
    obj = {"type": "spec" if spec else "issue", "repo": "acme/shop-api", "spec": spec, "run_id": None, "issue": issue,
           "component": None, "version": None, "pr": None, "url": None}
    item = {"id": f"hold:acme/shop-api:{key}:3f9c2a71b0de", "kind": "hold", "stage": "Build", "object": obj,
            "since": "2026-12-21T10:00:00Z", "reason": reason, "command": f"cplat dispatch hold {key} --clear",
            "cwd_repo": "acme/shop-api", "consequence": None, "way_back": None}
    return {**item, "group": nextstate.GROUP_OF["hold"], "what": nextstate.what(item, {SPEC: "Some slug"})}


def _state(items: list[dict]) -> dict:
    return {"repo": "acme/shop-api", "shape": "service-python", "items": items, "unavailable": [], "running": [],
            "build": None, "channels": []}


def _screen(state: dict) -> str:
    return nextscreen.render(state, actions=nextquestions.action_map(state))["screen"]


def test_a_hold_is_in_the_stopped_group_and_a_known_kind():
    assert nextstate.GROUP_OF["hold"] == "stopped"
    assert "hold" in nextstate.KINDS
    group, shown, also, _later = nextstate.groups(_state([_hold()]))
    assert group == "stopped" and [i["kind"] for i in shown] == ["hold"] and also == {}


def test_what_of_a_hold_is_the_spec_title_or_the_issue():
    assert nextstate.what(_hold()) == "spec 042"
    assert nextstate.what(_hold(), {SPEC: "Some slug"}) == "Some slug (spec 042)"
    assert nextstate.what(_hold(spec=None, issue=7)) == "issue #7"


def test_the_screen_names_the_item_and_the_reason_as_given():
    screen = _screen(_state([_hold()]))
    assert "1 item held and wait for you." in screen
    assert "  ! Some slug (spec 042)" in screen
    assert f"    Held: {REASON}" in screen       # not through plain(): "held" and "escalation" stay
    assert "stopped and wait" not in screen
    assert screen.rstrip().endswith("Your part: clear the hold once its reason is settled, or put it off.")


def test_holds_are_counted_apart_from_stopped_runs():
    stuck = {"id": "stuck:1", "kind": "stuck", "group": "stopped", "what": "A run", "reason": "no progress",
             "object": {}, "command": "x"}
    screen = _screen(_state([stuck, _hold(), _hold(spec=None, issue=7)]))
    assert "1 run stopped and wait for you." in screen
    assert "2 items held and wait for you." in screen
    assert "Your part: decide how the stopped run goes on." in screen


def test_the_question_offers_to_clear_the_hold():
    item = _hold()
    questions, _page = nextquestions.build(_state([item]), shown_at="2026-12-21T10:00:00Z")
    q = questions[0]
    assert q["header"] == "Held"
    assert q["question"] == f"Some slug (spec 042) is held: {REASON}. Clear the hold?"
    assert [o["label"] for o in q["options"]] == ["Clear the hold", "Later"]
    clear = q["options"][0]
    assert item["command"] in str(clear)
    acts = nextquestions.actions(item)
    assert acts == [{"what": "hold cleared", "target": item["what"],
                     "undo": f'cplat dispatch hold spec-042 --reason "{REASON}"'}]


def test_waiting_entries_follow_the_waiting_items(capsys):
    state = _state([_hold(), _hold(spec=None, issue=7)])
    nextcmd._print(nextcmd._next_parser().parse_args(["--json"]), state)
    doc = json.loads(capsys.readouterr().out)
    waiting = doc["waiting"]
    assert [e["id"] for e in waiting["entries"]] == waiting["items"]
    first = waiting["entries"][0]
    assert set(first) == {"id", "kind", "object", "reason", "command"}
    assert first["kind"] == "hold" and first["reason"] == REASON
    assert first["object"]["repo"] == "acme/shop-api"
    assert first["command"] == "cplat dispatch hold spec-042 --clear"


def test_a_state_without_holds_gives_the_same_screen_as_before():
    stuck = {"id": "stuck:1", "kind": "stuck", "group": "stopped", "what": "A run", "reason": "no progress",
             "object": {}, "command": "x"}
    state = _state([stuck])
    before = _screen(copy.deepcopy(state))
    assert "1 run stopped and wait for you." in before
    assert "held" not in before.replace("waiting", "")
    assert before.rstrip().endswith("Your part: decide how the stopped run goes on.")
