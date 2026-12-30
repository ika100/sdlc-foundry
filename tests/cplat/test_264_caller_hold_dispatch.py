"""Spec 264 acceptance tests: a caller hold and the dispatcher (AC-264.2, and the `resume` and re-raise forms of AC-264.5).

The world is the dispatcher world of spec 167 (`dispatch_world`): a clone `acme/shop-api`, fake `gh`, a fake headless unit. A hold is
raised with `cplat dispatch hold`, the dispatcher is driven with `plan`, `status` and `start --once`, and the needs are read with
`cplat needs --json`. The repo declares `shape: platform`, as the platform repo does (the command works with or without a policy).
"""
import datetime as dt
import json
import re

import pytest
import yaml

from dispatch_world import SLUG, world  # noqa: F401  (fixture)

REASON = "worker lost twice"


@pytest.fixture(autouse=True)
def platform_repo(world):
    world.commit(".platform-settings.yml", "shape: platform\n", "settings")
    world.policy(slots=2, sources=["issues", "specs"])
    cfg = world.tmp / "config" / "sdlc-foundry" / "notify.yaml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(yaml.safe_dump({"events": {"hold": {"desktop": "instant", "github": "off", "slack": "off", "email": "off"}}}))


def hold(world, item, reason=REASON):
    r = world.run("hold", item, "--reason", reason)
    assert r.rc == 0, r
    return r


def holds(world):
    r = world.needs("--json", "--repo-dir", str(world.repo))
    assert r.rc == 0, r
    return [i for i in r.json()["items"] if i["kind"] == "hold"]


def issues(world, n=2):
    for i in range(1, n + 1):
        world.issue(i, title=f"issue {i}", labels=["triaged", "bug"], created=f"2026-11-0{i}T08:00:00Z")


# ---------------------------------------------------------------- AC-264.2


def test_plan_shows_the_item_as_held_with_the_callers_reason(world):  # AC-264.2
    issues(world)
    hold(world, "#1")
    doc = world.plan()
    c = world.cand(doc, "#1")
    assert (c["verdict"], c["reason"], c["detail"]) == ("held", "hold", REASON)
    assert world.cand(doc, "#2")["verdict"] != "held"
    text = world.run("plan").out
    assert f"held: {REASON}" in text


def test_a_spec_hold_is_shown_in_plan_as_held(world):  # AC-264.2
    sid = world.spec(7)
    hold(world, "spec-007")
    c = world.cand(world.plan(), "spec-007")
    assert (c["verdict"], c["reason"], c["detail"]) == ("held", "hold", REASON)
    assert sid.startswith("007")


def test_no_unit_starts_for_a_held_item_while_the_hold_stands(world):  # AC-264.2
    issues(world)
    world.behave(mode="now")
    hold(world, "#1")
    for _ in range(2):
        assert world.run("start", "--once").rc == 0
    started = {c["unit"].split(".")[0] for c in world.calls()}
    assert "issue-1" not in started and "issue-2" in started


def test_status_shows_the_held_item_with_the_reason_after_a_cycle(world):  # AC-264.2
    issues(world)
    world.behave(mode="wait")
    hold(world, "#1")
    assert world.run("start", "--once").rc == 0
    doc = world.run("status", "--json").json()
    [row] = [h for h in doc["held"] if h["item"] == "#1"]
    assert row["reason"] == "hold" and row["detail"] == REASON
    text = world.run("status").out
    assert re.search(rf"^  #1  .+  held: {re.escape(REASON)}$", text, re.M), text
    assert re.search(rf"^  #1  hold  since \d\d:\d\d  {re.escape(REASON)}  → cplat dispatch hold ", text, re.M), text


def test_a_unit_already_running_when_the_hold_is_raised_is_not_stopped(world):  # AC-264.2
    issues(world, 1)
    world.behave(mode="wait")
    assert world.run("start", "--once").rc == 0
    [call] = world.calls()
    assert world.alive(call["pid"])
    hold(world, "#1")
    assert world.run("start", "--once").rc == 0
    assert world.alive(call["pid"])
    assert [c["unit"] for c in world.calls()] == ["issue-1.1"]          # and nothing new started for it


def test_a_new_reason_replaces_the_old_one_in_plan_and_needs(world):  # AC-264.2
    issues(world)
    hold(world, "#1", "first reason")
    world.set_now(world.now + dt.timedelta(minutes=5))
    hold(world, "#1", "second reason")
    c = world.cand(world.plan(), "#1")
    assert c["detail"] == "second reason"
    assert [h["reason"] for h in holds(world)] == ["second reason"]


# ---------------------------------------------------------------- AC-264.5: resume


def test_resume_of_the_item_lifts_the_caller_hold_and_the_need(world):  # AC-264.5
    issues(world)
    hold(world, "#1")
    assert len(holds(world)) == 1
    r = world.run("resume", "#1")
    assert r.rc == 0, r
    assert holds(world) == []
    c = world.cand(world.plan(), "#1")
    assert c["verdict"] != "held"                                        # judged as before the hold


def test_the_next_cycle_judges_a_cleared_item_as_before_the_hold(world):  # AC-264.5
    issues(world)
    before = world.cand(world.plan(), "#1")
    hold(world, "#1")
    r = world.run("hold", "#1", "--clear")
    assert r.rc == 0, r
    after = world.cand(world.plan(), "#1")
    assert (after["verdict"], after["reason"], after["detail"]) == (before["verdict"], before["reason"], before["detail"])
    world.behave(mode="wait")
    world.run("start", "--once")
    assert "issue-1" in {c["unit"].split(".")[0] for c in world.calls()}


def test_clearing_by_resume_or_by_the_clear_form_sends_nothing(world):  # AC-264.5
    issues(world)
    hold(world, "#1")
    hold(world, "#2")
    assert len(world.desktop) == 2
    world.run("resume", "#1")
    world.run("hold", "#2", "--clear")
    world.run("start", "--once")
    assert len(world.desktop) == 2


def test_the_same_hold_after_a_resume_is_notified_again(world):  # AC-264.5
    issues(world)
    hold(world, "#1")
    world.run("resume", "#1")
    world.set_now(world.now + dt.timedelta(minutes=5))
    hold(world, "#1")
    assert len(world.desktop) == 2


def test_clearing_an_item_without_a_caller_hold_by_the_clear_form_changes_nothing(world):  # AC-264.5
    issues(world)
    before = world.state()
    r = world.run("hold", "#1", "--clear")
    assert r.rc == 0, r
    assert world.state().get("steering") == before.get("steering")
    assert json.loads(world.run("plan", "--json").out)["candidates"]
