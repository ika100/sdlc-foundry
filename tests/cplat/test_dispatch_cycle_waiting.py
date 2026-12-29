"""Spec 272 unit tests: what `run_cycle` records in `last_cycle` (waiting, titles, needs; AC-272.4, .5, .7, .10, .11).

The dispatcher world of spec 167 runs the cycle (`cplat dispatch start --once`); the tests read `state.json`.
"""
import dispatch_notify
from dispatch_world import world  # noqa: F401  (fixture)
from support_210 import H, fresh, issues


def _cycle(world):
    r = world.run("start", "--once")
    assert r.rc == 0, r


def _waiting(world):
    return world.state()["last_cycle"]["waiting"]


def _reasons(world):
    return [(w["item"], w["waits_for"]["reason"]) for w in _waiting(world)]


def test_a_start_hold_is_the_reason_of_every_waiting_entry_ac_272_4(world):  # AC-272.4
    world.policy(slots=2)
    issues(world, 3)
    assert world.run("pause").rc == 0
    _cycle(world)
    assert _reasons(world) == [("#1", "paused"), ("#2", "paused"), ("#3", "paused")]
    assert [w["position"] for w in _waiting(world)] == [1, 2, 3]
    assert {w["waits_for"]["group"] for w in _waiting(world)} == {"line"}
    assert world.state()["last_cycle"]["titles"] == {"#1": "issue 1", "#2": "issue 2", "#3": "issue 3"}


def test_a_full_slot_set_gives_no_free_slot_ac_272_4(world):  # AC-272.4
    world.policy(slots=1)
    issues(world, 2)
    world.behave(mode="wait")
    _cycle(world)
    assert _reasons(world) == [("#2", "no-free-slot")]
    row = _waiting(world)[0]
    assert row["title"] == "issue 2" and row["kind"] == "fix" and row["waits_for"]["group"] == "slots"


def test_first_reading_one_fix_starts_and_two_wait_for_it_ac_272_11(world):  # AC-272.11
    world.policy(slots=2, budget={"mode": "plan"})
    issues(world, 3)
    world.behave(mode="wait")
    _cycle(world)
    assert len(world.calls()) == 1
    assert _reasons(world) == [("#2", "first-reading"), ("#3", "first-reading")]


def test_a_second_ship_candidate_waits_for_the_running_ship_unit_ac_272_5(world):  # AC-272.5
    world.policy(sources=["specs"], slots=3)
    world.spec(7, "price-alerts", plan="team")
    world.spec(8, "refunds", plan="single")
    _cycle(world)
    [(item, reason)] = _reasons(world)
    assert "008" in item and reason == "ship-busy"
    assert world.state()["last_cycle"]["waiting"][0]["waits_for"]["group"] == "slots"


def test_a_blocked_item_keeps_its_priority_place_ac_272_5(world):  # AC-272.5
    world.policy(slots=1)
    world.issue(9, labels=["bug"])                                  # open, not triaged: no candidate
    world.issue(1, body="blocked by #9", created="2026-11-01T08:00:00Z")
    world.issue(2, created="2026-11-02T08:00:00Z")
    world.issue(3, created="2026-11-03T08:00:00Z")
    world.behave(mode="wait")
    _cycle(world)
    assert _reasons(world) == [("#1", "blocked"), ("#3", "no-free-slot")]
    assert [w["waits_for"]["group"] for w in _waiting(world)] == ["other-work", "slots"]


def test_a_pinned_item_is_first_in_the_queue_ac_272_5(world):  # AC-272.5
    world.policy(slots=2)
    issues(world, 3)
    assert world.run("prioritize", "#3").rc == 0
    assert world.run("pause").rc == 0
    _cycle(world)
    assert [i for i, _ in _reasons(world)] == ["#3", "#1", "#2"]


def test_a_filler_only_item_is_last_in_the_queue_ac_272_5(world):  # AC-272.5
    world.policy(slots=1, sources=["issues"], budget={"mode": "plan"})
    world.issue(1, title="nice to have", labels=["triaged", "enhancement"])
    world.issue(2, title="a plain bug", labels=["triaged", "bug"], created="2026-11-02T08:00:00Z")
    world.issue(3, title="another bug", labels=["triaged", "bug"], created="2026-11-03T08:00:00Z")
    world.behave(mode="wait")
    fresh(world, five=10, week=30, week_remaining=4 * 24 * H)
    _cycle(world)
    assert _reasons(world) == [("#3", "no-free-slot"), ("#1", "filler-only")]


def test_the_plan_document_has_no_waiting_keys_ac_272_10(world):  # AC-272.10
    world.policy(slots=1)
    issues(world, 2)
    world.behave(mode="wait")
    _cycle(world)
    doc = world.plan()
    assert set(doc["candidates"][0]) == {"item", "key", "kind", "title", "verdict", "reason", "detail", "mode", "slot", "premise",
                                         "approve", "filler"}
    last = world.state()["last_cycle"]
    assert [q["item"] for q in last["queue"]] == ["#2"] and set(last["queue"][0]) == {"item", "kind", "mode"}


def _inbox(world, monkeypatch, items):
    monkeypatch.setattr(dispatch_notify, "inbox", lambda repo: {"items": items})
    monkeypatch.setattr(dispatch_notify, "notify_pass", lambda repo, slug, doc=None: None)


def test_the_inbox_needs_are_recorded_and_kept_when_the_inbox_raises_ac_272_7(world, monkeypatch):  # AC-272.7
    world.policy(slots=1)
    items = [{"kind": "approve", "object": {"spec": "009-cart", "issue": None}, "since": "2026-11-10T07:30:00Z", "reason": "draft",
              "command": "/spec:approve 9"},
             {"kind": "triage", "object": {"issue": 14}, "since": "2026-11-11T07:30:00Z", "reason": "not routed", "command": "/issue:triage 14"},
             {"kind": "budget", "object": {}, "since": "2026-11-12T07:30:00Z", "reason": "cap", "command": "cplat dispatch budget"}]
    _inbox(world, monkeypatch, items)
    _cycle(world)
    want = [{"item": "spec-009", "kind": "approve", "since": "2026-11-10T07:30:00Z", "reason": "draft", "command": "/spec:approve 9"},
            {"item": "#14", "kind": "triage", "since": "2026-11-11T07:30:00Z", "reason": "not routed", "command": "/issue:triage 14"},
            {"item": "-", "kind": "budget", "since": "2026-11-12T07:30:00Z", "reason": "cap", "command": "cplat dispatch budget"}]
    assert world.state()["last_cycle"]["needs"] == want

    def boom(repo):
        raise RuntimeError("github down")

    monkeypatch.setattr(dispatch_notify, "inbox", boom)
    _cycle(world)
    assert world.state()["last_cycle"]["needs"] == want
