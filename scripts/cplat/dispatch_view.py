"""Spec 167: the documents and the text of `cplat dispatch plan|status|report|wait` (design.md "Commands and output").

  status_doc(repo, slug, policy) -> dict          the `status --json` document, from the state, unit files, processes and usage
  report_doc(slug, since_days=7) -> dict          `{"schema": 1, "days": [...]}`, newest day first
  wait_result(slug, timeout) -> (code, lines)     IDLE (0) / ESCALATED or RED (1) / TIMEOUT (2); marks the events it reports seen
  policy_doc / tokens_doc / starts_doc / slots_doc / plan_doc    the parts of `plan --json` (plan_doc puts them together)
  Spec 210: plan_doc and status_doc add `plan`, `cost`, `hints` and `warnings` from `dispatch_gate.gate`; `starts` carries its text
  render_plan / render_status / render_report     the text; thousands separators only here, never in JSON

`cplat dispatch inbox` is `needs.render` and needs nothing here. This module reads local files only (state.json, the unit files, the
process table through `dispatch_units.alive`); it writes only when `wait_result` marks events seen. The limit of `tokens_doc` goes
through today's raise (spec 193): `raised` says so and the text adds ` (raised for today)`.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

import dispatch_activity
import dispatch_budget
import dispatch_claims
import dispatch_drain
import dispatch_gate
import dispatch_hold
import dispatch_pace
import dispatch_platform
import dispatch_policy
import dispatch_slots
import dispatch_state as ds
import dispatch_units
import dispatch_waiting
import host_load
import release_hold
import roadmap
import run_slot
import units as unitsmod

SCHEMA = 1
WAIT_EVENTS = ("escalated", "red", "stuck")      # a stuck unit is an escalated one that also needs the user: a wait must not miss it
POLL = 2.0


def _n(value: int | None) -> str:
    return "?" if value is None else f"{value:,}"


RAISED = " (raised for today)"          # after the limit when today's raise holds (spec 193)


def _one_line(text: object, limit: int = 300) -> str:
    line = " ".join(str(text or "").split())
    return line if len(line) <= limit else line[: limit - 1] + "…"


def _hhmm(iso: object) -> str:
    return str(iso)[11:16] if iso and len(str(iso)) >= 16 else "--:--"


# ---------------- the parts of the documents ----------------

def policy_doc(slug: str, policy: dispatch_policy.Policy) -> dict:
    """`plan --json` `policy`: the file (repo-relative, null without one), the values, the defaulted and unset keys, the 7-day hint."""
    return {"file": dispatch_policy.FILE if policy.file else None, "values": policy.values, "defaulted": list(policy.defaulted),
            "unset": list(policy.unset), "usage_hint": dispatch_budget.history_hint(slug)}


def _unknown(st: dict, key: str = "unknown") -> list[str]:
    """The units whose tokens (`unknown`) or USD (`unknown_usd`) are unknown today (`dispatch_budget.book` marks them in the state)."""
    day = ds.today()
    return sorted(unit for unit, found in (st.get(key) or {}).items() if found == day)


def tokens_doc(slug: str, policy, st: dict | None = None) -> dict:
    st = st or ds.load(slug)
    usage = dispatch_budget.usage_today(slug)
    limit = dispatch_budget.limit_of(policy, slug)
    return {"day": usage.day, "used": usage.used, "limit": limit, "raised": limit != dispatch_budget.policy_limit(policy),
            "unknown": sorted(set(_unknown(st)) | set(dispatch_claims.unknown_today(slug)))}


def _gate(slug: str, policy, st: dict, gate: dispatch_gate.Gate | None, with_needs: bool = True) -> dispatch_gate.Gate:
    if gate:
        return gate
    usage = dispatch_budget.usage_today(slug)
    usage.unknown, usage.unknown_usd = _unknown(st), _unknown(st, "unknown_usd")
    return dispatch_gate.gate(slug, policy, st, usage, with_needs=with_needs)


def starts_doc(slug: str, policy, st: dict | None = None, gate: dispatch_gate.Gate | None = None) -> dict:
    """`{"allowed", "why_not", "text"}` of the gate: paused, drain, the plan, the USD and token caps, usage unknown (in that order)."""
    g = _gate(slug, policy, st or ds.load(slug), gate)
    return {"allowed": g.why_not is None, "why_not": g.why_not, "text": g.text}


def budget_docs(g: dispatch_gate.Gate) -> dict:
    """The keys `plan` and `status` share: `plan` (null in mode cost), `cost`, `hints`, `warnings`."""
    return {"plan": g.plan, "cost": g.cost, "hints": list(g.hints), "warnings": list(g.warnings)}


def no_starts_line(why: str | None, unknown: list[str] | None = None) -> str | None:
    """The text line `no starts: ...` of `start` for a `why_not` (the unit names follow `usage unknown`)."""
    if not why:
        return None
    if why == "usage unknown" and unknown:
        return f"no starts: usage unknown: {', '.join(unknown)}"
    return f"no starts: {why}"


def _running(slug: str, repo: Path | str | None = None) -> list[dict]:
    """The units that hold a slot: not ended and not (#1329) dead with an escalation a loop cycle has not booked yet."""
    open_ = [u for u in ds.all_units(slug) if u.get("status") not in dispatch_units.ENDED]
    gone = dispatch_units.dead_escalating(repo, slug, open_)
    return [u for u in open_ if u.get("unit") not in gone]


def manual_rows(slug: str) -> list[dict]:
    """The slots a manual `cplat headless` run holds (a holder with a unit is a dispatcher unit, counted by its unit file)."""
    return [{"command": h.command, "pid": h.pid, "since": h.since, "checkout": h.checkout}
            for h in run_slot.holders(slug) if h.unit is None]


def _held_line(row: dict) -> str:
    return f"  held by {row['command']} (manual)  pid {row['pid']}  since {row['since']}  {row['checkout']}"


def remote_rows(slug: str) -> list[dict]:
    """Spec 265: the claims that hold their item (a building one holds a slot, a landing one lands like a landing unit)."""
    return [{"claim_id": r.get("claim_id"), "unit": r.get("unit"), "item": r.get("item"), "kind": r.get("kind"),
             "slot": int(r.get("slot") or 0), "phase": "landing" if r.get("status") == dispatch_claims.LANDING else "building",
             "claimed_at": r.get("claimed_at"), "lease_expires_at": r.get("lease_expires_at"), "pr": r.get("pr")}
            for r in dispatch_claims.live(slug)]


def expired_rows(slug: str) -> list[dict]:
    """Spec 265: the leases lost today."""
    day = ds.today()
    return [{"claim_id": r.get("claim_id"), "unit": r.get("unit"), "item": r.get("item"), "expired_at": r.get("ended_at")}
            for r in dispatch_claims.records(slug)
            if r.get("status") == "lost" and str(r.get("ended_at") or r.get("lease_expires_at") or "").startswith(day)]


def _remote_keys(slug: str, expired: bool) -> dict:
    """`remote` (and `expired` for status) once the repo has any claim record: without one the documents stay as before (AC-265.9)."""
    if not dispatch_claims.records(slug):
        return {}
    return {"remote": remote_rows(slug), **({"expired": expired_rows(slug)} if expired else {})}


def _ship_doc(slug: str, policy, st: dict, units: list[dict], gate: dispatch_gate.Gate, repo: Path | str | None) -> dict:
    """Spec 270: `slots.ship`, the ship units against `ship_slots` (plans are not read: the cycle does that)."""
    return dispatch_slots.build(Path(repo or "."), slug, policy, st, units, gate, read_plans=False).doc()


def slots_doc(slug: str, policy, st: dict | None = None, repo: Path | str | None = None,
              gate: dispatch_gate.Gate | None = None) -> dict:
    st = st or ds.load(slug)
    total = int(st["steering"].get("slots") or policy.values["slots"])
    manual = manual_rows(slug)
    units = _running(slug, repo)
    held = [*units, *dispatch_claims.slot_rows(slug)]
    used = dispatch_units.occupied(held, total) + len(manual)
    doc = {"total": total, "running": len(held) + len(manual), "free": max(total - used, 0), "manual": manual,
           "ship": _ship_doc(slug, policy, st, units, _gate(slug, policy, st, gate, with_needs=False), repo)}
    return {**doc, **_remote_keys(slug, False)}


def plan_doc(repo: Path | str, slug: str, policy, candidates: list[dict], *, read_at: str | None = None,
             unavailable: list[dict] | None = None, gate: dispatch_gate.Gate | None = None,
             roadmap_text: str | None = None) -> dict:
    """The whole `plan --json` document from the candidate rows of the evaluation (design.md)."""
    st = ds.load(slug)
    g = _gate(slug, policy, st, gate)
    doc = {"schema": SCHEMA, "repo": slug, "read_at": read_at or ds.stamp(), "policy": policy_doc(slug, policy),
           "tokens": tokens_doc(slug, policy, st), "starts": starts_doc(slug, policy, st, g), **budget_docs(g),
           "slots": slots_doc(slug, policy, st, repo, g), "candidates": candidates, "unavailable": unavailable or []}
    if roadmap_text is not None:
        used = "roadmap" in policy.values["priority"]
        doc["roadmap"] = {"file": roadmap.FILE, "used": used, "note": None if used else dispatch_policy.ROADMAP_NOTE}
    return doc


# ---------------- status ----------------

def _phase(unit: dict) -> str:
    status = str(unit.get("status") or "running")
    if unit.get("land_wait") and status != "landing":
        return "waits to land"      # #1622: a unit beyond the bound is not counted as landing
    if unit.get("kind") == "ship" and status not in ("paused", "landing"):
        phase = (dispatch_units._ship_state(unit.get("worktree") or "") or {}).get("phase")
        if phase and phase != "done":
            return str(phase)
    return status


def _paused_at(unit: dict) -> dict:
    """The phase a paused unit stands in (the ship phase, else the next open unit) and the commit of its last done unit."""
    wt = unit.get("worktree") or ""
    phase = (dispatch_units._ship_state(wt) or {}).get("phase") if wt else None
    try:
        rows = unitsmod.rows(Path(wt)) if wt else []
    except Exception:  # noqa: BLE001  (a broken units file must not break status)
        rows = []
    if not phase or phase == "done":
        phase = next((r["id"] for r in rows if r["status"] != "done"), None)
    checkpoint = next((r["commit"] for r in reversed(rows) if r["status"] == "done" and r.get("commit")), None)
    return {"phase": phase, "checkpoint": checkpoint}


def _escalated_today(slug: str, repo: Path | str | None = None) -> list[dict]:
    day = ds.today()
    out = []
    all_units = ds.all_units(slug)
    gone = dispatch_units.dead_escalating(repo, slug, [u for u in all_units if u.get("status") not in dispatch_units.ENDED])
    shown = []      # #1329: a dead unit a loop cycle has not booked yet counts as escalated now
    for u in all_units:
        obs = gone.get(str(u.get("unit")))
        if obs:
            shown.append({**u, "status": "escalated", "reason": obs.reason, "cause": obs.cause,
                          "ended_at": u.get("ended_at") or ds.stamp()})
        else:
            shown.append(u)
    for u in sorted(shown, key=lambda u: str(u.get("ended_at") or "")):
        if u.get("status") not in ("escalated", "stuck") or str(u.get("ended_at") or "")[:10] != day:
            continue
        reason, cause = str(u.get("reason") or ""), u.get("cause")
        label = "escalated: looping" if reason.startswith("looping:") else f"escalated: {cause or 'unknown'}"
        out.append({"unit": u.get("unit"), "item": u.get("item"), "kind": u.get("kind"), "label": label, "cause": cause,
                    "reason": reason, "ended_at": u.get("ended_at"), "log": u.get("log")})
    return out


def _watchdog_rows(state: dict) -> list[dict]:
    """The open watchdog notices (idle, slow, reminders) of the state's `watchdog` section."""
    import dispatch_watchdog    # here: dispatch_watchdog uses `_phase` of this module, a top-level import would be circular
    return [{**r, "item": str(r.get("item") or ""), "text": str(r.get("text") or "")} for r in dispatch_watchdog.open_rows(state)]


def _unit_rows(units: list[dict], counted: dict, titles: dict[str, str]) -> list[dict]:
    """One `slots.units[]` row: the stored facts plus the local-file facts of spec 272 (title, tasks, last activity, quiet, wait)."""
    now = ds.now()
    rows = []
    for u in units:
        phase = _phase(u)
        wt = u.get("worktree")
        last = dispatch_activity.last_activity(u)
        rows.append({"slot": u.get("slot"), "unit": u.get("unit"), "item": u.get("item"), "kind": u.get("kind"), "mode": u.get("mode"),
                     "phase": phase, "since": u.get("started_at"), "tokens": counted.get(u.get("unit")), "pid": u.get("pid"),
                     "log": u.get("log"), "pr": u.get("pr"),
                     **({"paused_at": _paused_at(u)} if phase == "paused" else {}),
                     "title": dispatch_activity.title(u, titles), "tasks": dispatch_activity.tasks(wt) if wt else None,
                     "last_activity": last.isoformat(timespec="seconds") if last else None,
                     "quiet_minutes": dispatch_activity.quiet_minutes(u, phase, now),
                     "wait": dispatch_activity.wait(wt) if wt else None})
    return rows


def _remote_status_rows(slug: str, titles: dict[str, str]) -> dict:
    keys = _remote_keys(slug, True)
    if "remote" in keys:
        claimed = {r.get("claim_id"): str((r.get("issue") or {}).get("title") or "") for r in dispatch_claims.live(slug)}
        keys["remote"] = [{**r, "title": titles.get(str(r.get("item"))) or claimed.get(r.get("claim_id")) or None, "tasks": None,
                           "last_activity": None, "quiet_minutes": None} for r in keys["remote"]]
    return keys


_HELD_NEED = {"needs-decision": ("answer", 'cplat dispatch answer {item} --answer "<text>"'),
              "stuck": ("stuck", "cplat dispatch resume {item}"),
              "needs-approval": ("approve", "/component:spec approve {n}")}
_FRESH_KINDS = ("budget", "stuck", "hold")      # kinds the view reads from local files, replacing the recorded ones


def _need_name(obj: dict) -> str:
    if obj.get("issue"):
        return f"#{obj['issue']}"
    m = re.search(r"\d+", str(obj.get("spec") or ""))
    return f"spec-{int(m.group()):03d}" if m else "-"


def _need_row(n: dict) -> dict:
    row = {"item": _need_name(n.get("object") or {}), "kind": n.get("kind"), "since": str(n.get("since") or ""),
           "reason": n.get("reason"), "command": n.get("command")}
    cause = n.get("cause") or (n.get("consequence") or {}).get("cause")
    if cause:
        row["cause"] = cause
    if n.get("questions"):
        row["questions"] = n["questions"]
    return row


def _needs_you(slug: str, cycle: dict, held: list[dict]) -> list[dict]:
    """The `needs you` lines: the recorded inbox items (minus the kinds read fresh), `needs.json`, the caller holds, and a line
    per held item that needs a person and has no need yet."""
    rows = [dict(n) for n in cycle.get("needs") or [] if n.get("kind") not in _FRESH_KINDS]
    for r in rows:      # an issue the dispatcher holds with `needs-decision` is resolved by `answer`, not by the label edit
        if r.get("kind") == "escalation" and "--remove-label needs-decision" in str(r.get("command")):
            r.update(kind="answer", command=_HELD_NEED["needs-decision"][1].format(item=r["item"]))
    stored = ds.read_json(ds.needs_path(slug)) or {}
    rows += [_need_row(n) for n in stored.get("items") or [] if isinstance(n, dict) and n.get("kind") in _FRESH_KINDS]
    rows += [_need_row(n) for n in dispatch_hold.items(slug)]
    at =str(cycle.get("at") or "")
    for h in held:
        kind_command = _HELD_NEED.get(str(h.get("reason")))
        item = str(h.get("item"))
        if not kind_command or any(r["item"] == item for r in rows):
            continue
        kind, command = kind_command
        number = re.search(r"\d+", item)
        rows.append({"item": item, "kind": kind, "since": at, "reason": h.get("detail") or h.get("reason"),
                     "command": command.format(item=item, n=int(number.group()) if number else item)})
    unique, done = [], set()
    for r in rows:
        key = (r["item"], r["kind"])
        if key not in done:
            done.add(key)
            unique.append(r)
    return sorted(unique, key=lambda r: str(r.get("since") or ""))


def _today(st: dict, escalated: list[dict]) -> dict:
    day = ds.today()
    delivered = sum(1 for h in st.get("history") or [] if h.get("outcome") == "done" and _day_of(h) == day)
    return {"delivered": delivered, "escalated": len(escalated)}


def status_doc(repo: Path | str, slug: str, policy, gate: dispatch_gate.Gate | None = None, *, readonly: bool = False) -> dict:
    """The `status --json` document. It reads the last cycle's record and local files only; `readonly` writes no file at all
    (it reads wait marks without pruning and asks the gate without its needs)."""
    st = ds.load(slug)
    g = _gate(slug, policy, st, gate, with_needs=False)
    cycle = st.get("last_cycle") or {}
    titles = cycle.get("titles") or {}
    units = sorted(_running(slug, repo), key=lambda u: (int(u.get("slot") or 0), str(u.get("unit"))))
    rows = _unit_rows(units, st.get("counted") or {}, titles)
    held = [dict(h) for h in cycle.get("held") or []]
    waiting = [{**w, "position": i} for i, w in enumerate(cycle.get("waiting") or [], 1)]
    slots = {"total": int(st["steering"].get("slots") or policy.values["slots"]),
             "ship": _ship_doc(slug, policy, st, units, g, repo), "units": rows,
             "manual": manual_rows(slug), **_remote_status_rows(slug, titles)}
    free = slots_doc(slug, policy, st, repo, g)["free"]
    escalated = _escalated_today(slug, repo)
    running = ds.loop_alive(slug)
    drain = dispatch_drain.current(slug, st)
    return {"schema": SCHEMA, "repo": slug, "loop": {"running": running, "pid": ds.loop_pid(slug) if running else None},
            "paused": st["steering"].get("paused"), "drained_since": drain.over_at if drain else None, "slots": slots,
            "queue": [dict(q) for q in cycle.get("queue") or []], "held": held,
            "escalated": escalated, "tokens": tokens_doc(slug, policy, st), "last_cycle": cycle.get("at"),
            "watchdog": _watchdog_rows(st),
            "release_hold": release_hold.view(slug), "platform": dispatch_platform.state(repo), **budget_docs(g),
            "starts": starts_doc(slug, policy, st, g), "host": host_load.read(policy).doc(),
            "idle": dispatch_waiting.idle(free, slots["total"], st["steering"].get("paused"), g, waiting),
            "waiting": waiting, "needs_you": _needs_you(slug, cycle, held), "today": _today(st, escalated)}


def _hold_line(hold: dict) -> str:
    """Spec 198: `release hold: <version> since <time>`, with the stop and its expiry when the release stopped."""
    line = f"release hold: {hold['version']} since {release_hold.hhmm(hold['since'])}"
    if hold["state"] != "running":
        line += f", {hold['state']}, expires {release_hold.hhmm(hold['expires'])}"
    return line


def _clock(iso: object, now: dt.datetime) -> str:
    try:
        return dispatch_pace.fmt_when(dt.datetime.fromisoformat(str(iso)), now)
    except ValueError:
        return "--:--"


def _age(p: dict, now: dt.datetime) -> str:
    if p["source"] == "limit":
        return f"usage limit until {_clock(p.get('limit_until'), now)}"
    try:
        minutes = max(int((now - dt.datetime.fromisoformat(str(p["read_at"]))).total_seconds() // 60), 0)
    except (TypeError, ValueError):
        return "no reading"
    text = f"estimate from a reading {minutes} min old" if p["source"] == "estimate" else f"reading {minutes} min old"
    named = {"headless": "headless run", "statusline": "status line"}.get(p.get("origin"))
    return f"{text} ({named})" if named else text


def _window(name: str, w: dict, extra: list[str], now: dt.datetime) -> str:
    used = "?" if w["used"] is None else f"{dispatch_pace.fmt_pct(w['used'])} %"
    if w.get("resets_at"):
        extra = [*extra, f"resets {_clock(w['resets_at'], now)}"]
    return f"{name} {used} ({', '.join(extra)})"


def plan_line(p: dict, now: dt.datetime | None = None) -> str:
    """`plan usage: 5h 83 % (stop 80 %, resets 15:45) · week 41 % (pace 46 %, target 92 %, resets Mon 00:00) · reading 4 min old`."""
    now = ds.now() if now is None else now
    if p.get("first_reading"):
        return dispatch_gate.FIRST_READING_TEXT
    if p.get("new_reading"):
        return dispatch_gate.NEW_READING_TEXT
    if p["source"] == "unknown":
        return "plan usage: unknown (install the sensor and open an interactive session)"
    five, week, pct = p["five_hour"], p["seven_day"], dispatch_pace.fmt_pct
    stop, target = pct(five["stop"]), pct(week["target"])
    pace = [] if week.get("pace") is None else [f"pace {pct(week['pace'])} %"]
    return (f"plan usage: {_window('5h', five, [f'stop {stop} %'], now)} · "
            f"{_window('week', week, [*pace, f'target {target} %'], now)} · {_age(p, now)}")


def cost_line(c: dict) -> str:
    """`cost today: $1.20 of $5.00 · this month: $30.40 of $100.00` (no month part without a monthly limit)."""
    line = f"cost today: {dispatch_gate.usd(c['used_usd'])}"
    line += f" of {dispatch_gate.usd(c['limit_usd'])}" if c["limit_usd"] is not None else " (no USD limit set)"
    if c["month_limit_usd"] is not None:
        line += f" · this month: {dispatch_gate.usd(c['month_used_usd'])} of {dispatch_gate.usd(c['month_limit_usd'])}"
    return line


def _budget_lines(doc: dict, notes: bool = True) -> list[str]:
    """The plan line, the cost line (mode cost or any USD cap), then (with `notes`) each warning and each hint."""
    cost = doc["cost"]
    lines = [plan_line(doc["plan"])] if doc.get("plan") else []
    if not doc.get("plan") or cost["limit_usd"] is not None or cost["month_limit_usd"] is not None:
        lines.append(cost_line(cost))
    return lines + (list(doc.get("warnings") or []) + list(doc.get("hints") or []) if notes else [])


def _held_text(h: dict) -> str:
    """`held: <detail>` for a budget hold, `held: filler only` for a filler-only candidate, else `<reason> (<detail>)`."""
    if h.get("reason") in ("budget", "hold"):
        return f"held: {h.get('detail')}"
    if h.get("reason") == "filler only":
        return "held: filler only"
    return f"{h.get('reason')}" + (f" ({h['detail']})" if h.get("detail") else "")


def _tag(row: dict) -> str:
    """`  roadmap: now (<item-id>)` for a row of a spec of a Now or Next item, else nothing (spec 245)."""
    return f"  roadmap: {row['roadmap']}" if row.get("roadmap") else ""


def _lease_hhmm(iso: object) -> str:
    when = dispatch_claims._naive(iso, ds.now())  # noqa: SLF001  (the claim store's own reading of a lease time)
    return when.strftime("%H:%M") if when else "--:--"


def _remote_lines(doc_slots: dict) -> list[str]:
    """`  remote: <claim_id> <item> (lease until HH:MM)` or `... landing <pr>` per claim, `  lease expired: <claim_id>` per lost one."""
    lines = []
    for r in doc_slots.get("remote") or []:
        if r["phase"] == "landing":
            lines.append(f"  remote: {r['claim_id']} {r['item']} landing {r.get('pr') or '-'}")
        else:
            lines.append(f"  remote: {r['claim_id']} {r['item']} (lease until {_lease_hhmm(r['lease_expires_at'])})")
    lines += [f"  lease expired: {e['claim_id']}" for e in doc_slots.get("expired") or []]
    return lines


def _slots_line(slots: dict) -> str:
    """`slots: 2 of 3 building, 3 landing` when a unit lands (#1033), else `slots: 2 of 3 in use`."""
    remote = slots.get("remote") or []
    landing = sum(1 for u in slots["units"] if u["phase"] in ("landing", "land")) + sum(1 for r in remote if r["phase"] == "landing")
    if not landing:
        return f"slots: {len(slots['units']) + len(slots['manual']) + len(remote)} of {slots['total']} in use"
    building = len(slots["units"]) + len(remote) - landing + len(slots["manual"])
    return f"slots: {building} of {slots['total']} building, {landing} landing"


def render_status(doc: dict, *, all_items: bool = False, width: int | None = None) -> str:
    """The status text (`dispatch_status_text.render`); without a `width` the terminal's (None off a terminal) fits the slot table."""
    import dispatch_status_text      # imports this module's helpers, so it is loaded on the first call
    return dispatch_status_text.render(doc, all_items=all_items, width=width if width is not None else dispatch_status_text.width())


# ---------------- plan (text) ----------------

def _flat(values: dict) -> list[tuple[str, object]]:
    """The leaf keys of the policy in file order (`budget.per_unit` is one leaf)."""
    out: list[tuple[str, object]] = []
    for key, value in values.items():
        if key in ("ready", "gates", "guard", "watchdog"):
            out += [(f"{key}.{k}", v) for k, v in value.items()]
        elif key == "budget":
            out += [(f"budget.{k}", value.get(k)) for k in ("mode", "usd_per_day", "usd_per_month", "tokens_per_day", "per_unit")]
            out += [(f"budget.plan.{k}", v) for k, v in (value.get("plan") or {}).items()]
        else:
            out.append((key, value))
    return out


def _value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, list):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_value(v)}" for k, v in value.items()) + "}"
    return str(value)


