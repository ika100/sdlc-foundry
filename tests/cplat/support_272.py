"""Spec 272 support: the helpers the acceptance tests of `cplat dispatch status` share (not a test file).

The world is the dispatcher world of spec 167 (`dispatch_world`). Everything here reads the view as the person sees it: the text of
`cplat dispatch status` split into lines, the slot table split into cells on two or more spaces, JSON parsed. Nothing imports a module
the spec adds, so a test fails on the missing behaviour and not on an import.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

PID = 4321
HHMM = r"\d\d:\d\d"
HEAD = re.compile(r"slot\s{2,}item\s{2,}name\s{2,}kind\s{2,}phase\s{2,}tasks\s{2,}since\s{2,}tokens\s{2,}last activity\s{2,}pr")
QUEUE_LINE = re.compile(r"^(\d+)\. (.+?)  (fix|ship)  (.*?)  waits for: (.+?)(?:  roadmap: .*)?$")
M = dt.timedelta(minutes=1)


def loop_running(monkeypatch) -> None:
    """The dispatcher's loop shows as running (pid 4321) without a process."""
    import dispatch_state as ds
    monkeypatch.setattr(ds, "loop_alive", lambda slug: True)
    monkeypatch.setattr(ds, "loop_pid", lambda slug: PID)


def issues(world, n: int, first: int = 1, **kw) -> None:
    for i in range(first, first + n):
        world.issue(i, title=kw.get("title", f"issue {i}"), labels=kw.get("labels", ["triaged", "bug"]),
                    created=f"2026-11-{min(i, 28):02d}T08:00:00Z")


def cycle(world) -> None:
    r = world.run("start", "--once")
    assert r.rc == 0, r


def status(world, *args: str) -> list[str]:
    r = world.run("status", *args)
    assert r.rc == 0, r
    return r.lines


class Missing(dict):
    """A key the command does not print yet reads as an empty value no assertion accepts, so the test fails on the missing
    behaviour and not on a KeyError."""

    def __missing__(self, key):
        return Missing()


def _lenient(node):
    if isinstance(node, dict):
        return Missing({k: _lenient(v) for k, v in node.items()})
    return [_lenient(v) for v in node] if isinstance(node, list) else node


def doc(world, *args: str) -> dict:
    r = world.run("status", "--json", *args)
    assert r.rc == 0, r
    return _lenient(r.json())


def one(rows: list) -> list:
    """The only row of `rows`, with a message that shows what was there instead."""
    assert len(rows) == 1, rows
    return rows[0]


def cells(row: str) -> list[str]:
    return re.split(r"\s{2,}", row.strip())


def table(lines: list[str]) -> tuple[list[str], list[list[str]], list[str]]:
    """(the head line, the cells of each row, the `    log:` lines) of the slot table; the head is '' when there is none."""
    head = next((i for i, ln in enumerate(lines) if HEAD.fullmatch(ln.strip())), None)
    if head is None:
        return "", [], []
    rows, logs = [], []
    for ln in lines[head + 1:]:
        if re.match(r"(\d+|remote)\s{2,}", ln):
            rows.append(cells(ln))
        elif ln.startswith("    log: "):
            logs.append(ln)
        else:
            break
    return lines[head], rows, logs


def queue(lines: list[str]) -> list[tuple[str, str, str, str, str]]:
    """(position, item, kind, name, waits-for text) of every numbered queue line."""
    out = []
    for ln in lines:
        m = QUEUE_LINE.match(ln)
        if m:
            out.append(m.groups())
    return out


def section(lines: list[str], prefix: str) -> list[str]:
    """The indented lines under the line that starts with `prefix` ([] when the line is missing)."""
    for i, ln in enumerate(lines):
        if ln.startswith(prefix):
            body = []
            for nxt in lines[i + 1:]:
                if not nxt.startswith("  "):
                    break
                body.append(nxt)
            return body
    return []


def unit_gitdir(world, key: str) -> Path:
    return world.unit_file(key)[1]


def write_task_rows(world, key: str, rows: list[tuple[str, str]]) -> None:
    """The unit's task state (`<git dir>/cplat-units.json`): `rows` are (id, status)."""
    (unit_gitdir(world, key) / "cplat-units.json").write_text(json.dumps(
        {"spec": "007-price-alerts", "units": [{"id": i, "status": s, "sessions": 0, "stalls": 0, "commit": None, "at": None, "hold": None}
                                                for i, s in rows]}))


def real_clock(world) -> dt.datetime:
    """The files of a unit carry real modification times, so a test about quiet units runs the world's clock from the real one."""
    now = dt.datetime.now().replace(microsecond=0)
    world.set_now(now)
    return now


def age_all(world, minutes: float) -> None:
    """Let the world's clock stand `minutes` after the newest thing any unit file or log has been written."""
    world.set_now(dt.datetime.now().replace(microsecond=0) + dt.timedelta(minutes=minutes, seconds=5))
