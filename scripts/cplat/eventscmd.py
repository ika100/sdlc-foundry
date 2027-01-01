"""`cplat events` (spec 282): print the local event list as JSON lines, from a position the reader keeps.

  cplat events [--after POSITION] [--follow] [--kind KIND]... [--repo OWNER/NAME] [--once] [--timeout SECONDS] [--json]

The first line is a control line (`start`, or `gap` with a `reason`), then every retained event after the start that matches the
filters. `--follow` keeps polling (inside `waits.running`, so it is a wait: ADR-115). Exit codes: 0 done, 1 usage or unreadable
list, 2 timeout, 3 gap. Every stdout line is flushed when printed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import events
import waits

DEFAULT_TIMEOUT = 540
MAX_TIMEOUT = 7200


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        print(f"ERROR: {message}", file=sys.stderr)
        raise SystemExit(1)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="cplat events", description=__doc__.split("\n\n")[0])
    p.add_argument("--after")
    p.add_argument("--follow", action="store_true")
    p.add_argument("--kind", action="append", default=[])
    p.add_argument("--repo")
    p.add_argument("--once", action="store_true")
    p.add_argument("--timeout", default=str(DEFAULT_TIMEOUT))
    p.add_argument("--json", action="store_true")
    return p


def _emit(line: dict) -> None:
    print(json.dumps(line), flush=True)


def _usage(text: str) -> int:
    print(f"ERROR: {text}", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    try:
        ns = build_parser().parse_args(argv)
    except SystemExit as e:
        return 1 if e.code else 0
    for k in ns.kind:
        if k not in events.KINDS:
            return _usage(f"unknown kind {k} (allowed: {', '.join(events.KINDS)})")
    if ns.after is not None:
        try:
            events.parse_position(ns.after)
        except ValueError:
            return _usage(f"malformed position {ns.after} (allowed: a position printed by cplat events)")
    try:
        timeout = float(ns.timeout)
        if not 1 <= timeout <= MAX_TIMEOUT:
            raise ValueError
    except ValueError:
        return _usage(f"timeout {ns.timeout} is not allowed (allowed: 1..{MAX_TIMEOUT} seconds)")
    try:
        control, last = events.start(ns.after, ns.follow)
        list_id = control["position"].split(":")[0]
    except OSError as e:
        return _usage(f"cannot open the event list: {type(e).__name__}: {(str(e).splitlines() or [''])[0]}")

    def wanted(ev: dict) -> bool:
        return (not ns.kind or ev["kind"] in ns.kind) and (ns.repo is None or ev.get("repo") == ns.repo)

    def show(after: int) -> tuple[int, int]:
        """Print the matching events after `after`: (newest number seen, number printed)."""
        newest, printed = after, 0
        for ev in events.iter_after(after):
            newest = max(newest, ev["seq"])
            if wanted(ev):
                _emit(ev)
                printed += 1
                if ns.once:
                    break
        return newest, printed

    _emit(control)
    newest, printed = show(last)
    if control["kind"] == "gap":
        return 3
    if (ns.once and printed) or not ns.follow:
        return 0
    return _follow(ns, timeout, list_id, newest, wanted)


def _follow(ns, timeout: float, list_id: str, seen: int, wanted) -> int:
    with waits.running("cplat events --follow", Path.cwd()):
        began = waits.now()
        while True:
            if waits.now() - began >= timeout:
                print(f"TIMEOUT: no matching event within {ns.timeout}s", file=sys.stderr, flush=True)
                return 2
            waits.sleep(events.POLL)
            try:
                now_list, _newest, pruned, _inode = events.snapshot()
            except OSError:
                continue
            if now_list != list_id:
                _emit({"schema": events.SCHEMA, "kind": "gap", "position": events.position(now_list, pruned), "reason": "replaced"})
                for ev in events.iter_after(pruned):
                    if wanted(ev):
                        _emit(ev)
                        if ns.once:
                            break
                return 3
            for ev in events.iter_after(seen):
                seen = max(seen, ev["seq"])
                if wanted(ev):
                    _emit(ev)
                    if ns.once:
                        return 0