def _hint(hint: list[dict]) -> str:
    return " ".join(f"{h['day']} {'$?' if h.get('usd') is None else dispatch_gate.usd(h['usd'])}" for h in hint)


def render_plan(doc: dict) -> str:
    pol = doc["policy"]
    lines = [f"policy: {pol['file']}" if pol["file"] else f"policy: defaults (no {dispatch_policy.FILE})"]
    for key, value in _flat(pol["values"]):
        if key in pol["unset"]:
            lines.append(f"  {key}: unset (required by start and resume in mode cost) — last 7 days: {_hint(pol.get('usage_hint') or [])}")
            continue
        if value is None and key.startswith("budget."):
            # a daily USD limit is the way forward, so the deprecation note is for the policies that still lack it
            deprecated = key == dispatch_policy.TOKENS_KEY and "budget.usd_per_day" in pol["unset"]
            lines.append(f"  {key}: unset" + (" (deprecated)" if deprecated else ""))
            continue
        lines.append(f"  {key}: {_value(value)}" + (" (default)" if key in pol["defaulted"] else ""))
    if (doc.get("roadmap") or {}).get("note"):
        lines.append(f"note: {doc['roadmap']['note']}")
    t = doc["tokens"]
    lines += _budget_lines(doc)
    if (doc.get("plan") or {}).get("filler"):
        lines.append("filler: true")
    lines.append(f"tokens today: {_n(t['used'])} of {_n(t['limit']) if t['limit'] is not None else 'no limit set'}"
                 + (RAISED if t.get("raised") else ""))
    if t.get("unknown"):
        lines.append("usage unknown: " + ", ".join(t["unknown"]))
    if doc["starts"].get("text"):
        lines.append(f"no starts: {doc['starts']['text']}")
    lines += _remote_lines(doc["slots"])
    lines += [_held_line(m) for m in doc["slots"]["manual"]]
    lines.append(f"candidates ({len(doc['candidates'])}):")
    for c in doc["candidates"]:
        if c["verdict"] == "ready":
            verdict = "ready"
        elif c.get("reason") == "skipped":
            verdict = f"held: skipped: {c['detail']}" if c.get("detail") else "held: skipped"
        elif c.get("reason") in ("budget", "hold", "filler only"):
            verdict = _held_text(c)
        else:
            verdict = f"held: {c.get('reason')}" + (f" ({c['detail']})" if c.get("detail") else "")
        slot = f"slot {c['slot']}" + (" (filler)" if c.get("filler") else "") if c.get("slot") else ("queued" if c["verdict"] == "ready" else "-")
        lines.append(f"{c['item']}  {c['kind']}  {verdict}  {c.get('mode') or '-'}  {slot}  premise {c.get('premise') or '-'}  {c['title']}{_tag(c)}")
    for u in doc.get("unavailable") or []:
        lines.append(f"unavailable: {u['source']}: {u['error']}")
    return "\n".join(lines)


