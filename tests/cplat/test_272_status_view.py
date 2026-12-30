"""Spec 272 acceptance tests: the view of `cplat dispatch status` (AC-272.1 to AC-272.7, AC-272.9 to AC-272.11).

Contract: design.md "The view (text)", "Waits-for reasons", "`status --json`". The world is the dispatcher world of spec 167
(`dispatch_world`: fake `gh`, fake headless, a real clone); one `start --once` is one cycle, and the view reads the last cycle's
record. The text is read as lines (the slot table as cells split on two or more spaces), the JSON parsed; the width seam of the
view is `dispatch_status_text.width()`. `--watch` is in `test_272_watch.py`.
"""
import datetime as dt
import json
import os
import re
from pathlib import Path

import pytest

import support_265 as s265
from dispatch_world import SLUG, world  # noqa: F401  (fixture)
from support_184 import Holders
from support_210 import fresh, put_limit
from support_262 import FIRST_HELD, FIRST_TEXT
from support_272 import (HHMM, age_all, cells, cycle, doc, issues, loop_running, one, queue, real_clock, section, status, table,
                         unit_gitdir, write_task_rows)

PAGE = Path(__file__).resolve().parents[2] / "docs" / "JSON-OUTPUTS.md"


def _running(world, mp, slots=3, n=2, **behave):
    """`n` fixes, `slots` slots, the loop shown as running, one cycle: min(n, slots) units run."""
    loop_running(mp)
    world.policy(slots=slots)
    issues(world, n)
    world.behave(mode="wait", **behave)
    cycle(world)


def _row(lines):
    _, rows, logs = table(lines)
    return one(rows), logs


def _width(mp, columns):
    try:
        import dispatch_status_text as text
    except ImportError:
        pytest.fail("the module dispatch_status_text (the status text, with the width() seam) does not exist yet")
    mp.setattr(text, "width", lambda: columns)


# ---------------- AC-272.1: the header ----------------

def test_the_header_lines_come_in_order_and_the_idle_line_names_the_pace_band_ac_272_1(world, monkeypatch):  # AC-272.1
    loop_running(monkeypatch)
    world.policy(slots=4, budget={"mode": "plan"})
    issues(world, 4)
    world.behave(mode="wait")
    cycle(world)
    lines = status(world)
    assert lines[0] == "dispatcher: running (pid 4321)"
    assert lines[1] == FIRST_TEXT
    assert lines[2] == "starts: allowed"
    assert lines[3].startswith("slots: 1 of 4")
    assert lines[4] == "idle: 3 of 4 slots free: pace band (at most 1 running)"


def test_with_no_free_slot_there_is_no_idle_line_ac_272_1(world, monkeypatch):  # AC-272.1
    _running(world, monkeypatch, slots=2, n=3)
    lines = status(world)
    assert [ln for ln in lines if ln.startswith("idle:")] == []
    assert "starts: allowed" in lines


@pytest.mark.parametrize("flag, tag, starts, idle", [([], "pause", "starts: paused", "paused"),
                                                     (["--drain"], "drain", "starts: draining", "draining")])
def test_a_pause_or_drain_is_in_the_first_line_the_starts_line_and_the_idle_reason_ac_272_1(world, monkeypatch, flag, tag, starts, idle):  # AC-272.1
    _running(world, monkeypatch, slots=3, n=2)
    assert world.run("pause", *flag).rc == 0
    lines = status(world)
    assert lines[0] == f"dispatcher: running (pid 4321)  [{tag}]"
    assert starts in lines
    assert "idle: 1 of 3 slots free: " + idle in lines
    assert lines.index(starts) < next(i for i, ln in enumerate(lines) if ln.startswith("slots:")) < lines.index("idle: 1 of 3 slots free: " + idle)


