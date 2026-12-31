"""Spec 272: the waits-for reasons, the queue order and the idle reason of the dispatcher (design.md "Waits-for reasons").

  Wait(group, reason, text)                 one reason; `as_dict()` is the `waits_for` object of `last_cycle.waiting`
  line(why_not, text) -> Wait               a start hold of the gate (paused, drain, budgets, pace keys)
  no_slot(gate, total, room) -> Wait        why a ready item has no free slot
  host_busy(detail) -> Wait                 the host is over its load or memory limit
  ship_busy(item) -> Wait                   a ship unit runs, or an earlier ship candidate took the slot
  held(verdict) -> Wait | None              a judge hold that is queued (blocked, overlaps, ship-slots, filler only)
  fallback(kind) -> Wait                    a ready entry left without a decision (fix: premise, ship: no free slot)
  queued(entry) -> bool, QUEUED             which entries belong to the queue
  queue(entries, priority, pins) -> list    the queued entries in the order the cycle would try them
  doc(entry, position) -> dict              one row of `last_cycle.waiting`
  idle(free, total, paused, gate, waiting) -> dict | None   why slots stay free

Pure: it reads nothing and imports neither `dispatch_cycle` nor `dispatch_view`, so the cycle and the view share one spelling.
`entry` is a `dispatch_cycle.Entry` (`v`, `mode`, `filler`, `started`, `closed`, `scheduled`, `wait`).
"""
from __future__ import annotations

from dataclasses import dataclass

import dispatch_gate
import dispatch_ready

QUEUED = {"budget", "ship-busy", "ship-slots", "overlaps", "blocked", "filler only", "host busy"}

_LINE = {
    dispatch_gate.PAUSED: ("paused", "paused"),
    dispatch_gate.DRAIN: ("draining", "draining"),
    dispatch_gate.DAILY: ("daily-budget", "daily budget"),
    dispatch_gate.MONTHLY: ("monthly-budget", "monthly budget"),
    dispatch_gate.UNKNOWN: ("usage-unknown", "usage unknown"),
    "ahead of weekly pace": ("pace", "pace"),
    "weekly target reached": ("weekly-target", "weekly target"),
    "plan window": ("5-hour-stop", "5-hour stop"),
    "plan usage unknown": ("usage-unknown", "usage unknown"),
}


@dataclass(frozen=True)
class Wait:
    group: str
    reason: str
    text: str

    def as_dict(self) -> dict:
        return {"group": self.group, "reason": self.reason, "text": self.text}


def line(why_not: str, text: str | None = None) -> Wait:
    """The waits-for of a start hold; `usage limit` keeps the gate's text (`usage limit until HH:MM`)."""
    if why_not == "usage limit":
        return Wait("line", "usage-limit", text or "usage limit")
    reason, label = _LINE.get(why_not, (why_not.replace(" ", "-"), why_not))
    return Wait("line", reason, label)


def no_slot(gate, total: int, room: int) -> Wait:
    if gate.first_reading:
        return Wait("line", "first-reading", "first reading")
    if gate.new_reading:
        return Wait("line", "new-reading", "new reading")
    if gate.max_running is not None and gate.max_running < total and room > 0:
        return Wait("line", "pace-band", f"pace band (at most {gate.max_running} running)")
    return Wait("slots", "no-free-slot", "no free slot")


def ship_busy(item: str | None) -> Wait:
    return Wait("slots", "ship-busy", f"ship slot busy ({item})" if item else "ship slot busy")


def host_busy(detail: str | None) -> Wait:
    """The host is over its load or memory limit (spec 270): no start in this pass."""
    return Wait("slots", "host-busy", f"host busy ({detail})" if detail else "host busy")


