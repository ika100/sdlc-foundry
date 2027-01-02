"""Spec 272: the text of `cplat dispatch status` (design.md "The view (text)").

  render(doc, *, all_items=False, width=None) -> str   header, slot table, queue, needs you, held, tail, today line (last)
  width() -> int | None                                terminal columns when stdout is a terminal, else None (test seam)

The text is built from the `status_doc` document only: it reads no file and calls no command. `width` None shortens nothing; a
number fits the name column of the slot table to it (never below 12 characters). The helpers of the older text (`plan_line`,
`cost_line`, `_hold_line`, `_slots_line`, `_remote_lines`, `_held_line`, `_tag`, `_one_line`) stay in `dispatch_view`.
"""
from __future__ import annotations

import re
import shutil
import sys

import dispatch_drain
import dispatch_platform
import dispatch_waiting
import host_load
from dispatch_view import (RAISED, _budget_lines, _held_line, _hhmm, _hold_line, _lease_hhmm, _n, _one_line, _remote_lines, _slots_line,
                           _tag)

QUEUE_LINES = 10
NAME_MIN = 12
HEAD = ["slot", "item", "name", "kind", "phase", "tasks", "since", "tokens", "last activity", "pr"]
NAME = HEAD.index("name")
_NEEDS_HELD = ("needs-decision", "stuck", "needs-approval")


def width() -> int | None:
    """The terminal columns when stdout is a terminal, else None."""
    return shutil.get_terminal_size().columns if sys.stdout.isatty() else None


def _cell(text: object) -> str:
    return " ".join(str(text if text not in (None, "") else "-").split())


def _pr(url: object) -> str:
    if not url:
        return "-"
    m = re.search(r"/pull/(\d+)", str(url))
    return f"#{m.group(1)}" if m else _cell(url)


def _starts(starts: dict) -> str:
    if starts.get("allowed"):
        return "starts: allowed"
    why = starts.get("why_not")
    if why in ("paused", "drain"):
        return "starts: paused" if why == "paused" else "starts: draining"
    return f"starts: held: {starts.get('text')}"


def _phase(u: dict) -> str:
    if u.get("paused_at"):
        at = u["paused_at"]
        return f"paused (phase {at['phase']}, checkpoint {(at['checkpoint'] or '-')[:7]})"
    return str(u["phase"])


def _activity(u: dict) -> str:
    if u.get("wait"):
        return f"waiting: {u['wait']}"
    if u.get("quiet_minutes") is not None:
        return f"quiet {u['quiet_minutes']} min"
    return _hhmm(u.get("last_activity"))


def _rows(slots: dict) -> list[tuple[list[str], str | None]]:
    """The cells of each table row with the log path of a quiet unit (the line that follows it)."""
    rows: list[tuple[list[str], str | None]] = []
    for u in slots["units"]:
        tasks = u.get("tasks")
        cells = [str(u["slot"]), _cell(u["item"]), _cell(u.get("title")), _cell(u["kind"]), _cell(_phase(u)),
                 f"{tasks['done']}/{tasks['total']}" if tasks else "-", _hhmm(u.get("since")), _n(u.get("tokens")),
                 _cell(_activity(u)), _pr(u.get("pr"))]
        rows.append((cells, u.get("log") if u.get("quiet_minutes") is not None else None))
    for r in slots.get("remote") or []:
        landing = r["phase"] == "landing"
        cells = ["remote", _cell(r["item"]), _cell(r.get("title")), _cell(r.get("kind")), "landing" if landing else "claimed", "-",
                 _lease_hhmm(r.get("claimed_at")), "-", f"lease until {_lease_hhmm(r.get('lease_expires_at'))}",
                 _pr(r.get("pr")) if landing else "-"]
        rows.append((cells, None))
    return rows


def _lines(rows: list[list[str]], name_w: int | None) -> list[str]:
    cells = [HEAD, *rows]
    if name_w is not None:
        cells = [[c if i != NAME or len(c) <= name_w else c[: name_w - 1] + "…" for i, c in enumerate(row)] for row in cells]
    widths = [max(len(row[i]) for row in cells) for i in range(len(HEAD))]
    return ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip() for row in cells]


def _table(slots: dict, columns: int | None) -> list[str]:
    rows = _rows(slots)
    if not rows:
        return []
    body = [cells for cells, _ in rows]
    lines = _lines(body, None)
    wide = max(len(ln) for ln in lines)
    if columns is not None and wide > columns:
        widest = max(len(c[NAME]) for c in [HEAD, *body])
        lines = _lines(body, max(NAME_MIN, widest - (wide - columns)))
    out = [lines[0]]
    for (_, log), line in zip(rows, lines[1:], strict=True):
        out.append(line)
        if log is not None:
            out.append(f"    log: {log}")
    return out


