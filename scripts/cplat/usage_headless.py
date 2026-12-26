"""Spec 262: readings from the rate-limit events of headless runs (design.md "Rate-limit event -> reading").

  points_of(event, now) -> dict       per window a valid point `{at, used, resets_at, origin}`; {} when nothing is valid
  record_event(event, now=None)       write the points; True when something was written; never raises, never prints
  record_stream(text, now=None)       every rate_limit_event line of a whole stdout; the number of windows written

An invalid window records nothing: a wrong reading is worse than none. Times are Unix seconds.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time

import usage_readings
import usage_sensor as us

ORIGIN = "headless"
SPAN = {"five_hour": 5 * 3600.0, "seven_day": 7 * 86400.0}
SLACK = 60.0


def _now() -> float:
    try:
        return float(os.environ["CPLAT_SENSOR_NOW"])
    except (KeyError, ValueError):
        return time.time()


def _epoch(v: object) -> float | None:
    if us._num(v):
        return float(v)  # type: ignore[arg-type]
    if isinstance(v, str):
        try:
            d = dt.datetime.fromisoformat(v)
        except ValueError:
            return None
        return d.timestamp() if d.tzinfo is not None else None
    return None


def points_of(event: object, now: float) -> dict[str, dict]:
    if not isinstance(event, dict):
        return {}
    info = event.get("rate_limit_info")
    wins = info.get("unifiedWindows") if isinstance(info, dict) else None
    if not isinstance(wins, dict):
        return {}
    found: dict[str, dict] = {}
    for w in us.WINDOWS:
        sec = wins.get(w)
        if not isinstance(sec, dict):
            continue
        u = sec.get("utilization")
        if not us._num(u) or not 0 <= u <= 1:
            continue
        resets = _epoch(sec.get("resetsAt"))
        if resets is None or not now < resets <= now + SPAN[w] + SLACK:
            continue
        found[w] = {"at": now, "used": round(u * 100, 4), "resets_at": resets, "origin": ORIGIN}
    return found


def record_event(event: object, now: float | None = None) -> bool:
    try:
        found = points_of(event, _now() if now is None else now)
        return bool(found) and usage_readings.record_points(found, ORIGIN)
    except Exception:  # noqa: BLE001  # the run goes on whatever the event holds (AC-262.3)
        return False


def record_stream(text: str, now: float | None = None) -> int:
    n = 0
    try:
        for line in text.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("type") == "rate_limit_event":
                t = _now() if now is None else now
                found = points_of(obj, t)
                if found and usage_readings.record_points(found, ORIGIN):
                    n += len(found)
    except Exception:  # noqa: BLE001
        pass
    return n
