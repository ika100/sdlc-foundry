"""Spec 262 acceptance tests: fixtures shared by the `test_262_*` files.

Rate-limit events as a headless `claude -p --output-format stream-json --verbose` run prints them (design.md, Contract), a fake
`claude` that prints a script of stream lines, and readings with an origin. Nothing here calls a model or the network.
"""
from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

from support_210 import D, H, put_readings, reading, ts, window  # noqa: F401  (re-exported)
from waiting import with_prelude

HEADLESS = "headless"
FIRST_TEXT = "plan usage unknown: 1 unit until the first reading"
FIRST_HELD = "plan usage unknown (waiting for the first reading)"
NEW_TEXT = "plan usage unknown: 1 unit until the new reading"
NEW_HELD = "plan usage unknown (waiting for the new reading)"


def event(five=None, seven=None, **extra) -> dict:
    """A rate_limit_event; `five` / `seven` are (utilization, resetsAt) or None (window absent)."""
    windows = {}
    if five is not None:
        windows["five_hour"] = {"utilization": five[0], "resetsAt": five[1]}
    if seven is not None:
        windows["seven_day"] = {"utilization": seven[0], "resetsAt": seven[1]}
    return {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": windows}, **extra}


def good_event(now: float, five=0.42, seven=0.31) -> dict:
    return event((five, now + 3 * 3600), (seven, now + 3 * 86400))


def result_event(text: str) -> dict:
    return {"type": "result", "subtype": "success", "is_error": False, "result": text, "total_cost_usd": 0.01,
            "usage": {"input_tokens": 3, "output_tokens": 4}}


def lines(*docs) -> str:
    return "".join((d if isinstance(d, str) else json.dumps(d)) + "\n" for d in docs)


def headless_point(at, used, resets) -> dict:
    return {**reading(at, used, resets), "origin": HEADLESS}


def stream_claude(path: Path, prints: str, *, live_events: bool = False, argv_log: Path | None = None) -> Path:
    """An executable `claude` that prints `prints` and exits 0. With `live_events` the `{NOW}` markers in a rate-limit event's
    `resetsAt` are replaced by the clock of the fake at run time plus 3 hours (five_hour) / 3 days (seven_day)."""
    body = json.dumps(prints)
    path.write_text(with_prelude(
        f"#!{sys.executable}\nimport sys, time\nt = {body}\n"
        + ("t = t.replace('\"@@5H@@\"', str(time.time() + 3 * 3600)).replace('\"@@7D@@\"', str(time.time() + 3 * 86400))\n"
           if live_events else "")
        + (f"open({str(argv_log)!r}, 'a').write(' '.join(sys.argv) + '\\n')\n" if argv_log else "")
        + "sys.stdout.write(t)\nsys.stdout.flush()\n"))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def live_event_text(five=0.42, seven=0.31) -> str:
    """One rate_limit_event line whose reset times the fake `claude` of `stream_claude(live_events=True)` fills in."""
    return lines(event((five, "@@5H@@"), (seven, "@@7D@@")))
