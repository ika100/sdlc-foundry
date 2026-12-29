"""Spec 272 (t1): the waits-for table, the queue order and the idle reason of dispatch_waiting."""
from dataclasses import dataclass

import pytest

import dispatch_gate as dg
import dispatch_waiting as dw
from dispatch_backlog import Candidate
from dispatch_ready import Verdict


@dataclass
class FakeGate:
    why_not: str | None = None
    text: str | None = None
    max_running: int | None = None
    first_reading: bool = False
    new_reading: bool = False


@dataclass(eq=False)
class FakeEntry:
    v: Verdict
    mode: str | None = None
    filler: bool = False
    started: bool = False
    closed: bool = False
    scheduled: bool = False
    wait: dw.Wait | None = None


def _cand(kind, n, roadmap=None, labels=()):
    key = f"issue-{n}" if kind == "fix" else f"spec-{n:03d}"
    item = f"#{n}" if kind == "fix" else key
    return Candidate(key=key, item=item, kind=kind, title=f"Title {n}", labels=list(labels), created="2026-01-01T00:00:00Z",
                     text="", number=n if kind == "fix" else None, roadmap=roadmap)


def _entry(kind, n, *, reason=None, detail=None, **kw):
    v = Verdict(cand=_cand(kind, n), verdict="held" if reason else "ready", reason=reason, detail=detail)
    return FakeEntry(v=v, scheduled=reason is None and "scheduled" not in kw, **kw)


def _items(entries):
    return [e.v.item for e in entries]


# ---------------- the table ----------------

@pytest.mark.parametrize("why, text, reason, shown", [
    ("ahead of weekly pace", "ahead of weekly pace (90 % used)", "pace", "pace"),
    ("weekly target reached", "weekly target reached", "weekly-target", "weekly target"),
    ("plan window", "plan-window 83 % ≥ 80 %", "5-hour-stop", "5-hour stop"),
    (dg.DAILY, "x", "daily-budget", "daily budget"),
    (dg.MONTHLY, "x", "monthly-budget", "monthly budget"),
    (dg.UNKNOWN, "x", "usage-unknown", "usage unknown"),
    ("plan usage unknown", "x", "usage-unknown", "usage unknown"),
    (dg.PAUSED, "paused", "paused", "paused"),
    (dg.DRAIN, "draining", "draining", "draining"),
])
def test_line_rows(why, text, reason, shown):
    assert dw.line(why, text) == dw.Wait("line", reason, shown)


def test_usage_limit_keeps_gate_text():
    assert dw.line("usage limit", "usage limit until 14:30") == dw.Wait("line", "usage-limit", "usage limit until 14:30")


def test_as_dict():
    assert dw.Wait("slots", "no-free-slot", "no free slot").as_dict() == {
        "group": "slots", "reason": "no-free-slot", "text": "no free slot"}


def test_no_slot_first_reading_wins():
    g = FakeGate(first_reading=True, new_reading=True, max_running=1)
    assert dw.no_slot(g, 4, 3) == dw.Wait("line", "first-reading", "first reading")


def test_no_slot_new_reading():
    assert dw.no_slot(FakeGate(new_reading=True, max_running=1), 4, 3) == dw.Wait("line", "new-reading", "new reading")


def test_no_slot_pace_band():
    assert dw.no_slot(FakeGate(max_running=2), 4, 1) == dw.Wait("line", "pace-band", "pace band (at most 2 running)")


@pytest.mark.parametrize("gate, room", [(FakeGate(max_running=4), 1), (FakeGate(max_running=2), 0), (FakeGate(), 2)])
def test_no_slot_otherwise(gate, room):
    assert dw.no_slot(gate, 4, room) == dw.Wait("slots", "no-free-slot", "no free slot")


def test_ship_busy():
    assert dw.ship_busy("spec-007.1") == dw.Wait("slots", "ship-busy", "ship slot busy (spec-007.1)")


def test_held_rows():
    def verdict(reason, detail=None):
        return Verdict(cand=_cand("fix", 1), verdict="held", reason=reason, detail=detail)
    assert dw.held(verdict("blocked", "#1 is open")) == dw.Wait("other-work", "blocked", "blocked (#1 is open)")
    assert dw.held(verdict("overlaps", "u: a.py")) == dw.Wait("other-work", "overlaps", "overlaps (u: a.py)")
    assert dw.held(verdict("ship-slots", "2 of 2")) == dw.Wait("slots", "ship-slots", "ship_slots reached (2 of 2)")
    assert dw.held(verdict("filler only")) == dw.Wait("checks", "filler-only", "filler only")
    assert dw.held(verdict("duplicate", "PR #7")) is None
    assert dw.held(verdict("hold")) is None


def test_fallback():
    assert dw.fallback("fix") == dw.Wait("checks", "premise", "premise not yet checked")
    assert dw.fallback("ship") == dw.Wait("slots", "no-free-slot", "no free slot")


