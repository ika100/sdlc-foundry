"""Spec 282: a drain writes one `drained` event once nothing of the repo builds or lands any more (state.json `drain` record).

Spec 302: the one view of a drain that every reader shares. `current(slug)` is the drain that runs (`Drain(since, over_at)`, `over_at` set
once it is over), `ended(slug, since)` the units that ended since it began (`Ended`, with `how` and `line`), `counts` their tally,
`when` a UTC stamp in local time, `notice_item(slug)` the item of the `drained` desktop notice.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

import dispatch_claims
import dispatch_state as ds
import dispatch_units as du
import events


@dataclass(frozen=True)
class Drain:
    since: str
    over_at: str | None


@dataclass(frozen=True)
class Ended:
    unit: str
    item: str
    outcome: str
    reason: str
    ended_at: str

    @property
    def how(self) -> str:
        if self.outcome == "done":
            return "shipped"
        word = "escalated" if self.outcome in ("escalated", "stuck") else "failed"
        return f"{word}: {self.reason or self.outcome}"

    @property
    def line(self) -> str:
        return f"  {self.unit} {self.item} {self.how}"


def _one_line(text: object, limit: int = 300) -> str:
    line = " ".join(str(text or "").split())
    return line if len(line) <= limit else line[: limit - 1] + "…"


def current(slug: str, st: dict | None = None) -> Drain | None:
    """The drain that runs: `steering.paused == "drain"` and a drain record; `over_at` is its `written` stamp."""
    st = st if st is not None else ds.load(slug)
    rec = st.get("drain")
    if st.get("steering", {}).get("paused") != "drain" or not isinstance(rec, dict):
        return None
    return Drain(str(rec.get("since") or ""), rec.get("written") or None)


def _local(utc_iso: str) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(utc_iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
    except ValueError:
        return None


def ended(slug: str, since: str, st: dict | None = None) -> list[Ended]:
    """History entries that ended at or after `since` (UTC stamp), in history order."""
    start = _local(since)
    if start is None:
        return []
    st = st if st is not None else ds.load(slug)
    out: list[Ended] = []
    for h in st.get("history", []):
        try:
            at = dt.datetime.fromisoformat(str(h.get("ended_at")))
        except ValueError:
            continue
        if at.tzinfo is not None:
            at = at.astimezone().replace(tzinfo=None)
        if at >= start:
            out.append(Ended(str(h.get("unit") or ""), str(h.get("item") or ""), str(h.get("outcome") or ""),
                             _one_line(h.get("reason")), str(h.get("ended_at"))))
    return out


def counts(items: list[Ended]) -> tuple[int, int, int]:
    """(shipped, escalated, failed)."""
    shipped = sum(1 for e in items if e.how == "shipped")
    escalated = sum(1 for e in items if e.how.startswith("escalated"))
    return shipped, escalated, len(items) - shipped - escalated


def when(utc_iso: str, now: dt.datetime | None = None) -> str:
    """A UTC stamp in local time: `HH:MM` today, else `YYYY-MM-DD HH:MM`."""
    at = _local(utc_iso)
    if at is None:
        return "--:--"
    now = now or ds.now()
    return at.strftime("%H:%M") if at.date() == now.date() else at.strftime("%Y-%m-%d %H:%M")


def notice_item(slug: str) -> dict | None:
    """The `drained` notice of a current drain that is over, else None."""
    st = ds.load(slug)
    drain = current(slug, st)
    if drain is None or not drain.over_at:
        return None
    items = ended(slug, drain.since, st)
    shipped, escalated, failed = counts(items)
    return {
        "id": f"drained:{slug}:{drain.since}", "kind": "drained",
        "reason": f"drained: {slug}: no unit runs since {when(drain.over_at)} ({shipped} shipped, {escalated} escalated, {failed} failed)",
        "detail": "\n".join(e.line for e in items) or "no unit ended during the drain",
        "since": drain.over_at, "stage": "Build", "cwd_repo": slug,
        "object": {"type": "repo", "repo": slug, "spec": None, "run_id": None},
    }


def _idle(repo: Path | str, slug: str) -> bool:
    units = [u for u in ds.all_units(slug) if u.get("status") not in du.ENDED]
    dead = du.dead_escalating(repo, slug, units)
    if [u for u in units if str(u.get("unit")) not in dead]:
        return False
    return not dispatch_claims.live(slug)


def settle(repo: Path | str, slug: str) -> bool:
    """Write the `drained` event of an open drain whose last unit and claim ended; True for the call that wrote it."""
    st = ds.load(slug)
    rec = st.get("drain")
    if st["steering"].get("paused") != "drain" or not isinstance(rec, dict) or rec.get("written") is not None:
        return False
    if not _idle(repo, slug):
        return False
    flipped: list[bool] = []

    def flip(cur: dict) -> None:
        r = cur.get("drain")
        if cur["steering"].get("paused") == "drain" and isinstance(r, dict) and r.get("written") is None:
            r["written"] = ds.utc_stamp()
            flipped.append(True)
    ds.update(slug, flip)
    if not flipped:
        return False
    events.emit("drained", repo=slug, ref=None, outcome="done")
    return True
