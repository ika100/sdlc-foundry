"""#1350: after "Later" on a stopped ship run, `cplat next` showed Build done and offered "Release now" although CI was red and
nothing was merged. A stopped run put off with Later is still an unfinished build: the release item is held back, the bar
stays at Build and no question offers the release.

Seams: the pure `nextstate.groups`, `nextscreen.render` and `nextquestions.build` on a hand-made state."""
import needs
import nextquestions
import nextscreen
import nextstate

SLUG = "acme/shared-utils"
STOP = "escalation:acme/shared-utils:spec-3"


def stop(n: str = STOP, kind: str = "escalation") -> dict:
    return {"id": n, "kind": kind, "stage": "Build", "since": "2026-12-09T09:00:00Z", "reason": "CI is red",
            "command": "/component:ship 3", "object": needs._obj("spec", SLUG, spec="003-x"), "cwd_repo": SLUG,
            "consequence": None, "way_back": None}


def release() -> dict:
    return {"id": f"release:{SLUG}:first", "kind": "release", "stage": "Release", "since": "2026-12-09T08:00:00Z",
            "reason": "5 changes since the start", "command": "/component:release", "cwd_repo": SLUG,
            "object": needs._obj("release", SLUG, version=None), "way_back": None,
            "consequence": {"changes": ["a"] * 5, "since_tag": None, "sections": {"Fixed": [], "Added": [], "Changed": ["a"] * 5}}}


def state_with(items: list[dict]) -> dict:
    for i in items:
        i["group"] = nextstate.GROUP_OF[i["kind"]]
        i["what"] = nextstate.what(i)
    return {"repo": SLUG, "shape": "library-java", "system": None, "items": items, "running": [], "slots": None, "parked": 0,
            "channels": None, "estimates": {}, "abandoned": False, "build": None, "unavailable": []}


def options(state: dict, later) -> set[str]:
    questions, _page = nextquestions.build(state, shown_at="2026-12-09T10:00:00Z", later=later)
    return {o["id"] for q in questions for o in q["options"]}


def test_a_stopped_run_put_off_holds_the_release_back():
    state = state_with([stop(), release()])
    group, shown, also, put_off = nextstate.groups(state, [STOP])
    assert group is None and shown == [] and also == {} and put_off == 1
    assert [i["kind"] for i in nextstate.held(state, [STOP])] == ["release"]
    assert "release-now" not in options(state, [STOP])


def test_the_bar_stays_at_build_and_the_screen_says_why():
    doc = nextscreen.render(state_with([stop(), release()]), later=[STOP])
    states = {s["name"]: s["state"] for s in doc["bar"]["steps"]}
    assert states["Build"] == "here" and states["Release"] == "todo"
    assert "Release now" not in doc["screen"]
    assert "release waits" in " ".join(doc["screen"].split()).lower()


def test_two_stops_put_off_still_hold_it_and_one_left_is_shown_first():
    second = STOP + "b"
    state = state_with([stop(), stop(second), release()])
    assert nextstate.groups(state, [STOP, second])[0] is None
    group, shown, _also, _n = nextstate.groups(state, [STOP])
    assert group == "stopped" and [i["id"] for i in shown] == [second]


def test_without_a_stop_the_release_is_offered_as_before():
    state = state_with([release()])
    assert nextstate.groups(state)[0] == "release" and nextstate.held(state) == []
    assert "release-now" in options(state, [])


def test_a_token_renewal_put_off_does_not_hold_the_release():
    token = {**stop("token:acme/shared-utils:GH_PAT", "token"), "object": needs._obj("repo", SLUG)}
    token["object"]["secret"] = "GH_PAT"
    state = state_with([token, release()])
    assert nextstate.groups(state, [token["id"]])[0] == "release"