def test_a_start_hold_is_on_the_starts_line_and_names_the_idle_reason_ac_272_1(world, monkeypatch):  # AC-272.1
    loop_running(monkeypatch)
    world.policy(slots=4, budget={"mode": "plan"})
    issues(world, 2)
    fresh(world, five=83.0, week=10.0)
    text = world.plan()["starts"]["text"]
    assert text, "the fixture must hold the starts"
    cycle(world)
    lines = status(world)
    assert world.calls() == []
    assert f"starts: held: {text}" in lines
    assert "idle: 4 of 4 slots free: 5-hour stop" in lines
    assert [w for *_, w in queue(lines)] == ["5-hour stop", "5-hour stop"]


def test_a_usage_limit_is_the_start_hold_and_the_waits_for_reason_ac_272_1(world, monkeypatch):  # AC-272.1
    loop_running(monkeypatch)
    world.policy(slots=2, budget={"mode": "plan"})
    issues(world, 2)
    fresh(world, five=10.0, week=30.0)
    put_limit(world, until=world.now.replace(hour=15, minute=45))
    cycle(world)
    lines = status(world)
    assert "starts: held: usage limit until 15:45" in lines
    assert "idle: 2 of 2 slots free: usage limit until 15:45" in lines
    assert [w for *_, w in queue(lines)] == ["usage limit until 15:45"] * 2


def test_the_last_line_is_the_today_line_and_the_tokens_today_line_is_gone_ac_272_1(world, monkeypatch):  # AC-272.1
    _running(world, monkeypatch, slots=1, n=1)
    world.write_state(history=[{"unit": "issue-7.1", "item": "#7", "kind": "fix", "outcome": "done", "pr": "https://github.com/acme/shop-api/pull/70",
                                "tokens": 900, "reason": None, "started_at": "2026-11-10T09:00:00", "ended_at": "2026-11-10T10:00:00"}])
    lines = status(world)
    assert re.fullmatch(r"today \(2026-11-10\): delivered 1 · escalated 0 · tokens [\d,]+ of 20,000,000", lines[-1]), lines[-1]
    assert not [ln for ln in lines if ln.startswith("tokens today")]


# ---------------- AC-272.2: the slot table ----------------

def test_the_slot_table_has_one_row_per_unit_with_every_column_ac_272_2(world, monkeypatch):  # AC-272.2
    _running(world, monkeypatch, slots=3, n=2)
    write_task_rows(world, "issue-1", [("task:t1", "done"), ("task:t2", "open"), ("batch:t3,t4", "open")])
    url = f"https://github.com/{SLUG}/pull/9"
    unit, gd = world.unit_file("issue-1")
    (gd / "cplat-dispatch-unit.json").write_text(json.dumps({**unit, "pr": url}))
    head, rows, logs = table(status(world))
    assert head and logs == []
    assert [len(r) for r in rows] == [10, 10]
    first, second = rows
    assert first[:4] == ["1", "#1", "issue 1", "fix"] and first[4] in ("starting", "running")
    assert first[5] == "1/4" and first[9] == "#9"
    assert re.fullmatch(r"12:00", first[6]) and re.fullmatch(r"\?|\d{1,3}(,\d{3})*", first[7]) and re.fullmatch(HHMM, first[8])
    assert second[:4] == ["2", "#2", "issue 2", "fix"] and second[5] == "-" and second[9] == "-"


def test_a_remote_claim_is_a_row_and_its_line_stays_ac_272_2(world, monkeypatch):  # AC-272.2
    loop_running(monkeypatch)
    s265.fix_world(world, slots=2)
    claim = s265.claim(world)
    lines = status(world)
    row = one(table(lines)[1])
    assert row[:5] == ["remote", "#42", s265.TITLE, "fix", "claimed"] and row[5] == "-" and row[7] == "-" and row[9] == "-"
    assert re.fullmatch(HHMM, row[6])
    lease = re.fullmatch(rf"lease until ({HHMM})", row[8])
    assert lease, row
    assert f"  remote: {claim['claim_id']} #42 (lease until {lease.group(1)})" in lines
    remote = one(doc(world)["slots"]["remote"])
    assert remote["title"] == s265.TITLE and remote["tasks"] is None and remote["quiet_minutes"] is None