def held(verdict) -> Wait | None:
    """The waits-for of a queued judge hold, None for a reason that is not queued (or not decided by the judge)."""
    detail = f" ({verdict.detail})" if verdict.detail else ""
    if verdict.reason == "host busy":
        return host_busy(verdict.detail)
    if verdict.reason == "blocked":
        return Wait("other-work", "blocked", f"blocked{detail}")
    if verdict.reason == "overlaps":
        return Wait("other-work", "overlaps", f"overlaps{detail}")
    if verdict.reason == "ship-slots":
        return Wait("slots", "ship-slots", f"ship_slots reached{detail}")
    if verdict.reason == "filler only":
        return Wait("checks", "filler-only", "filler only")
    return None


def fallback(kind: str) -> Wait:
    if kind == "fix":
        return Wait("checks", "premise", "premise not yet checked")
    return Wait("slots", "no-free-slot", "no free slot")


def queued(entry) -> bool:
    """Not started, not closed, and ready or held for a reason that clears by itself."""
    if entry.started or entry.closed:
        return False
    return entry.v.ready or entry.v.reason in QUEUED


def _group(entries: list, priority: list[str], pins: list[str]) -> list:
    if not entries:
        return []
    by_id = {id(e.v): e for e in entries}
    places = [by_id[id(v)] for v in dispatch_ready.order([e.v for e in entries], priority, pins)]
    refill = iter([e for e in entries if e.scheduled])
    return [next(refill) if e.scheduled else e for e in places]


def queue(entries: list, priority: list[str], pins: list[str] | None = None) -> list:
    """The queued entries: regular items, then the filler-only ones. Judge-held entries sit where `dispatch_ready.order` puts
    them; the scheduled ones refill the other places in their given (schedule) order, never re-sorted."""
    items = [e for e in entries if queued(e)]
    is_filler = [bool(e.filler or e.v.reason == "filler only") for e in items]
    filler = [e for e, f in zip(items, is_filler) if f]
    regular = [e for e, f in zip(items, is_filler) if not f]
    pins = list(pins or [])
    return _group(regular, priority, pins) + _group(filler, priority, pins)


def doc(entry, position: int) -> dict:
    v = entry.v
    row = {"position": position, "item": v.item, "key": v.key, "kind": v.cand.kind, "title": v.cand.title, "mode": entry.mode,
           "waits_for": entry.wait.as_dict()}
    if v.cand.roadmap:
        row["roadmap"] = f"{v.cand.roadmap['section']} ({v.cand.roadmap['item']})"
    return row


def _reason(row) -> str:
    wait = row.get("waits_for", row) if isinstance(row, dict) else row
    return wait.get("reason") if isinstance(wait, dict) else wait.reason


def _text(row) -> str:
    wait = row.get("waits_for", row) if isinstance(row, dict) else row
    return wait.get("text") if isinstance(wait, dict) else wait.text


def idle(free: int, total: int, paused: str | None, gate, waiting: list) -> dict | None:
    """Why slots stay free: the first of paused, draining, start hold, pace band, first reading, ship_slots, overlaps, nothing
    ready. `paused` is the steering value (`pause` or `drain`); `waiting` the recorded queue rows (or `Wait`s)."""
    if free <= 0:
        return None

    def out(reason: str, text: str) -> dict:
        return {"free": free, "total": total, "reason": reason, "text": text}

    if paused == "pause":
        return out("paused", "paused")
    if paused == "drain":
        return out("draining", "draining")
    if gate.why_not:
        wait = line(gate.why_not, gate.text)
        return out("paused" if wait.reason == "paused" else "draining" if wait.reason == "draining" else "start-hold", wait.text)
    if gate.max_running is not None and gate.max_running < total:
        return out("pace-band", f"pace band (at most {gate.max_running} running)")
    if gate.first_reading:
        return out("first-reading", dispatch_gate.FIRST_READING_TEXT)
    if gate.new_reading:
        return out("first-reading", dispatch_gate.NEW_READING_TEXT)
    for row in waiting:
        if _reason(row) == "ship-slots":
            return out("ship-slots", _text(row))
    if waiting and all(_reason(r) == "overlaps" for r in waiting):
        return out("overlaps", "every ready item overlaps running work")
    return out("nothing-ready", "nothing ready")
