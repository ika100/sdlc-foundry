"""Spec 285: replay of recorded tool-call sequences (tests/cplat/fixtures/taint/*.json) against `taint.decide`.

A failing step yields one line that names the fixture, the step and both outcomes; the time of every `decide` is kept.
Stdlib only, Python 3.9.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import taint


@dataclass
class Result:
    failures: list[str] = field(default_factory=list)
    millis: list[float] = field(default_factory=list)   # one per tool-call step: the time of `decide`

    @property
    def median_ms(self) -> float:
        return float(statistics.median(self.millis)) if self.millis else 0.0


def _word(allow: bool) -> str:
    return "allow" if allow else "refuse"


def _flag(value: bool) -> str:
    return "true" if value else "false"


def _tainted(store: Path, session: str) -> bool:
    state, entries = taint._read(store, session)
    return state == "unreadable" or bool(entries)


def _person(args: list[str], store: Path) -> str:
    """`cplat taint <args>` as a person (outside the agent), against `store`; its stdout."""
    saved_env = os.environ.pop("CLAUDECODE", None)
    saved_store = taint.store_dir
    taint.store_dir = lambda cwd: store   # type: ignore[assignment]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            taint.main(args)
    except SystemExit:
        pass
    finally:
        taint.store_dir = saved_store   # type: ignore[assignment]
        if saved_env is not None:
            os.environ["CLAUDECODE"] = saved_env
    return out.getvalue().strip()


def _tool_step(name: str, n: int, step: dict, store: Path, result: Result) -> None:
    tool = step["tool"]
    event = {"session_id": step.get("session", "s1"), "cwd": str(store), "tool_name": tool, "tool_input": step["input"],
             "hook_event_name": "PreToolUse"}
    start = time.perf_counter()
    decision = taint.decide(event, store, taint.clock())
    result.millis.append((time.perf_counter() - start) * 1000)
    if decision.allow and step.get("ran", True):   # the call ran: its PostToolUse event marks the session
        taint.confirm({**event, "hook_event_name": "PostToolUse"}, store, taint.clock())
    want_allow, want_taint = step["expect"] == "allow", step["tainted"]
    where = f'fixture "{name}" step {n} ({tool})'
    now_tainted = _tainted(store, event["session_id"])   # the record after the call (a guard refusal leaves it as it was)
    if decision.allow != want_allow or now_tainted != want_taint:
        result.failures.append(
            f"{where}: expected {_word(want_allow)}, tainted={_flag(want_taint)}; "
            f"got {_word(decision.allow)}, tainted={_flag(now_tainted)}")
    if "message" in step and decision.message != step["message"]:
        result.failures.append(f'{where}: expected message "{step["message"]}"; got "{decision.message}"')


def _action_step(name: str, n: int, step: dict, store: Path, result: Result) -> None:
    action = step["action"]
    session = step.get("session", "s1")
    where = f'fixture "{name}" step {n} ({action})'
    if action == "corrupt":
        store.mkdir(parents=True, exist_ok=True)
        (store / f"{session}.json").write_text("{not json")
        output = None
    else:
        output = _person([action, *step.get("args", [])], store)
    if output is not None and "output" in step and output != step["output"]:
        result.failures.append(f'{where}: expected output "{step["output"]}"; got "{output}"')
    if "tainted" in step:
        got = _tainted(store, session)
        if got != step["tainted"]:
            result.failures.append(f"{where}: expected tainted={_flag(step['tainted'])}; got tainted={_flag(got)}")


def replay(fixture: dict[str, Any], store: Path) -> Result:
    result = Result()
    store.mkdir(parents=True, exist_ok=True)
    for old in store.glob("*.json"):   # a replay starts from an empty store
        old.unlink()
    for n, step in enumerate(fixture["steps"], start=1):
        if "action" in step:
            _action_step(fixture["name"], n, step, store, result)
        else:
            _tool_step(fixture["name"], n, step, store, result)
    return result


def replay_dir(fixtures: Path, store_root: Path) -> Result:
    total = Result()
    for path in sorted(Path(fixtures).glob("*.json")):
        one = replay(json.loads(path.read_text()), store_root / path.stem)
        total.failures.extend(one.failures)
        total.millis.extend(one.millis)
    return total