def test_on_a_narrow_terminal_only_the_name_is_shortened_ac_272_2(world, monkeypatch):  # AC-272.2
    loop_running(monkeypatch)
    world.policy(slots=1)
    name = "Fix the extremely long running parser crash on empty carts"
    world.issue(1, title=name, labels=["triaged", "bug"])
    world.behave(mode="wait")
    cycle(world)
    wide = one(table(status(world))[1])                     # not a terminal: nothing is shortened
    assert wide[2] == name
    _width(monkeypatch, 100)
    lines = status(world)
    row = one(table(lines)[1])
    assert row[2].endswith("…") and 12 <= len(row[2]) < len(name)
    assert row[:2] + row[3:] == wide[:2] + wide[3:]
    assert all(len(ln) <= 100 for ln in lines if re.match(r"1\s{2,}", ln))
    _width(monkeypatch, 20)
    tiny = one(table(status(world))[1])
    assert len(tiny[2]) == 12 and tiny[2].endswith("…") and tiny[:2] + tiny[3:] == wide[:2] + wide[3:]


# ---------------- AC-272.3: quiet units ----------------

def test_a_unit_without_activity_for_31_minutes_is_quiet_and_shows_its_log_ac_272_3(world, monkeypatch):  # AC-272.3
    loop_running(monkeypatch)
    real_clock(world)
    world.policy(slots=2)
    issues(world, 1)
    world.behave(mode="wait")
    cycle(world)
    age_all(world, 31)
    lines = status(world)
    row, logs = _row(lines)
    assert re.fullmatch(r"quiet 3[12] min", row[8]), row
    log = doc(world)["slots"]["units"][0]["log"]
    assert logs == [f"    log: {log}"]
    assert world.run("inbox", "--json").json()["items"] == [] and world.desktop == [] and world.posts == []      # no need, no notification
    age_all(world, 29)
    row, logs = _row(status(world))
    assert re.fullmatch(HHMM, row[8]) and logs == []
    assert doc(world)["slots"]["units"][0]["quiet_minutes"] is None


def test_a_recorded_wait_is_never_quiet_and_names_its_command_ac_272_3(world, monkeypatch):  # AC-272.3
    import waits
    loop_running(monkeypatch)
    real_clock(world)
    world.policy(slots=1)
    issues(world, 1)
    world.behave(mode="wait")
    cycle(world)
    marks = unit_gitdir(world, "issue-1") / waits.WAITS_DIR
    marks.mkdir(parents=True, exist_ok=True)
    (marks / f"{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(), "command": "cplat ship wait 12", "session": None,
                                                          "started_at": dt.datetime.now().isoformat(timespec="seconds")}))
    age_all(world, 40)
    row, logs = _row(status(world))
    assert row[8] == "waiting: cplat ship wait 12" and logs == []
    unit = one(doc(world)["slots"]["units"])
    assert unit["quiet_minutes"] is None and unit["wait"] == "cplat ship wait 12"


def test_a_paused_unit_is_never_quiet_ac_272_3(world, monkeypatch):  # AC-272.3
    loop_running(monkeypatch)
    real_clock(world)
    world.policy(slots=1)
    issues(world, 1)
    world.behave(mode="wait", honor_stop=True)
    cycle(world)
    world.run("pause")
    cycle(world)
    world.wait_ended("issue-1.1")
    cycle(world)
    age_all(world, 40)
    row, logs = _row(status(world))
    assert re.fullmatch(r"paused \(phase \S+, checkpoint \S{1,7}\)", row[4]), row
    assert not row[8].startswith("quiet") and logs == []
    assert doc(world)["slots"]["units"][0]["quiet_minutes"] is None


# ---------------- AC-272.4 / AC-272.5: the queue and its reasons ----------------

