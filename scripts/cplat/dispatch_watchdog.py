"""The dispatcher watchdog (spec 271): idle slots, slow units and reminders of needs that wait for the person.

  settings(policy)                                   the `watchdog:` policy keys with their defaults
  check(repo, slug, policy, out, gate, units)        the open `idle` and `slow` need items of this cycle
  reminders(slug, doc, kinds, settings, cfg, notify_state, now)   the reminder items of the needs still open
  open_rows(state)                                   the open notices as status rows
  digest_lines(state, last, now)                     the digest entries of the section Watchdog

It only reads units and writes its own state section `watchdog` (state.json); it never stops, restarts or kills a unit.
All time comes from `dispatch_state.now()`. `open_rows` and `digest_lines` take the whole state (or its `watchdog` section).
"""
from __future__ import annotations

import datetime as dt
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import autonomy
import dispatch_claims
import dispatch_state as ds
import notify
import notify_config

MAX_REMINDERS = 3
FALLBACK = dt.timedelta(hours=5)
BASELINE_UNITS = 10
MIN_BASELINE = 3
KEEP_DAYS = 90
KEEP_LOG = 200
KEEP_SPANS = 500
DEFAULTS = {"remind_after": "2h", "idle_after": "30m", "slow_factor": 2}
REMINDED = ("escalation", "stuck")


@dataclass
class Settings:
    remind_after: dt.timedelta
    idle_after: dt.timedelta
    slow_factor: float


def settings(policy: Any) -> Settings:
    given = (getattr(policy, "values", None) or {}).get("watchdog")
    given = given if isinstance(given, dict) else {}
    merged = {**DEFAULTS, **given}
    return Settings(autonomy.parse_duration(merged["remind_after"]), autonomy.parse_duration(merged["idle_after"]),
                    float(merged["slow_factor"]))


# ---------------- time and state ----------------

def _local(when: dt.datetime) -> str:
    return when.isoformat(timespec="seconds")


def _utc(when: dt.datetime) -> str:
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _at(text: str | None) -> dt.datetime | None:
    return notify._parse(text)


def _shown(when: dt.datetime | None) -> str:
    return when.strftime("%Y-%m-%d %H:%M") if when else "?"


def _hours(delta: dt.timedelta) -> float:
    return delta.total_seconds() / 3600


def _fresh() -> dict:
    return {"idle": {"since": None, "need": None}, "slow": {}, "reminders": {}, "log": [], "spans": []}


def _section(st: dict) -> dict:
    """The `watchdog` section of `st`, completed in place (created on first use)."""
    wd = st.get("watchdog")
    if not isinstance(wd, dict):
        wd = st["watchdog"] = {}
    for key, value in _fresh().items():
        if not isinstance(wd.get(key), type(value)):
            wd[key] = value
    return wd


def _read(state: dict) -> dict:
    """The section of a whole state, or `state` itself when it already is the section; never modifies `state`."""
    wd = state.get("watchdog") if "watchdog" in state else state
    return _section({"watchdog": dict(wd)}) if isinstance(wd, dict) else _fresh()


def _prune(wd: dict, now: dt.datetime) -> None:
    cutoff = _local(now - dt.timedelta(days=KEEP_DAYS))
    wd["log"] = [e for e in wd["log"] if str(e.get("end") or "9999") >= cutoff][-KEEP_LOG:]
    wd["spans"] = [e for e in wd["spans"] if str(e.get("end") or "9999") >= cutoff][-KEEP_SPANS:]


# ---------------- idle ----------------

def _ship_running(slug: str, units: list[dict]) -> int:
    local = sum(1 for u in units if u.get("kind") == "ship" and u.get("status") not in ("done", "escalated", "stuck"))
    return local + sum(1 for r in dispatch_claims.slot_rows(slug) if r.get("kind") == "ship")


def _waiting(cycle: dict) -> list[dict]:
    waits = {str(r.get("item")): r["waits_for"] for r in cycle.get("waiting") or [] if r.get("waits_for")}

    def with_wait(r: dict) -> dict:
        w = waits.get(str(r.get("item")))
        return {**r, "waits_for": w} if w and not r.get("waits_for") else dict(r)

    queue = [with_wait(r) for r in cycle.get("queue") or []]
    busy = [{**with_wait(r), "kind": "ship"} for r in cycle.get("held") or [] if r.get("reason") == "ship-busy"]
    return [*queue, *busy]