# ---------------- report ----------------

def _day_of(entry: dict) -> str:
    return str(entry.get("ended_at") or entry.get("started_at") or "")[:10]


def report_doc(slug: str, since_days: int = 7) -> dict:
    """Per local day (today and the `since_days - 1` days before), newest first; a day with nothing to report is left out."""
    st = ds.load(slug)
    cutoff = (ds.now().date() - dt.timedelta(days=max(since_days, 1) - 1)).isoformat()
    days: dict[str, dict] = {}

    def row(day: str) -> dict:
        return days.setdefault(day, {"day": day, "delivered": [], "escalated": [], "held": [], "tokens": 0, "usage_unknown": []})

    for h in st.get("history") or []:
        day = _day_of(h)
        if day < cutoff:
            continue
        if h.get("outcome") == "done":
            row(day)["delivered"].append({"item": h.get("item"), "unit": h.get("unit"), "pr": h.get("pr"), "tokens": h.get("tokens")})
        elif h.get("outcome") in ("escalated", "stuck"):
            row(day)["escalated"].append({"item": h.get("item"), "unit": h.get("unit"), "reason": h.get("reason")})
    for day, held in (st.get("days") or {}).items():
        if day >= cutoff:
            for item, reason in (held.get("held") or {}).items():
                row(day)["held"].append({"item": item, "reason": reason})
    for day, entry in (st.get("ledger") or {}).items():
        if day >= cutoff:
            units = entry.get("units") if isinstance(entry.get("units"), dict) else {}
            tokens = sum(int(v or 0) for v in units.values()) + int(entry.get("agent") or 0)
            if tokens or day in days:
                row(day)["tokens"] = tokens
    for r in dispatch_claims.records(slug):
        day = str(r.get("ended_at") or r.get("lease_expires_at") or "")[:10]
        if r.get("status") == "lost" and not r.get("stale_reported") and day >= cutoff:
            row(day)["usage_unknown"].append(str(r.get("unit")))
    return {"schema": SCHEMA, "days": [days[d] for d in sorted(days, reverse=True)]}