def test_before_any_cycle_the_queue_says_so_and_status_reads_no_github_ac_272_4(world, monkeypatch):  # AC-272.4
    loop_running(monkeypatch)
    world.policy(slots=1)
    issues(world, 3)
    before = len(world.gh_calls())
    lines = status(world)
    assert "queue: no cycle yet (cplat dispatch plan shows the candidates)" in lines
    assert len(world.gh_calls()) == before and world.claude_calls() == []
    assert doc(world)["waiting"] == []


def test_the_queue_lists_specs_and_fixes_in_the_order_of_the_cycle_with_a_pin_first_ac_272_4(world, monkeypatch):  # AC-272.4
    loop_running(monkeypatch)
    world.policy(slots=1)
    world.issue(1, title="plain", labels=["triaged"], created="2026-11-01T08:00:00Z")
    world.issue(2, title="p1", labels=["triaged", "p1"], created="2026-11-02T08:00:00Z")
    world.issue(3, title="bug", labels=["triaged", "bug"], created="2026-11-03T08:00:00Z")
    world.issue(4, title="p0", labels=["triaged", "p0"], created="2026-11-04T08:00:00Z")
    world.issue(5, title="old bug", labels=["triaged", "bug"], created="2026-10-31T08:00:00Z")
    world.behave(mode="wait")
    cycle(world)
    assert [c["unit"] for c in world.calls()] == ["issue-4.1"]
    assert world.run("prioritize", "#1").rc == 0
    cycle(world)
    before = len(world.gh_calls())
    lines = status(world)
    assert len(world.gh_calls()) == before                              # the view reads the record, not GitHub
    assert "queue (4):" in lines
    rows = queue(lines)
    assert [(p, i, k, n, w) for p, i, k, n, w in rows] == [
        ("1", "#1", "fix", "plain", "no free slot"), ("2", "#5", "fix", "old bug", "no free slot"),
        ("3", "#3", "fix", "bug", "no free slot"), ("4", "#2", "fix", "p1", "no free slot")]
    ready = [c["item"] for c in world.plan()["candidates"] if c["item"] in {r[1] for r in rows}]
    assert ready == [r[1] for r in rows]                                # `plan` lists the ready items in the same order


def test_specs_and_fixes_share_one_list_and_filler_only_items_come_after_all_regular_ones_ac_272_4(world, monkeypatch):  # AC-272.4
    loop_running(monkeypatch)
    world.policy(slots=1, sources=["issues", "specs"], budget={"mode": "plan"})
    world.issue(1, title="nice to have", labels=["triaged", "enhancement"], created="2026-10-01T08:00:00Z")
    world.issue(2, title="plain bug", labels=["triaged", "bug"], created="2026-11-02T08:00:00Z")
    world.issue(3, title="p0", labels=["triaged", "p0"], created="2026-11-03T08:00:00Z")
    world.spec(7, "regular-spec", priority="P1", plan="single")
    world.spec(8, "filler-spec", priority="P2", plan="single")
    world.behave(mode="wait")
    fresh(world, five=10.0, week=30.0, week_remaining=dt.timedelta(days=4))  # outside the filler window
    cycle(world)
    rows = queue(status(world))
    assert [r[0] for r in rows] == ["1", "2", "3", "4"]
    assert {r[2] for r in rows[:2]} == {"fix", "ship"}                  # a spec and a fix in one list
    assert "#2" in {r[1] for r in rows[:2]}
    assert [r[4] for r in rows[2:]] == ["filler only", "filler only"]   # filler-only items after every regular item
    assert {r[2] for r in rows[2:]} == {"fix", "ship"} and "#1" in {r[1] for r in rows[2:]}
    assert all(r[4] != "filler only" for r in rows[:2])


