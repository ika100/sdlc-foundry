"""Spec 287: which finished runs get a transcript review, the local queue and the weekly ledger of reviewer sessions.

`select` is one pure function used on the machine (`runs.finish` queues a selected run through `note`) and by the weekly
retro (on stored records), so "selected" means the same in both. The queue and the ledger live under
`<runs.state_dir()>/review/`; every write happens under `runs._locked()` and nothing here raises.
"""
from __future__ import annotations

import datetime
import json
from typing import Callable

import runs

CLASSES = ("platform-defect", "agent-behaviour", "wrong-result", "spec-gap", "environment", "external", "slow", "unknown")
WEEKLY_LIMIT = 20
WALL_MINUTES_LIMIT = 90
COST_LIMIT = 14


def _num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _platform_rounds(rec: dict) -> int:
    count = 0
    for stage in _dict(rec.get("journey")).get("stages") or []:
        for extra in _dict(stage).get("extra_rounds") or []:
            if _dict(extra).get("cause") == "platform":
                count += 1
    return count


def _journey_breach(rec: dict) -> bool:
    wall = _dict(_dict(rec.get("journey")).get("total")).get("wall_minutes")
    cost = _dict(_dict(rec.get("usage")).get("totals")).get("cost_usd")
    return (_num(wall) and wall > WALL_MINUTES_LIMIT) or (_num(cost) and cost > COST_LIMIT) or _platform_rounds(rec) > 0


def _grade_failed(rec: dict) -> bool:
    grade = _dict(rec.get("benchmark")).get("grade")
    return isinstance(grade, dict) and bool(grade.get("failing") or grade.get("error"))


def select(rec: dict, child_selected: Callable[[str], bool]) -> str | None:
    """The rule that selects `rec` ("benchmark" | "journey" | "headless-escalated"), or None."""
    try:
        kind, outcome = rec.get("kind"), rec.get("outcome")
        if kind == "benchmark" and (outcome != "done" or _grade_failed(rec)):
            return "benchmark"
        if kind == "journey" and (outcome != "done" or _journey_breach(rec)):
            return "journey"
        if rec.get("mode") == "headless" and outcome == "escalated":
            if kind == "headless" and any(child_selected(str(s)) for s in rec.get("ships") or []):
                return None
            return "headless-escalated"
    except Exception:  # noqa: BLE001
        return None
    return None


def rule_text(rec: dict, child_selected: Callable[[str], bool]) -> str:
    """The refusal of AC-287.5 for a run that `select` does not pick."""
    rid, outcome, kind, mode = rec.get("run_id"), rec.get("outcome"), rec.get("kind"), rec.get("mode")
    if kind == "headless" and mode == "headless" and outcome == "escalated":
        for ship in rec.get("ships") or []:
            if child_selected(str(ship)):
                return f"run {rid} was not selected for review (AC-287.1): its driven ship run {ship} is reviewed instead"
    return (f"run {rid} was not selected for review (AC-287.1): it is a {outcome} {kind} run in {mode} mode; only failed or "
            "wrongly graded benchmark runs, journeys that are not done or broke the guard (over 90 wall-clock minutes, "
            "over USD 14, more than 0 platform defects) and escalated runs in headless mode are reviewed")


# ---------------- local state ----------------

def _dir():
    return runs.state_dir() / "review"


def _queue_path():
    return _dir() / "queue.json"


def _ledger_path():
    return _dir() / "sessions.jsonl"


