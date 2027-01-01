"""Spec 300: the stops record `<base>/stops.json`, written by the cycle for the Claude session hook (design.md, Contract).

  build(repo, slug, inbox) -> doc    the open dispatcher stops: the merged `needs you` list joined with unit files and claim records
  record(repo, slug, inbox)          write the record, unless the inbox could not read the runs (the old record then ages out)

A stop is an `escalation`, `stuck` or converted `needs-decision` (`answer` with a `cplat dispatch answer` command) row whose item has
an escalated or stuck local unit, or an escalated claim record. The reason and questions stay raw (cut at 4,000 and 8,000
characters); the hook and `cplat dispatch take` clean and fence them.
"""
from __future__ import annotations

import datetime as dt

import dispatch_answer
import dispatch_claims
import dispatch_state as ds
import dispatch_view

REASON_MAX = 4000
QUESTION_MAX = 8000
_TECHNICAL = ("environment", "platform")
_OPEN_STATUS = ("escalated", "stuck")
_TIME = "%Y-%m-%dT%H:%M:%SZ"


def _utc(text: object) -> str | None:
    """A stamp as UTC `YYYY-MM-DDTHH:MM:SSZ`; a naive one is local time."""
    try:
        when = dt.datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return when.astimezone(dt.timezone.utc).strftime(_TIME)


def _is_stop_row(row: dict) -> bool:
    kind = row.get("kind")
    return kind in ("escalation", "stuck") or (kind == "answer" and str(row.get("command") or "").startswith("cplat dispatch answer"))


def _facts(slug: str, key: str) -> tuple[dict, dict] | None:
    """(unit file or {}, claim record or {}) of an open stop of `key`, else None."""
    unit = ds.read_unit(ds.worktree_path(slug, key)) or {}
    if unit.get("status") in _OPEN_STATUS:
        return unit, {}
    for rec in reversed(dispatch_claims.records(slug)):
        if rec.get("key") == key and rec.get("status") == "escalated":
            return {}, rec
    return None


def _text(value: object, limit: int) -> str:
    return str(value if value is not None else "")[:limit]


def _inbox_questions(item: dict | None) -> list[dict]:
    out = []
    for q in (item or {}).get("questions") or []:
        if not isinstance(q, dict):
            continue
        text = "\n".join(f"{name}: {value}" for name, value in q.items() if name not in ("key", "answered") and isinstance(value, str))
        out.append({"key": q.get("key") if isinstance(q.get("key"), str) else None, "text": _text(text, QUESTION_MAX),
                    "answered": bool(q.get("answered"))})
    return out


def _ship_questions(slug: str, key: str, unit: dict) -> list[dict]:
    state = dispatch_answer._stop_state(ds.worktree_path(slug, key))
    done = {str(a) for a in unit.get("answers") or {}}
    out = []
    for n, q in enumerate((state or {}).get("questions") or [], 1):
        qkey = q.get("key") if isinstance(q, dict) and isinstance(q.get("key"), str) else None
        text = q.get("text") if isinstance(q, dict) else q
        out.append({"key": qkey, "text": _text(text, QUESTION_MAX), "answered": (qkey or str(n)) in done})
    return out


def _stop(slug: str, row: dict, key: str, facts: tuple[dict, dict], item: dict | None) -> dict:
    unit, claim = facts
    since = _utc(unit.get("ended_at") or claim.get("ended_at") or row.get("since")) or ds.now().astimezone(dt.timezone.utc).strftime(_TIME)
    cause = row.get("cause") or unit.get("cause") or claim.get("cause") or None
    technical = unit.get("status") == "stuck" or row.get("kind") == "stuck" or cause in _TECHNICAL
    return {"id": f"{key}@{since}", "key": key, "since": since, "cause": cause, "technical": bool(technical),
            "unit": unit.get("unit") or claim.get("unit"),
            "reason": _text(row.get("reason") or unit.get("reason") or claim.get("reason"), REASON_MAX),
            "questions": _inbox_questions(item) + _ship_questions(slug, key, unit)}


def _item_key(obj: dict) -> str | None:
    name = f"#{obj['issue']}" if obj.get("issue") else str(obj.get("spec") or "")
    try:
        return ds.parse_item(name)
    except ds.ItemRefused:
        return None


def build(repo: object, slug: str, inbox: dict) -> dict:
    cycle = ds.load(slug).get("last_cycle") or {}
    by_key = {k: i for i in inbox.get("items") or [] if isinstance(i, dict) and (k := _item_key(i.get("object") or {}))}
    stops: dict[str, dict] = {}
    for row in dispatch_view._needs_you(slug, cycle, [dict(h) for h in cycle.get("held") or []]):
        if not _is_stop_row(row):
            continue
        try:
            key = ds.parse_item(str(row.get("item")))
        except ds.ItemRefused:
            continue
        facts = None if key in stops else _facts(slug, key)
        if facts:
            stops[key] = _stop(slug, row, key, facts, by_key.get(key))
    read_at = _utc(inbox.get("read_at")) if inbox.get("read_at") else None
    at = read_at or dt.datetime.now(dt.timezone.utc).strftime(_TIME)
    return {"schema": 1, "repo": slug, "at": at, "stops": sorted(stops.values(), key=lambda s: s["since"])}


def _names_runs(inbox: dict) -> bool:
    return any((u.get("source") if isinstance(u, dict) else u) == "runs" for u in inbox.get("unavailable") or [])


def record(repo: object, slug: str, inbox: dict) -> None:
    if _names_runs(inbox):
        return
    ds.write_json(ds.base(slug) / "stops.json", build(repo, slug, inbox))
