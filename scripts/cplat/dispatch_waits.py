"""Wait intervals of the dispatcher (spec 270, AC-270.9): the hours a ready spec waits as `ship-busy` or `overlaps`.

  observe(slug, held, now)   called once per cycle with `last_cycle.held`; opens, closes and splits intervals in
                             `state.json["waits"]` and writes each closed one as a `dispatch-wait` follow-up (runs.dispatch_wait)

An interval closes when the hold ends or changes its reason (at `now`), when the dispatcher was not seen for more than 15
minutes (at `seen`), and at local midnight, where it opens again. A follow-up that cannot be written never stops the cycle.
"""
from __future__ import annotations

import datetime as dt

import dispatch_state as ds
import runs

WAIT_REASONS = ("ship-busy", "overlaps")
GAP = dt.timedelta(minutes=15)


def _segments(start: dt.datetime, end: dt.datetime) -> list[tuple[dt.datetime, dt.datetime]]:
    """[start, end) cut at each local midnight; empty when end <= start."""
    out: list[tuple[dt.datetime, dt.datetime]] = []
    while start < end:
        midnight = dt.datetime.combine(start.date() + dt.timedelta(days=1), dt.time())
        stop = min(midnight, end)
        out.append((start, stop))
        start = stop
    return out


def observe(slug: str, held: list[dict], now: dt.datetime | None = None) -> None:
    now = now or ds.now()
    current = {str(h["item"]): h for h in held if h.get("item") and h.get("reason") in WAIT_REASONS}
    closed: list[tuple[dict, dt.datetime, dt.datetime]] = []

    def change(st: dict) -> None:
        waits: dict = st.get("waits") if isinstance(st.get("waits"), dict) else {}
        kept: dict = {}
        for key, w in waits.items():
            start, seen = dt.datetime.fromisoformat(w["from"]), dt.datetime.fromisoformat(w["seen"])
            if now - seen > GAP:
                closed.extend((w, s, e) for s, e in _segments(start, seen))
                continue
            h = current.get(key)
            if h is None or h["reason"] != w["reason"]:
                closed.extend((w, s, e) for s, e in _segments(start, now))
                continue
            parts = _segments(start, now)
            closed.extend((w, s, e) for s, e in parts[:-1])
            kept[key] = {**w, "from": (parts[-1][0] if parts else start).isoformat(timespec="seconds"),
                         "seen": now.isoformat(timespec="seconds")}
        for key, h in current.items():
            if key not in kept:
                kept[key] = {"item": key, "spec": h.get("spec") or key, "reason": h["reason"],
                             "from": now.isoformat(timespec="seconds"), "seen": now.isoformat(timespec="seconds")}
        st["waits"] = kept

    ds.update(slug, change)
    for w, start, end in closed:
        try:
            runs.dispatch_wait(slug, w["item"], w.get("spec"), w["reason"], start, end)
        except Exception:  # noqa: BLE001  a follow-up never stops the cycle
            pass