def _read_queue() -> dict:
    try:
        data = json.loads(_queue_path().read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_queue(queue: dict) -> None:
    runs._atomic_write(_queue_path(), json.dumps(queue, sort_keys=True, indent=1) + "\n")


def entries() -> dict:
    """The queue: {run_id: entry}. Empty on any problem."""
    try:
        with runs._locked():
            return _read_queue()
    except Exception:  # noqa: BLE001
        return {}


def update(run_id: str, **fields) -> dict | None:
    """Change fields of a queue entry; returns the entry, or None when there is none."""
    try:
        with runs._locked():
            queue = _read_queue()
            entry = queue.get(run_id)
            if entry is None:
                return None
            entry.update(fields)
            _write_queue(queue)
            return dict(entry)
    except Exception:  # noqa: BLE001
        return None


def _chain(parent: str | None) -> list[str]:
    chain: list[str] = []
    while parent and parent not in chain and len(chain) < 20:
        chain.append(parent)
        parent = (runs.active(parent) or {}).get("parent")
    return chain


def _steps(rec: dict) -> list[dict]:
    steps = [{"name": p.get("name"), "started_at": p.get("started_at"), "ended_at": p.get("ended_at")}
             for p in rec.get("phases") or [] if isinstance(p, dict) and p.get("name")]
    for stage in _dict(rec.get("journey")).get("stages") or []:
        stage = _dict(stage)
        if stage.get("id") and stage.get("started_at"):
            steps.append({"name": stage["id"], "started_at": stage["started_at"], "ended_at": stage.get("ended_at")})
    return steps


def _facts(rec: dict) -> dict:
    facts: dict = {}
    esc = _dict(rec.get("escalation"))
    if esc:
        facts["escalation"] = {"reason": esc.get("reason"), "cause": esc.get("cause")}
    bench = _dict(rec.get("benchmark"))
    if bench.get("result_check") is not None:
        facts["result_check"] = bench["result_check"]
    grade = bench.get("grade")
    if isinstance(grade, dict):
        facts["grade"] = {k: grade.get(k) for k in ("passed", "total", "failing", "error")}
    journey = _dict(rec.get("journey"))
    if journey:
        facts["wall_minutes"] = _dict(journey.get("total")).get("wall_minutes")
        facts["cost_usd"] = _dict(_dict(rec.get("usage")).get("totals")).get("cost_usd")
        facts["platform_rounds"] = _platform_rounds(rec)
    return facts


def note(rec: dict) -> None:
    """Queue a finished run when `select` picks it (called by `runs.finish`, with an already redacted record)."""
    try:
        run_id = rec.get("run_id")
        if not run_id:
            return
        with runs._locked():
            queue = _read_queue()
            rule = select(rec, lambda other: other in queue)
            if rule is None:
                return
            queue[run_id] = {
                "run_id": run_id, "kind": rec.get("kind"), "mode": rec.get("mode"), "outcome": rec.get("outcome"),
                "started_at": rec.get("started_at"), "ended_at": rec.get("ended_at"), "rule": rule,
                "chain": _chain(rec.get("parent")), "sessions": list(_dict(rec.get("usage")).get("sessions") or []),
                "steps": _steps(rec), "facts": _facts(rec), "status": "pending", "reason": None, "class": None}
            _write_queue(queue)
    except Exception:  # noqa: BLE001
        return


def session_started(run_id: str, at: str) -> None:
    """Record that a reviewer session started for `run_id` (the weekly ledger)."""
    try:
        with runs._locked():
            _dir().mkdir(parents=True, exist_ok=True)
            with open(_ledger_path(), "a") as f:
                f.write(json.dumps({"run_id": run_id, "at": at}) + "\n")
    except Exception:  # noqa: BLE001
        return


def _parse(value) -> datetime.datetime | None:
    try:
        return datetime.datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def sessions_this_week(now: datetime.datetime | str) -> int:
    """Distinct run ids with a reviewer session in the ISO week (UTC) of `now`."""
    try:
        when = now if isinstance(now, datetime.datetime) else _parse(now)
        if when is None:
            return 0
        week = when.isocalendar()[:2]
        ids = set()
        for line in _ledger_path().read_text().splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            at = _parse(_dict(item).get("at"))
            if at is not None and at.isocalendar()[:2] == week:
                ids.add(item.get("run_id"))
        return len(ids)
    except Exception:  # noqa: BLE001
        return 0
