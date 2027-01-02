"""Spec 302: the loop of `cplat dispatch pause --drain --wait`.

`wait(repo, slug, since, timeout)` looks every POLL seconds, settles the drain first and decides in this order: the drain was lifted
(exit 1), it is over (0), no dispatcher loop for GONE_AFTER seconds in a row (3), the time is up (2). It never reads or marks the
dispatcher's events, so an escalation or red check stays unseen for `cplat dispatch wait`.
"""
from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import dispatch_drain
import dispatch_state as ds
import dispatch_view

POLL = 2.0
GONE_AFTER = 60.0
TIMEOUT_MIN, TIMEOUT_MAX = 1, 7200
LIFTED_LINE = "LIFTED: the drain was lifted before it was over"


def _settle(repo: Path, slug: str) -> None:
    try:
        dispatch_drain.settle(repo, slug)
    except Exception as e:  # noqa: BLE001  (a wait must not end on a failed settle)
        print(f"cplat: could not settle the drain: {e}", file=sys.stderr)


_NEVER = threading.Event()      # never set: `_NEVER.wait(s)` is a plain pause of `s` seconds


def wait(repo: Path, slug: str, since: str, timeout: float, *, sleep: Callable[[float], object] = _NEVER.wait,
         clock: Callable[[], float] = time.monotonic) -> tuple[int, list[str]]:
    """(exit code, lines) for the drain that began at `since`: 0 over, 1 lifted, 2 time up, 3 no dispatcher."""
    deadline = clock() + timeout
    gone_since: float | None = None
    while True:
        _settle(repo, slug)
        st = ds.load(slug)
        drain = dispatch_drain.current(slug, st)
        ended = [e.line for e in dispatch_drain.ended(slug, since, st)]
        if drain is None or drain.since != since:
            return 1, [LIFTED_LINE, *ended]
        if drain.over_at:
            return 0, [f"DRAINED: since {dispatch_drain.when(drain.over_at)}", *ended]
        if ds.loop_alive(slug):
            gone_since = None
        else:
            gone_since = clock() if gone_since is None else gone_since
            if clock() - gone_since >= GONE_AFTER:
                return 3, [dispatch_view.GONE_LINE, *dispatch_view.open_lines(slug)[1], *ended]
        left = deadline - clock()
        if left <= 0:
            count, lines = dispatch_view.open_lines(slug)
            return 2, [f"TIMEOUT: {count} unit(s) running after {timeout:g}s", *lines, *ended]
        sleep(min(POLL, left))
