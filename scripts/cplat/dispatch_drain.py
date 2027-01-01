"""Spec 282: a drain writes one `drained` event once nothing of the repo builds or lands any more (state.json `drain` record)."""

from __future__ import annotations

from pathlib import Path

import dispatch_claims
import dispatch_state as ds
import dispatch_units as du
import events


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