def render_report(doc: dict) -> str:
    if not doc["days"]:
        return "nothing to report"
    lines: list[str] = []
    for d in doc["days"]:
        lines.append(f"{d['day']}  delivered {len(d['delivered'])}  escalated {len(d['escalated'])}  held {len(d['held'])}  "
                     f"tokens {_n(d['tokens'])}" + (f"  usage unknown: {', '.join(d['usage_unknown'])}" if d.get("usage_unknown") else ""))
        lines += [f"  delivered {e['item']}  {e['unit']}  {e.get('pr') or '-'}  tokens {_n(e.get('tokens'))}" for e in d["delivered"]]
        lines += [f"  escalated {e['item']}  {e['unit']}: {_one_line(e.get('reason'))}" for e in d["escalated"]]
        lines += [f"  held {e['item']}: {e['reason']}" for e in d["held"]]
    return "\n".join(lines)


# ---------------- wait ----------------

def _event_line(e: dict) -> str:
    reason = _one_line(e.get("reason"))
    if e["kind"] == "red":
        return f"RED: {e.get('unit')} {e.get('item')} {e.get('pr') or '-'}: {reason}"
    return f"ESCALATED: {e.get('unit')} {e.get('item')}: {reason}"


GONE_LINE = "GONE: no dispatcher process runs (cplat dispatch start)"
GONE_AFTER = 60.0       # seconds without a loop during a drain that is not over (spec 302)
NO_LOOP_LINE = "no dispatcher loop runs for this repo (cplat dispatch start)"


