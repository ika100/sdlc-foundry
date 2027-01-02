"""Spec 300 acceptance tests: the dispatcher cycle writes the stops record `<base>/stops.json` (AC-300.1, AC-300.3, AC-300.4,
AC-300.7) and `status --json` carries the cause (design.md, Decisions and Data).

The world is the dispatcher world of spec 167 (`dispatch_world`); one `start --once` is one cycle.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dispatch_world import world  # noqa: F401  (fixture)
from support_272 import cycle, doc, issues, loop_running

PAGE = Path(__file__).resolve().parents[2] / "docs" / "JSON-OUTPUTS.md"


def stopped(world, monkeypatch, reason="escalated: which API do we use?"):
    """#2 escalates (cause decision), #1 and #4 are held or skipped by the caller: only #2 is a stop."""
    loop_running(monkeypatch)
    world.commit(".platform-settings.yml", "shape: platform\n", "settings")
    world.policy(slots=1, sources=["issues"])
    issues(world, 4)
    world.behave(mode="wait")
    world.behave("issue-2.1", mode="now", then="escalate", reason=reason)
    assert world.run("hold", "#1", "--reason", "worker lost twice").rc == 0
    assert world.run("skip", "#4", "--reason", "waiting for infra").rc == 0
    cycle(world)
    world.wait_ended("issue-2.1")
    for _ in range(3):
        cycle(world)


def record(world) -> dict:
    f = world.dispatch_dir() / "stops.json"
    assert f.is_file(), "the cycle wrote no stops.json"
    return json.loads(f.read_text())


def test_the_cycle_records_an_escalated_item_as_a_question_stop_ac_300_1(world, monkeypatch):  # AC-300.1
    stopped(world, monkeypatch)
    rec = record(world)
    assert rec["schema"] == 1 and rec["repo"] == "acme/shop-api"
    assert [s["key"] for s in rec["stops"]] == ["issue-2"]                     # the caller hold and the skip are no stops
    s = rec["stops"][0]
    assert s["cause"] == "decision" and s["technical"] is False and s["questions"] == []
    assert "which API do we use?" in s["reason"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", s["since"]) and s["id"] == f"issue-2@{s['since']}"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", rec["at"])


def test_the_record_keeps_the_raw_reason_up_to_4000_characters_ac_300_6(world, monkeypatch):  # AC-300.6
    stopped(world, monkeypatch, reason="escalated: " + "long " * 2000)
    [s] = record(world)["stops"]
    assert 300 < len(s["reason"]) <= 4000


def test_the_recorded_stop_is_open_for_the_reader_ac_300_2(world, monkeypatch):  # AC-300.2
    stopped(world, monkeypatch)
    import stops
    at = datetime.strptime(record(world)["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    now = at + timedelta(minutes=1)                                            # the world runs on a fake clock
    assert [s["key"] for s in stops.open_stops("acme/shop-api", now)] == ["issue-2"]


def test_the_cycle_records_no_stop_for_a_queue_with_none_ac_300_7(world, monkeypatch):  # AC-300.7
    loop_running(monkeypatch)
    world.policy(slots=2)
    issues(world, 2)
    world.behave(mode="wait")
    cycle(world)
    rec = record(world)
    assert rec["stops"] == []


def test_a_cycle_that_could_not_read_the_runs_keeps_the_old_record_ac_300_7(world, monkeypatch):  # AC-300.7
    stopped(world, monkeypatch)
    before = record(world)
    old = (datetime.now(timezone.utc) - timedelta(minutes=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    f = world.dispatch_dir() / "stops.json"
    f.write_text(json.dumps(dict(before, at=old)))
    import dispatch_notify
    real = dispatch_notify.inbox
    monkeypatch.setattr(dispatch_notify, "inbox", lambda repo: dict(real(repo), unavailable=["runs"]))
    cycle(world)
    assert json.loads(f.read_text())["at"] == old                            # not rewritten with an age it does not have


def test_status_json_needs_you_carries_the_cause_when_known_ac_300_1(world, monkeypatch):  # AC-300.1
    stopped(world, monkeypatch)
    needs = world.run("status", "--json").json()["needs_you"]
    rows = [n for n in needs if n["item"] == "#2"]
    assert rows and rows[0].get("cause") == "decision"
    holds = [n for n in needs if n["kind"] == "hold"]
    assert holds and all("cause" not in r for r in holds)                      # a row without a cause has no key


def test_the_json_outputs_page_lists_the_cause_field_ac_300_1():  # AC-300.1
    assert "needs_you[].cause" in PAGE.read_text()


def test_a_stuck_need_names_its_cause_outside_the_printed_text_ac_300_3():  # AC-300.3
    import dispatch_notify
    need = dispatch_notify.stuck_need("acme/shop-api", {"unit": "issue-5.2", "key": "issue-5", "ended_at": "2027-01-01T08:00:00Z"},
                                      cause="platform")
    assert need["consequence"].get("cause") == "platform" and "cause" not in need      # `needs.render` text stays as it is