def _reason(row: dict, gate: Any, used: int) -> str:
    waits = row.get("waits_for")
    if isinstance(waits, dict) and waits.get("text"):
        return str(waits["text"])
    if row.get("reason") == "ship-busy":
        return f"ship-busy ({row['detail']})" if row.get("detail") else "ship-busy"
    cap = getattr(gate, "max_running", None)
    if cap is not None and used >= cap:
        return f"pace band (at most {cap} running)"
    return "not started"


def _idle_need(slug: str, since: dt.datetime, now: dt.datetime, cycle: dict, waiting: list[dict], gate: Any) -> dict:
    slots = cycle.get("slots") or {}
    total, free = int(slots.get("total") or 0), int(slots.get("free") or 0)
    used = total - free
    names = [str(r.get("item")) for r in waiting]
    why = "; ".join(f"{r.get('item')}: {_reason(r, gate, used)}" for r in waiting[:3])
    minutes = int((now - since).total_seconds() // 60)
    return {"id": f"idle:{slug}:{_utc(since)}", "kind": "idle", "stage": "Build",
            "object": {"type": "dispatch", "repo": slug, "spec": None, "run_id": None, "issue": None, "component": None,
                       "version": None, "pr": None, "url": None},
            "since": _utc(since),
            "reason": f"idle: {used} of {total} slots used for {minutes} min while {len(waiting)} items wait ({why})",
            "command": "cplat dispatch status", "cwd_repo": slug,
            "consequence": {"used": used, "slots": total, "waiting": names}, "way_back": None}


def _check_idle(st: dict, wd: dict, slug: str, policy: Any, out: Any, gate: Any, units: list[dict], now: dt.datetime,
                cfg: Settings) -> None:
    cycle = st.get("last_cycle") or {}
    waiting = _waiting(cycle)
    free = int((cycle.get("slots") or {}).get("free") or 0)
    ship_slots = int((getattr(policy, "values", None) or {}).get("ship_slots", 1))
    ship_room = _ship_running(slug, units) < ship_slots
    room = free > 0 and any(r.get("kind") != "ship" or ship_room for r in waiting)
    idle = wd["idle"]
    if out.why_not is None and not out.started and room:
        if not idle.get("since"):
            idle["since"], idle["need"] = _local(now), None
        since = _at(idle["since"]) or now
        if idle.get("need") is None and now - since >= cfg.idle_after:
            idle["need"] = _idle_need(slug, since, now, cycle, waiting, gate)
        return
    if idle.get("since"):
        wd["spans"].append({"start": idle["since"], "end": _local(now)})
        need = idle.get("need")
        if need:
            wd["log"].append({"kind": "idle", "item": (need.get("consequence") or {}).get("waiting", ["?"])[0],
                              "start": idle["since"], "end": _local(now)})
    wd["idle"] = {"since": None, "need": None}


# ---------------- slow ----------------

def _mode(kind: Any, mode: Any) -> str | None:
    return mode or ("single" if kind == "fix" else None)


def _median(entries: list[dict], kind: Any, mode: Any) -> tuple[float | None, int]:
    """(the median hours of the last done units of this kind and mode, how many it rests on)."""
    want = _mode(kind, mode)
    rows = []
    for h in entries:
        if h.get("outcome") != "done" or h.get("kind") != kind or want is None or _mode(h.get("kind"), h.get("mode")) != want:
            continue
        start, end = _at(h.get("started_at")), _at(h.get("ended_at"))
        if start and end:
            rows.append((end, _hours(end - start)))
    rows = sorted(rows)[-BASELINE_UNITS:]
    return (statistics.median(h for _, h in rows) if rows else None), len(rows)


def _slow_need(slug: str, unit: dict, now: dt.datetime, elapsed: dt.timedelta, median: float | None, threshold: float) -> dict:
    import dispatch_view                      # lazy: dispatch_view imports the dispatcher modules
    key = str(unit.get("key") or "")
    issue = int(key.split("-", 1)[1]) if key.startswith("issue-") and key.split("-", 1)[1].isdigit() else None
    usual = f"{median:.1f} h" if median is not None else "unknown"
    # a unit without a worktree has no ship state to read (and `_phase` would ask git about the current directory)
    phase = dispatch_view._phase(unit) if unit.get("worktree") else str(unit.get("status") or "running")
    log = unit.get("log")
    return {"id": f"slow:{slug}:{unit['unit']}", "kind": "slow", "stage": "Build",
            "object": {"type": "run", "repo": slug, "spec": unit.get("spec") or None, "run_id": unit.get("run_id"), "issue": issue,
                       "component": None, "version": None, "pr": None, "url": None, "log": log},
            "since": _utc(now),
            "reason": f"slow: {unit['unit']} running {_hours(elapsed):.1f} h in phase {phase} (usual {usual}); log: {log}",
            "command": "cplat dispatch status", "cwd_repo": slug, "consequence": {"threshold_h": threshold}, "way_back": None}


def _check_slow(st: dict, wd: dict, slug: str, units: list[dict], now: dt.datetime, cfg: Settings) -> None:
    by_id = {str(u.get("unit")): u for u in units}
    for name, need in list(wd["slow"].items()):
        unit = by_id.get(name)
        if unit is None or unit.get("status") in ("done", "escalated", "stuck"):
            start = _at(need.get("since"))
            wd["log"].append({"kind": "slow", "item": name, "start": _local(start) if start else _local(now), "end": _local(now)})
            del wd["slow"][name]
    for name, unit in by_id.items():
        if name in wd["slow"] or unit.get("status") in ("done", "escalated", "stuck", "paused"):
            continue
        started = _at(unit.get("started_at"))
        if started is None:
            continue
        elapsed = now - started
        median, count = _median(st.get("history") or [], unit.get("kind"), unit.get("mode"))
        threshold = cfg.slow_factor * median if median is not None and count >= MIN_BASELINE else _hours(FALLBACK)
        if _hours(elapsed) > threshold:
            wd["slow"][name] = _slow_need(slug, unit, now, elapsed, median if count >= MIN_BASELINE else None, threshold)


def check(repo: Path | str, slug: str, policy: Any, out: Any, gate: Any, units: list[dict]) -> list[dict]:
    """Raise, keep and close the idle and slow needs of this cycle; returns the open ones (idle first)."""
    now = ds.now()
    cfg = settings(policy)
    items: list[dict] = []

    def run(st: dict) -> None:
        wd = _section(st)
        _check_idle(st, wd, slug, policy, out, gate, units, now, cfg)
        _check_slow(st, wd, slug, units, now, cfg)
        _prune(wd, now)
        items.extend([wd["idle"]["need"]] if wd["idle"].get("need") else [])
        items.extend(wd["slow"].values())

    ds.update(slug, run)
    return items


# ---------------- reminders ----------------

def _item_name(need: dict) -> str:
    obj = need.get("object") or {}
    return f"#{obj['issue']}" if obj.get("issue") else str(obj.get("spec") or obj.get("run_id") or need.get("id"))


def reminders(slug: str, doc: dict, kinds: tuple[str, ...] | list[str], settings: Settings, cfg: notify_config.Config,
              notify_state: dict, now: dt.datetime) -> list[dict]:
    """The reminder items of the open escalation and stuck needs in `doc`; advances the per-need clock outside quiet hours."""
    events = (notify_state or {}).get("events") or {}
    needs = {i["id"]: i for i in doc.get("items") or []
             if i.get("kind") in REMINDED and i.get("kind") in kinds and not (events.get(i["id"]) or {}).get("dropped")}
    hidden = {k for u in doc.get("unavailable") or [] for k in u.get("kinds") or []}
    quiet = notify.in_quiet_hours(cfg, now)
    out: list[dict] = []

    def run(st: dict) -> None:
        recs = _section(st)["reminders"]
        for rid in [r for r, rec in recs.items() if r not in needs and rec.get("kind") not in hidden]:
            del recs[rid]
        for nid, need in needs.items():
            rec = recs.setdefault(nid, {"first": _local(now), "count": 0, "last": None,
                                        "item": _item_name(need), "kind": need["kind"]})
            rec["since"] = need.get("since")
            if not quiet and rec["count"] < MAX_REMINDERS:
                ref = _at(rec["last"] or rec["first"]) or now
                if now - ref >= settings.remind_after:
                    rec["count"] += 1
                    rec["last"] = _local(now)
            if rec["count"] >= 1:
                out.append(_reminder(need, rec["count"], now))

    ds.update(slug, run)
    return out


def _reminder(need: dict, k: int, now: dt.datetime) -> dict:
    since = _at(need.get("since"))
    waited = _hours(now - since) if since else 0.0
    return {"id": f"reminder:{need['id']}:{k}", "kind": "reminder", "stage": need.get("stage"), "object": need.get("object"),
            "since": need.get("since"),
            "reason": f"reminder {k}: {_item_name(need)} waits for you since {_shown(since)} ({waited:.1f} h)",
            "detail": need.get("reason"), "command": need.get("command"), "cwd_repo": need.get("cwd_repo"),
            "consequence": None, "way_back": None}


# ---------------- status and digest ----------------

def _first_waiting(need: dict) -> str:
    return str(((need.get("consequence") or {}).get("waiting") or ["?"])[0])


def open_rows(state: dict) -> list[dict]:
    """`[{kind, item, since, text}]`: the open idle need, each open slow need, each reminder sent at least once."""
    wd = _read(state)
    rows = []
    need = wd["idle"].get("need")
    if need:
        rows.append({"kind": "idle", "item": _first_waiting(need), "since": need.get("since"), "text": need.get("reason")})
    rows += [{"kind": "slow", "item": name, "since": n.get("since"), "text": n.get("reason")} for name, n in wd["slow"].items()]
    rows += [{"kind": "reminder", "item": rec.get("item"), "since": rec.get("since") or rec.get("first"),
              "text": f"reminder {rec['count']} of {MAX_REMINDERS}"}
             for rec in wd["reminders"].values() if int(rec.get("count") or 0) >= 1]
    return rows


def _overlap(start: dt.datetime | None, end: dt.datetime | None, last: dt.datetime | None, now: dt.datetime) -> float:
    if start is None or end is None:
        return 0.0
    lo = max(start, last) if last else start
    hi = min(end, now)
    return max(0.0, _hours(hi - lo))


def digest_lines(state: dict, last: dt.datetime | None, now: dt.datetime) -> list[str]:
    """The entries of the digest section Watchdog (no heading, no leading dash); empty when there is nothing to report."""
    wd = _read(state)
    rows: list[tuple[str, str, str, str]] = []           # (start, kind, item, line)
    for e in wd["log"]:
        end = _at(e.get("end"))
        if last is None or (end is not None and end > last):
            start = _at(e.get("start"))
            rows.append((str(e.get("start")), e["kind"], str(e.get("item")),
                         f"{e['kind']} {e.get('item')}: {_shown(start)} to {_shown(end)} ({_hours(end - start) if start and end else 0.0:.1f} h)"))
    opened = []
    need = wd["idle"].get("need")
    if need and wd["idle"].get("since"):
        opened.append(("idle", _first_waiting(need), wd["idle"]["since"]))
    opened += [("slow", name, _local(_at(n.get("since")) or now)) for name, n in wd["slow"].items()]
    for kind, item, start_text in opened:
        start = _at(start_text)
        rows.append((start_text, kind, item,
                     f"{kind} {item}: {_shown(start)} to open ({_hours(now - start) if start else 0.0:.1f} h)"))
    lines = [r[3] for r in sorted(rows, key=lambda r: r[0])]
    idle_h = sum(_overlap(_at(s.get("start")), _at(s.get("end")), last, now) for s in wd["spans"])
    if wd["idle"].get("since"):
        idle_h += _overlap(_at(wd["idle"]["since"]), now, last, now)
    if idle_h > 0:
        lines.append(f"slots idle while work waited: {idle_h:.1f} h")
    return lines
