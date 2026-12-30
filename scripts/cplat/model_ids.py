"""Spec 281: model families and full model IDs, read from transcripts and run records. Pure: no I/O, no imports from `runs*`.

  family_of(model_id) -> str | None        "claude-sonnet-4-5-20250929" -> "sonnet"; an alias or "unknown" -> None
  is_full_id(value) -> bool                `claude-` plus a family, lower-case characters, digits, dots and dashes only
  from_items(items) -> dict                {"coordinator": id | None, "subagents": {role: id | None}} from usage items
  record_ids(rec) -> dict[str, str]        family -> ID one run record used
  changes(records, start, end) -> list     per family the first run of the week on another ID than the week before
"""
from __future__ import annotations

import datetime
import re

FAMILIES = ("opus", "sonnet", "haiku")
_COORDINATOR_ROLES = ("main", "main (shared)")


def family_of(model_id: str | None) -> str | None:
    if not isinstance(model_id, str) or not model_id.startswith("claude-"):
        return None
    parts = model_id.split("-")[1:]
    return next((f for f in FAMILIES if f in parts), None)


def is_full_id(value: str) -> bool:
    return bool(re.fullmatch(r"claude-[a-z0-9.-]+", value)) and family_of(value) is not None


def _most_used(weights: dict[str, float]) -> str | None:
    return max(weights, key=lambda m: (weights[m], m)) if weights else None


def from_items(items) -> dict:
    groups: dict[str, dict[str, float]] = {}
    for call, share, _phase, role in items:
        key = "" if role in _COORDINATOR_ROLES else str(role)
        weights = groups.setdefault(key, {})
        if not call.failed and is_full_id(str(call.model)):
            weights[call.model] = weights.get(call.model, 0.0) + share
    return {"coordinator": _most_used(groups.pop("", {})),
            "subagents": {role: _most_used(w) for role, w in groups.items()}}


def _ids_of(section: object) -> list[str]:
    ids = (section or {}).get("model_ids") if isinstance(section, dict) else None
    if not isinstance(ids, dict):
        return []
    subs = ids.get("subagents")
    values = [ids.get("coordinator"), *(subs.values() if isinstance(subs, dict) else [])]
    return [v for v in values if isinstance(v, str) and family_of(v)]


def record_ids(rec: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for section in (rec.get("benchmark"), rec.get("usage")):
        for value in _ids_of(section):
            family = family_of(value)
            if family and value > out.get(family, ""):
                out[family] = value
    return out


def _when(text: object) -> datetime.datetime:
    try:
        when = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    return when if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc)


def changes(records, week_start: datetime.datetime, week_end: datetime.datetime) -> list[dict]:
    seen: set = set()
    runs: list[tuple[datetime.datetime, str, dict[str, str]]] = []
    for rec in records:
        run_id = str(rec.get("run_id"))
        if run_id in seen:
            continue
        seen.add(run_id)
        runs.append((_when(rec.get("ended_at")), run_id, record_ids(rec)))
    runs.sort(key=lambda r: (r[0], r[1]))
    events = []
    for family in FAMILIES:
        old = next((ids[family] for at, _, ids in reversed(runs) if at < week_start and family in ids), None)
        if old is None:
            continue
        hit = next(((at, run_id, ids[family]) for at, run_id, ids in runs
                    if week_start <= at < week_end and family in ids and ids[family] != old), None)
        if hit:
            events.append({"family": family, "old": old, "new": hit[2], "date": hit[0].date().isoformat(), "run_id": hit[1]})
    return sorted(events, key=lambda e: e["family"])