def test_queued():
    assert dw.queued(_entry("fix", 1))
    for reason in ("budget", "ship-busy", "ship-slots", "overlaps", "blocked", "filler only"):
        assert dw.queued(_entry("fix", 1, reason=reason))
    for reason in ("claimed", "duplicate", "skipped", "hold", "needs-decision"):
        assert not dw.queued(_entry("fix", 1, reason=reason))
    assert not dw.queued(_entry("fix", 1, started=True))
    assert not dw.queued(_entry("fix", 1, closed=True))


# ---------------- order ----------------

def test_queue_keeps_schedule_order_where_resort_would_swap():
    a, b = _entry("ship", 5), _entry("ship", 3)
    assert _items(dw.queue([a, b], ["spec-order"])) == ["spec-005", "spec-003"]


def test_queue_places_held_by_order_among_group():
    first, second = _entry("fix", 9), _entry("fix", 2)
    blocked = _entry("fix", 5, reason="blocked", detail="#1 is open")
    # order() puts 2, 5, 9: the blocked item keeps place 2, the scheduled ones refill the others in their given order
    assert _items(dw.queue([first, second, blocked], [])) == ["#9", "#5", "#2"]


def test_queue_pins_first():
    entries = [_entry("fix", 1), _entry("fix", 2), _entry("ship", 4, reason="overlaps", detail="u: a")]
    out = dw.queue(entries, [], ["spec-004"])
    assert _items(out)[0] == "spec-004"


def test_queue_filler_group_last():
    filler = _entry("fix", 1, filler=True)
    held_filler = _entry("fix", 2, reason="filler only")
    regular = _entry("fix", 9)
    blocked = _entry("fix", 8, reason="blocked", detail="#1 is open")
    out = dw.queue([filler, held_filler, regular, blocked], [])
    assert _items(out) == ["#8", "#9", "#1", "#2"]


def test_queue_drops_not_queued():
    out = dw.queue([_entry("fix", 1, reason="duplicate"), _entry("fix", 2, started=True), _entry("fix", 3)], [])
    assert _items(out) == ["#3"]


# ---------------- doc ----------------

def test_doc_with_and_without_roadmap():
    e = _entry("fix", 14, wait=dw.Wait("line", "pace-band", "pace band (at most 1 running)"), mode="single")
    row = dw.doc(e, 3)
    assert row["position"] == 3 and row["item"] == "#14" and row["key"] == "issue-14" and row["kind"] == "fix"
    assert row["title"] == "Title 14" and row["mode"] == "single"
    assert row["waits_for"] == {"group": "line", "reason": "pace-band", "text": "pace band (at most 1 running)"}
    assert "roadmap" not in row
    e.v.cand.roadmap = {"section": "now", "item": "build-now"}
    assert dw.doc(e, 1)["roadmap"] == "now (build-now)"


# ---------------- idle ----------------

def _w(reason, text=None):
    return {"waits_for": {"group": "x", "reason": reason, "text": text or reason}}


def test_idle_none_without_free_slot():
    assert dw.idle(0, 4, None, FakeGate(), []) is None


def test_idle_order():
    pause = dw.idle(3, 4, "pause", FakeGate(why_not=dg.PAUSED, text="paused"), [])
    assert (pause["reason"], pause["text"]) == ("paused", "paused")
    assert dw.idle(3, 4, "drain", FakeGate(), [])["text"] == "draining"
    hold = dw.idle(3, 4, None, FakeGate(why_not="plan window", text="plan-window 83 % ≥ 80 %", max_running=1), [])
    assert (hold["reason"], hold["text"]) == ("start-hold", "5-hour stop")
    band = dw.idle(3, 4, None, FakeGate(max_running=1), [_w("ship-slots")])
    assert (band["reason"], band["text"]) == ("pace-band", "pace band (at most 1 running)")
    assert band["free"] == 3 and band["total"] == 4


def test_idle_pace_band_beats_first_reading():
    got = dw.idle(3, 4, None, FakeGate(max_running=1, first_reading=True), [])
    assert got["reason"] == "pace-band"


def test_idle_first_reading_without_band():
    got = dw.idle(3, 4, None, FakeGate(first_reading=True), [])
    assert (got["reason"], got["text"]) == ("first-reading", dg.FIRST_READING_TEXT)


def test_idle_ship_slots_overlaps_nothing_ready():
    got = dw.idle(1, 4, None, FakeGate(), [_w("overlaps"), _w("ship-slots", "ship_slots reached (1 of 1)")])
    assert (got["reason"], got["text"]) == ("ship-slots", "ship_slots reached (1 of 1)")
    got = dw.idle(1, 4, None, FakeGate(), [_w("overlaps"), _w("overlaps")])
    assert (got["reason"], got["text"]) == ("overlaps", "every ready item overlaps running work")
    assert dw.idle(1, 4, None, FakeGate(), [_w("overlaps"), _w("blocked")])["reason"] == "nothing-ready"
    assert dw.idle(1, 4, None, FakeGate(), [])["text"] == "nothing ready"