def test_a_blocked_item_waits_in_its_priority_place_with_its_reason_ac_272_5(world, monkeypatch):  # AC-272.5
    loop_running(monkeypatch)
    world.policy(slots=1)
    world.issue(1, title="plain", labels=["triaged"], created="2026-11-01T08:00:00Z")
    world.issue(2, title="bug", labels=["triaged", "bug"], created="2026-11-02T08:00:00Z")
    world.issue(3, title="needs one", labels=["triaged", "p0"], created="2026-11-03T08:00:00Z", body="blocked by #1")
    world.issue(4, title="p0", labels=["triaged", "p0"], created="2026-11-04T08:00:00Z")
    world.behave(mode="wait")
    cycle(world)
    assert [c["unit"] for c in world.calls()] == ["issue-4.1"]
    rows = queue(status(world))
    assert [(i, w) for _, i, _, _, w in rows] == [("#3", "blocked (#1 is open)"), ("#2", "no free slot"), ("#1", "no free slot")]


def test_a_second_ship_waits_for_the_ship_slot_ac_272_5(world, monkeypatch):  # AC-272.5
    loop_running(monkeypatch)
    world.policy(slots=2, sources=["specs"])
    world.spec(7, "price-alerts")
    world.spec(8, "second-feature")
    world.behave(mode="wait")
    cycle(world)
    row = one(queue(status(world)))
    assert row[2] == "ship" and re.search(r"spec[ -]0*8", row[1])
    assert re.fullmatch(r"ship slot busy \(spec[ -]0*7\)", row[4]), row


@pytest.mark.parametrize("flag, text", [([], "paused"), (["--drain"], "draining")])
def test_queued_items_wait_for_a_pause_or_a_drain_ac_272_5(world, monkeypatch, flag, text):  # AC-272.5
    _running(world, monkeypatch, slots=1, n=2)
    assert world.run("pause", *flag).rc == 0
    cycle(world)
    assert [(i, w) for _, i, _, _, w in queue(status(world))] == [("#2", text)]


# ---------------- AC-272.11: the first reading ----------------

def test_without_any_reading_one_unit_runs_and_the_others_wait_for_the_first_reading_ac_272_11(world, monkeypatch):  # AC-272.11
    loop_running(monkeypatch)
    world.policy(slots=4, budget={"mode": "plan"})
    issues(world, 3)
    world.behave(mode="wait")
    cycle(world)
    cycle(world)
    assert len(world.calls()) == 1                                      # never a second unit
    plan_out = world.run("plan").out
    assert FIRST_TEXT in plan_out.splitlines() and plan_out.count(f"held: {FIRST_HELD}") == 2
    lines = status(world)
    assert FIRST_TEXT in lines
    assert [(i, w) for _, i, _, _, w in queue(lines)] == [("#2", "first reading"), ("#3", "first reading")]
    assert "idle: 3 of 4 slots free: pace band (at most 1 running)" in lines
    waiting = doc(world)["waiting"]
    assert [w["waits_for"]["reason"] for w in waiting] == ["first-reading"] * 2


def test_the_first_reading_ends_the_single_unit_limit_ac_272_11(world, monkeypatch):  # AC-272.11
    loop_running(monkeypatch)
    world.policy(slots=4, budget={"mode": "plan"})
    issues(world, 3)
    world.behave(mode="wait")
    cycle(world)
    fresh(world, five=10.0, week=30.0)
    cycle(world)
    assert len(world.calls()) == 3                                      # paced by the reading as in AC-210.6: units start up to the slots
    lines = status(world)
    assert FIRST_TEXT not in lines
    assert "starts: allowed" in lines and "idle: 1 of 4 slots free: nothing ready" in lines


# ---------------- AC-272.6: how many queue lines ----------------

def test_the_queue_shows_ten_lines_and_the_rest_with_all_ac_272_6(world, monkeypatch):  # AC-272.6
    _running(world, monkeypatch, slots=1, n=15)
    lines = status(world)
    assert "queue (14):" in lines
    assert [p for p, *_ in queue(lines)] == [str(i) for i in range(1, 11)]
    assert "  +4 more (cplat dispatch status --all)" in lines
    every = status(world, "--all")
    assert [p for p, *_ in queue(every)] == [str(i) for i in range(1, 15)]
    assert not [ln for ln in every if "more (" in ln]
    assert len(doc(world)["waiting"]) == 14 and len(doc(world, "--all")["waiting"]) == 14