def open_lines(slug: str) -> tuple[int, list[str]]:
    """(count, lines) of the units that run: `  <unit> <item> <phase> since HH:MM` per local unit, `  remote ... lease until HH:MM` per building claim."""
    running = _running(slug)
    remote = [r for r in remote_rows(slug) if r["phase"] == "building"]
    lines = [f"  {u['unit']} {u['item']} {_phase(u)} since {_hhmm(u.get('started_at'))}" for u in running]
    lines += [f"  remote {r['claim_id']} {r['item']} lease until {_lease_hhmm(r['lease_expires_at'])}" for r in remote]
    return len(running) + len(remote), lines


def _settle(repo: Path | str | None, slug: str) -> None:
    """Write the `drained` event of a drain that is over (spec 302); a failure goes to stderr, never up."""
    if repo is None:
        return
    try:
        dispatch_drain.settle(repo, slug)
    except Exception as e:  # noqa: BLE001  (a wait must not end on a failed settle)
        print(f"cplat: could not settle the drain: {e}", file=sys.stderr)


def _drain_gone(slug: str) -> bool:
    """A current drain that is not over while no loop holds the lock: the time the 60 s of the wait count."""
    drain = dispatch_drain.current(slug)
    return drain is not None and not drain.over_at and not ds.loop_alive(slug)


