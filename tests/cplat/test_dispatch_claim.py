"""Unit tests of `dispatch_claim.claim` (spec 265 t16), called in-process in the world of spec 167 (the verb is wired by t17)."""
import datetime as dt
import re

import pytest

import support_265 as s
from core import PlatformError
from dispatch_world import world  # noqa: F401  (fixture)


def call(world, lease=360, admit=None):
    import dispatch_claim
    world._patch_clock()
    world.mp.chdir(world.repo)
    return dispatch_claim.claim(world.repo, lease, admit)


def test_a_fix_claim_has_the_fields_of_the_document(world):
    s.fix_world(world, budget={"tokens_per_day": 20_000_000, "per_unit": {"minutes": 90}}, guard={"loop_calls": 7, "loop_minutes": 3})
    doc = call(world)
    assert re.fullmatch(r"issue-42\.1-[0-9a-f]{8}", doc["claim_id"])
    assert (doc["item"], doc["kind"], doc["branch"], doc["base"], doc["approve"]) == ("#42", "fix", "fix/issue-42", "main", None)
    assert doc["budget"] == {"minutes": 90} and doc["loop_guard"] == {"calls": 7, "minutes": 3}
    assert (doc["resume"], doc["resume_commit"], doc["admission_value"]) == (False, None, None)
    assert dt.datetime.fromisoformat(doc["lease_expires_at"]).replace(tzinfo=None) == world.now + dt.timedelta(minutes=360)
    assert doc["issue"] == {"number": 42, "title": s.TITLE, "body": s.BODY, "sha256": s.sha(s.TITLE, s.BODY)}
    assert doc["task"].startswith("/component:fix Issue #42.") and "/component:fix #42" not in doc["task"]


def test_nothing_ready_is_a_null_claim(world):
    world.policy(slots=2)
    assert call(world) == {"schema": 1, "claim": None, "reason": "no ready item"}


def test_a_second_claim_finds_the_item_held(world):
    s.fix_world(world)
    call(world)
    assert call(world)["reason"] == "no ready item"


def test_a_declined_item_is_named(world):
    s.fix_world(world, 1)
    doc = call(world, admit=s.install_admit(world, default={"admit": False, "reason": "no"}))
    assert doc == {"schema": 1, "claim": None, "reason": "declined by admission: #1"}


def test_a_broken_admission_step_stops_the_command(world):
    s.fix_world(world)
    with pytest.raises(PlatformError, match="admission step failed for #42"):
        call(world, admit=s.install_admit(world, default={"exit": 3}))
    assert world.gh_writes() == []


def test_the_text_of_the_admission_step_is_frozen(world):
    s.fix_world(world)
    doc = call(world, admit=s.install_admit(world, default={"admit": True, "value": "v", "issue": {"title": "t", "body": "frozen body"}}))
    assert doc["admission_value"] == "v" and doc["issue"]["sha256"] == s.sha("t", "frozen body")
    assert "frozen body" in doc["task"] and s.BODY.splitlines()[0] not in doc["task"]


def test_a_ship_claim_has_no_issue(world):
    s.ship_world(world)
    doc = call(world)
    assert (doc["kind"], doc["spec"], doc["base"], doc["issue"]) == ("ship", "007-price-alerts", "main", None)
    assert doc["task"] == "/component:ship 007-price-alerts"