def test_ten_queued_items_have_no_more_line_ac_272_6(world, monkeypatch):  # AC-272.6
    _running(world, monkeypatch, slots=1, n=11)
    lines = status(world)
    assert "queue (10):" in lines and len(queue(lines)) == 10
    assert not [ln for ln in lines if "more (" in ln]


# ---------------- AC-272.7: needs you and held ----------------

def test_needs_you_says_nothing_when_nothing_needs_a_person_ac_272_7(world, monkeypatch):  # AC-272.7
    _running(world, monkeypatch, slots=1, n=1)
    lines = status(world)
    assert "needs you: nothing" in lines and "held (0):" in lines
    assert doc(world)["needs_you"] == []


def test_needs_you_and_held_are_listed_apart_ac_272_7(world, monkeypatch):  # AC-272.7
    loop_running(monkeypatch)
    world.commit(".platform-settings.yml", "shape: platform\n", "settings")
    world.policy(slots=1, sources=["issues"])
    issues(world, 4)
    world.behave(mode="wait")
    world.behave("issue-2.1", mode="now", then="escalate", reason="escalated: which API do we use?")
    assert world.run("hold", "#1", "--reason", "worker lost twice").rc == 0
    assert world.run("skip", "#4", "--reason", "waiting for infra").rc == 0
    cycle(world)
    world.wait_ended("issue-2.1")
    for _ in range(3):
        cycle(world)
    lines = status(world)
    need_lines = section(lines, "needs you (")
    assert f"needs you ({len(need_lines)}):" in lines and need_lines
    hold = [ln for ln in need_lines if re.match(r"  #1  hold  since \d\d:\d\d  worker lost twice  → cplat dispatch hold ", ln)]
    answer = [ln for ln in need_lines if re.match(r"  #2  answer  since \d\d:\d\d  .+  → cplat dispatch answer ", ln)]
    assert len(hold) == 1 and len(answer) == 1, need_lines
    held = section(lines, "held (")
    assert f"held ({len(held)}):" in lines
    assert [ln for ln in held if re.fullmatch(r"  #1  .*  held: worker lost twice", ln)]      # a caller hold is in both
    assert [ln for ln in held if re.fullmatch(r"  #4  .*  held: skipped \(waiting for infra\)", ln)]
    assert not [ln for ln in held if ln.startswith("  #2  ")]                                  # needs-decision is only under needs you
    kinds = {n["kind"] for n in doc(world)["needs_you"]}
    assert {"hold", "answer"} <= kinds
    for n in doc(world)["needs_you"]:
        assert {"item", "kind", "since", "reason", "command"} <= set(n)


# ---------------- AC-272.9: status --json ----------------

def test_status_json_keeps_its_fields_and_adds_the_new_ones_ac_272_9(world, monkeypatch):  # AC-272.9
    _running(world, monkeypatch, slots=2, n=3)
    d = doc(world)
    assert d["schema"] == 1 and {"paused", "slots", "queue", "held", "tokens", "loop", "last_cycle", "plan"} <= set(d)
    assert [(q["item"], q["kind"], q["mode"]) for q in d["queue"]] == [("#3", "fix", "single")]
    assert d["starts"]["allowed"] is True and d["starts"]["text"] is None
    assert d["idle"] is None
    w = one(d["waiting"])
    assert (w["position"], w["item"], w["kind"], w["title"]) == (1, "#3", "fix", "issue 3")
    assert w["waits_for"] == {"group": "slots", "reason": "no-free-slot", "text": "no free slot"}
    assert d["today"] == {"delivered": 0, "escalated": 0} and d["needs_you"] == []
    for u in d["slots"]["units"]:
        assert u["title"] in ("issue 1", "issue 2") and u["tasks"] is None and u["quiet_minutes"] is None
        assert re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d", u["last_activity"])
    assert doc(world, "--all") == d or doc(world, "--all")["waiting"] == d["waiting"]