def check(slug: str, timeout: float | None = None, *, repo: Path | str | None = None,
          gone_for: float = 0.0) -> tuple[int | None, list[str]]:
    """One look at the state: (code, lines) when `wait` is done, (None, []) while it goes on. `timeout` is None until it ran out.
    With a `repo` the look settles a drain first; `gone_for` is how long no loop held the lock during a drain that is not over."""
    _settle(repo, slug)
    events = ds.events_unseen(slug, WAIT_EVENTS)
    if events:
        for e in events:
            ds.mark_seen(slug, e["seq"])
        return 1, [_event_line(e) for e in events]
    st = ds.load(slug)
    drain = dispatch_drain.current(slug, st)
    ended = [e.line for e in dispatch_drain.ended(slug, drain.since, st)] if drain else []
    alone = [] if ds.loop_alive(slug) else [NO_LOOP_LINE]
    if drain and drain.over_at:
        return 0, [f"IDLE: no unit runs, drained since {dispatch_drain.when(drain.over_at)}", *ended, *alone]
    running = _running(slug)
    remote = [r for r in remote_rows(slug) if r["phase"] == "building"]
    queued = (st.get("last_cycle") or {}).get("queue") or []
    if not running and not remote and not queued:
        return 0, ["IDLE: no unit runs and nothing ready is queued", *alone]
    if drain and gone_for >= GONE_AFTER:
        return 3, [GONE_LINE, *open_lines(slug)[1], *ended]
    if timeout is None:
        return None, []
    count, lines = open_lines(slug)
    return 2, [f"TIMEOUT: {count} unit(s) running after {timeout:g}s", *lines, *alone]