def _queue(doc: dict, all_items: bool) -> list[str]:
    if doc.get("last_cycle") is None:
        return ["queue: no cycle yet (cplat dispatch plan shows the candidates)"]
    waiting = doc.get("waiting") or []
    shown = waiting if all_items else waiting[:QUEUE_LINES]
    lines = [f"queue ({len(waiting)}):"]
    lines += [f"{w['position']}. {w['item']}  {w['kind']}  {_cell(w.get('title'))}  waits for: {w['waits_for']['text']}{_tag(w)}"
              for w in shown]
    if len(waiting) > len(shown):
        lines.append(f"  +{len(waiting) - len(shown)} more (cplat dispatch status --all)")
    return lines


def _needs(doc: dict) -> list[str]:
    needs = doc.get("needs_you") or []
    if not needs:
        return ["needs you: nothing"]
    return [f"needs you ({len(needs)}):"] + [
        f"  {n['item']}  {n['kind']}  since {_lease_hhmm(n.get('since'))}  {_one_line(n.get('reason'))}  → {n['command']}"
        for n in needs]


def _titles(doc: dict) -> dict[str, str]:
    titles = {str(u["item"]): u["title"] for u in doc["slots"]["units"] if u.get("title")}
    titles.update({str(w["item"]): w["title"] for w in doc.get("waiting") or [] if w.get("title")})
    return titles


def _held_text(h: dict) -> str:
    reason, detail = h.get("reason"), h.get("detail")
    if reason == "hold":
        return str(detail)
    if reason == "skipped":
        return f"skipped ({detail})" if detail else "skipped"
    return f"{reason}" + (f" ({detail})" if detail else "")


def _held(doc: dict) -> list[str]:
    titles = _titles(doc)
    rows = [h for h in doc.get("held") or [] if h.get("reason") not in dispatch_waiting.QUEUED and h.get("reason") not in _NEEDS_HELD]
    return [f"held ({len(rows)}):"] + [
        f"  {h['item']}  {_cell(titles.get(str(h['item'])))}  held: {_held_text(h)}{_tag(h)}" for h in rows]


def _today(doc: dict) -> str:
    t, today = doc["tokens"], doc["today"]
    limit = _n(t["limit"]) if t["limit"] is not None else "no limit set"
    return (f"today ({t['day']}): delivered {today['delivered']} · escalated {today['escalated']} · "
            f"tokens {_n(t['used'])} of {limit}" + (RAISED if t.get("raised") else ""))


def _ship_line(ship: dict | None) -> list[str]:
    """Spec 270: `ship units: 1 of 3 (pace)`, only when the policy file sets `ship_slots`."""
    if not ship or not ship.get("configured"):
        return []
    return [f"ship units: {ship['running']} of {ship['total']}" + (" (pace)" if ship.get("cap_reason") == "pace" else "")]


def _host_line(host: dict | None) -> list[str]:
    """Spec 270: `host: load 3.2 of 12, 18.4 GiB free`, always (from the `host` object of the document)."""
    if not host:
        return []
    return [host_load.HostLoad(host["load"], host["max_load"], host["free_gib"], host["min_free_gib"]).line()]


def render(doc: dict, *, all_items: bool = False, width: int | None = None) -> str:
    loop = doc["loop"]
    head = f"dispatcher: {'running (pid ' + str(loop['pid']) + ')' if loop['running'] else 'not running'}"
    if doc["paused"]:
        head += f"  [{doc['paused']}]"
    if doc.get("drained_since"):
        head += f"  drained since {dispatch_drain.when(doc['drained_since'])}"
    hold = doc.get("release_hold")
    lines = [head, *([_hold_line(hold)] if hold else []), *_budget_lines(doc, notes=False)]
    lines += [_starts(doc["starts"]), _slots_line(doc["slots"])]
    idle = doc.get("idle")
    if idle:
        lines.append(f"idle: {idle['free']} of {idle['total']} slots free: {idle['text']}")
    lines += _ship_line(doc["slots"].get("ship"))
    lines += _host_line(doc.get("host"))
    lines += _table(doc["slots"], width)
    lines += _remote_lines(doc["slots"])
    lines += [_held_line(m) for m in doc["slots"]["manual"]]
    lines += _queue(doc, all_items)
    lines += _needs(doc)
    lines += _held(doc)
    escalated = doc.get("escalated") or []
    lines.append(f"escalated today ({len(escalated)}):")
    lines += [f"  {e['unit']}  {e['item']}  {e['label']}  {_one_line(e['reason'])}" for e in escalated]
    if doc.get("watchdog"):
        lines.append("watchdog: " + ", ".join(f"{w['kind']} {w['item']}" for w in doc["watchdog"]))
    lines += list(doc.get("warnings") or []) + list(doc.get("hints") or [])
    if doc["tokens"]["unknown"]:
        lines.append("usage unknown: " + ", ".join(doc["tokens"]["unknown"]))
    lines.append(f"last cycle: {doc['last_cycle'] or 'never'}")
    if doc.get("platform"):
        lines.append(dispatch_platform.line(doc["platform"]))
    lines.append(_today(doc))
    return "\n".join(lines)


__all__ = ["render", "width"]