def test_status_json_idle_is_set_with_a_free_slot_ac_272_9(world, monkeypatch):  # AC-272.9
    _running(world, monkeypatch, slots=3, n=2)
    assert doc(world)["idle"] == {"free": 1, "total": 3, "reason": "nothing-ready", "text": "nothing ready"}
    assert "idle: 1 of 3 slots free: nothing ready" in status(world)


def test_the_public_page_lists_the_added_status_fields_ac_272_9(world):  # AC-272.9
    text = PAGE.read_text()
    start = text.index("## `cplat dispatch status --json`")
    page = text[start:text.index("\n## ", start + 1)]
    for field in ("starts", "starts.allowed", "starts.text", "idle", "idle.free", "idle.total", "idle.reason", "idle.text", "waiting",
                  "waiting[].position", "waiting[].item", "waiting[].kind", "waiting[].title", "waiting[].waits_for",
                  "waiting[].waits_for.group", "waiting[].waits_for.reason", "waiting[].waits_for.text", "needs_you", "needs_you[].item",
                  "needs_you[].kind", "needs_you[].since", "needs_you[].reason", "needs_you[].command", "today", "today.delivered",
                  "today.escalated", "slots.units[].title", "slots.units[].tasks", "slots.units[].tasks.done", "slots.units[].tasks.total",
                  "slots.units[].last_activity", "slots.units[].quiet_minutes", "slots.remote[].title"):
        assert f"`{field}`" in page, field


# ---------------- AC-272.10: what status and its neighbours still print (guard) ----------------

@pytest.fixture()
def holders(tmp_path):
    h = Holders(tmp_path)
    yield h
    h.close()


def test_the_release_hold_stays_the_second_line_ac_272_10(world, monkeypatch):  # AC-272.10
    import release_hold
    loop_running(monkeypatch)
    world.policy(slots=1)
    release_hold.claim(SLUG, "6.1.0")
    lines = status(world)
    assert lines[0].startswith("dispatcher: ") and lines[1].startswith("release hold: 6.1.0 since ")


def test_a_manual_run_and_a_remote_claim_keep_their_lines_ac_272_10(world, monkeypatch, holders):  # AC-272.10
    loop_running(monkeypatch)
    s265.fix_world(world, slots=3)
    claim = s265.claim(world)
    holders.start(world.repo, "/component:ship 182")
    lines = status(world)
    assert [ln for ln in lines if re.fullmatch(r"  held by /component:ship 182 \(manual\)  pid \d+  since \d{4}-\d\d-\d\d \d\d:\d\d  .+", ln)]
    assert [ln for ln in lines if re.fullmatch(rf"  remote: {claim['claim_id']} #42 \(lease until {HHMM}\)", ln)]


def test_the_status_tail_keeps_the_escalated_and_last_cycle_lines_ac_272_10(world, monkeypatch):  # AC-272.10
    _running(world, monkeypatch, slots=1, n=1)
    lines = status(world)
    assert "escalated today (0):" in lines
    assert [ln for ln in lines if re.fullmatch(r"last cycle: \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", ln)]


def test_plan_inbox_and_needs_print_what_they_printed_ac_272_10(world, monkeypatch):  # AC-272.10
    _running(world, monkeypatch, slots=1, n=2)
    out = world.run("plan").out.splitlines()
    assert any(ln.startswith("candidates (") for ln in out) and any(ln.startswith("tokens today: ") for ln in out)
    assert not [ln for ln in out if ln.startswith(("queue", "needs you", "today ("))]
    p = world.plan()
    assert {"candidates", "slots", "starts", "plan", "tokens", "policy"} <= set(p)
    assert "items" in world.run("inbox", "--json").json()
    r = world.needs("--json", "--repo-dir", str(world.repo))
    assert r.rc == 0 and "items" in r.json()