def wait_result(slug: str, timeout: float = 540, *, repo: Path | str | None = None, sleep: Callable[[float], None] = time.sleep,
                clock: Callable[[], float] = time.monotonic) -> tuple[int, list[str]]:
    """Wait for an unseen escalated/red event (exit 1), for nothing left to do or a drain that is over (exit 0), for `timeout`
    seconds (exit 2) or, with a `repo`, for 60 seconds without a dispatcher during a drain (exit 3)."""
    deadline = clock() + timeout
    gone_since: float | None = None
    while True:
        _settle(repo, slug)
        if _drain_gone(slug):
            gone_since = clock() if gone_since is None else gone_since
        else:
            gone_since = None
        gone_for = 0.0 if gone_since is None else clock() - gone_since
        code, lines = check(slug, repo=repo, gone_for=gone_for)
        if code is not None:
            return code, lines
        left = deadline - clock()
        if left <= 0:
            code, lines = check(slug, timeout, repo=repo, gone_for=gone_for)
            return code if code is not None else 2, lines
        sleep(min(POLL, left))


__all__ = ["budget_docs", "check", "cost_line", "no_starts_line", "plan_doc", "plan_line", "policy_doc", "render_plan", "render_report", "render_status", "report_doc",
           "slots_doc", "starts_doc", "status_doc", "tokens_doc", "wait_result"]
