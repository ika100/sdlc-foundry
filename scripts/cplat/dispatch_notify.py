"""Spec 167: the dispatcher's inbox, its needs file, its notification pass and its daily digest (design.md "Needs",
"Notifications and digest").

  stuck_need(slug, unit, cause)        the `stuck` item of a unit that ended twice without finishing
  write_needs(slug, items, issues)     `needs.json`: today's `budget` item and the `stuck` items still open
  inbox(repo) -> doc                   `cplat needs` in repo scope, only the seven kinds the dispatcher cares about
  notify_pass(repo, slug, doc)         instant notifications for those kinds (`notify.process`) and the daily digest
  digest(slug, cfg, state, doc, when)  Delivered, Escalated, Held, Queue and Tokens since the last digest

Only `approve`, `answer`, `escalation`, `triage`, `budget` and `stuck` are ever notified: a unit that starts, lands or ends well
is no event. A repo linked to a system (`.platform-app.yml`) leaves the first four to the system's notifier (`cplat notify`).
"""
from __future__ import annotations

import datetime as dt
import functools
from pathlib import Path

import dispatch_state as ds
import needs
import notify
import notify_config
from core import PlatformError

KINDS = ("approve", "answer", "escalation", "triage", "budget", "stuck", "hold", "idle", "slow", "reminder", "drained")
SYSTEM_KINDS = ("budget", "stuck", "hold", "idle", "slow", "reminder", "drained")        # the kinds left to the dispatcher when the repo belongs to a system
APP_FILE = ".platform-app.yml"
NEEDS_DECISION = "needs-decision"


# ---------------- the needs file ----------------

def stuck_need(slug: str, unit: dict, cause: str = "environment", reason: str | None = None) -> dict:
    """The `stuck` item of `unit` (its unit file): the command that lets the dispatcher try the item again."""
    key = unit.get("key") or ds.unit_key(unit["unit"])
    issue = int(key.split("-", 1)[1]) if key.startswith("issue-") else None
    spec = None if issue else (unit.get("item") or key)
    log = unit.get("log") or ""
    return {"id": f"stuck:{slug}:{unit['unit']}", "kind": "stuck", "stage": "Build",
            "object": {"type": "run", "repo": slug, "spec": spec, "run_id": unit.get("run_id"), "issue": issue, "log": log,
                       "component": None, "version": None, "pr": None, "url": None},
            "since": unit.get("ended_at") or ds.now().astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "reason": reason or f"unit {unit['unit']} ended twice without finishing (cause {cause}); log: {log}",
            "command": f"gh issue edit {issue} --remove-label {NEEDS_DECISION}" if issue else f"cplat dispatch resume {spec}",
            "cwd_repo": slug, "consequence": {"log": log, "starts": int(unit.get("starts") or 2), "cause": cause}, "way_back": None}


def _stuck_open(slug: str, item: dict, issues: list[dict] | None, holds: dict) -> bool:
    """A stuck need stays while its item still carries `needs-decision` (an issue) or is still held (a spec)."""
    obj = item.get("object") or {}
    if obj.get("issue"):
        if issues is None:
            return True                                  # the issues could not be read: keep what is there
        for i in issues:
            if i.get("number") == obj["issue"]:
                return NEEDS_DECISION in {(lb.get("name") if isinstance(lb, dict) else lb) for lb in i.get("labels") or []}
        return False                                     # closed or gone
    unit = item["id"].split(":", 2)[-1]
    return ds.unit_key(unit) in holds or (obj.get("spec") or "") in holds


WATCHDOG_KINDS = ("idle", "slow")


def write_needs(slug: str, items: list[dict], issues: list[dict] | None = None, *,
                watchdog: list[dict] | None = None) -> list[dict]:
    """Write the repo's `needs.json` (`{"items": [...]}`) and return the items.

    `items` are what the cycle found now: today's `budget` item (when the limit is reached) and new `stuck` items. The `stuck`
    items already in the file stay while they are open (`issues` is the snapshot's open issues; None = unknown, keep them); a
    `budget` item of an earlier day, or one the cycle no longer reports, is resolved and dropped. `watchdog` are the open `idle`
    and `slow` items: None keeps those already in the file, a list replaces them."""
    given = {i["id"]: i for i in [*items, *(watchdog or [])]}
    old = ds.read_json(ds.needs_path(slug)) or {}
    holds = ds.load(slug)["steering"].get("holds") or {}
    kept = [i for i in old.get("items") or []
            if isinstance(i, dict) and i.get("id") not in given
            and ((i.get("kind") == "stuck" and _stuck_open(slug, i, issues, holds))
                 or (watchdog is None and i.get("kind") in WATCHDOG_KINDS))]
    out = sorted([*kept, *given.values()], key=lambda i: i.get("since") or "")
    if out or old:
        ds.write_json(ds.needs_path(slug), {"items": out})
    return out


# ---------------- the inbox ----------------

def inbox(repo: Path) -> dict:
    """The needs document of the repo (`cplat needs` in repo scope) limited to the seven kinds."""
    doc = needs.collect_repo(Path(repo))
    doc["items"] = [i for i in doc.get("items") or [] if i.get("kind") in KINDS]
    return doc


# ---------------- the notification pass ----------------

def notify_kinds(repo: Path) -> tuple[str, ...]:
    return SYSTEM_KINDS if (Path(repo) / APP_FILE).is_file() else KINDS


def notify_path(slug: str) -> Path:
    return notify.state_path(f"dispatch-{ds.slug_dir(slug)}")


def notify_pass(repo: Path, slug: str, doc: dict | None = None, *, policy=None) -> None:
    """Instant notifications for the new items of `doc` (the inbox; read when None), the reminders of open escalation and stuck
    needs, the notice of a drain that is over, quiet hours kept (idle, slow, reminder and drained are delayed, the rest held),
    and the daily digest."""
    import dispatch_drain
    import dispatch_policy
    import dispatch_watchdog
    cfg = notify_config.load()
    doc = doc if doc is not None else inbox(repo)
    if policy is None:
        try:
            policy = dispatch_policy.load(Path(repo))
        except PlatformError:
            policy = None
    kinds = notify_kinds(repo)
    path = notify_path(slug)
    due = dispatch_watchdog.reminders(slug, doc, kinds, dispatch_watchdog.settings(policy), cfg, notify.load_state(path) or {}, ds.now())
    drained = dispatch_drain.notice_item(slug)
    full = {**doc, "items": [*(doc.get("items") or []), *due, *([drained] if drained else [])]}
    notify.process(cfg, {"needs": full}, path, kinds=kinds, digest=functools.partial(digest, slug),
                   defer=("idle", "slow", "reminder", "drained"))


def notify_hold(repo: Path, slug: str, key: str) -> dict:
    """Notify the caller hold of `key` (spec 264) through the dispatcher's notify state, limited to that item. Returns the outcome
    of the hold's id (see `notify.process`); empty when the item has no hold now (the pass then only resolves its old records)."""
    import dispatch_hold
    scope = f"hold:{slug}:{key}:"
    doc = {"needs": {"items": dispatch_hold.items(slug)}}
    out = notify.process(notify_config.load(), doc, notify_path(slug), kinds=("hold",), scope=scope)
    return next(iter(out.values()), {})


# ---------------- the digest ----------------

def _after(when: str | None, last: dt.datetime | None) -> bool:
    at = notify._parse(when)
    return last is None or (at is not None and at > last)


def _totals(ledger: dict) -> dict[str, int]:
    return {day: sum(int(v or 0) for v in (rec.get("units") or {}).values()) + int(rec.get("agent") or 0)
            for day, rec in ledger.items() if isinstance(rec, dict)}


def _sections(st: dict, last: dt.datetime | None, seen: dict) -> tuple[dict[str, list[str]], int]:
    history = [h for h in st.get("history") or [] if _after(h.get("ended_at"), last)]
    delivered = [f"{h.get('unit')} {h.get('item')}" + (f" {h['pr']}" if h.get("pr") else "")
                 for h in history if h.get("outcome") == "done"]
    escalated = [f"{h.get('unit')} {h.get('item')}: {h.get('reason') or h.get('outcome')}"
                 for h in history if h.get("outcome") in ("escalated", "stuck")]
    escalated += [f"{e.get('unit')} {e.get('item')}: {e.get('reason') or e.get('kind')}"
                  for e in st.get("events") or []
                  if e.get("kind") == "stuck" and _after(e.get("at"), last)
                  and not any(h.get("unit") == e.get("unit") and h.get("outcome") in ("escalated", "stuck") for h in history)]
    cycle = st.get("last_cycle") or {}
    callers = (st.get("steering") or {}).get("caller_holds") or {}
    shown = {name for key in callers for name in (key, ds.item_of(key))}
    held = [f"{ds.item_of(key)}: {entry.get('reason')}" for key, entry in callers.items()]
    held += [f"{h.get('item')}: {h.get('reason')}" + (f" ({h['detail']})" if h.get("detail") else "")
             for h in cycle.get("held") or [] if h.get("item") not in shown and h.get("reason") != "hold"]
    queue = [f"{q.get('item')} ({q.get('kind')}, {q.get('mode')})" for q in cycle.get("queue") or []]
    booked = sum(max(0, total - int(seen.get(day) or 0)) for day, total in _totals(st.get("ledger") or {}).items())
    tokens = max(booked, sum(int(h.get("tokens") or 0) for h in history))      # the history covers units the ledger lost (pruned)
    import dispatch_watchdog
    watchdog = dispatch_watchdog.digest_lines(st, last, ds.now())          # digest_text adds the "- "
    return {"Delivered": delivered, "Escalated": escalated, "Held": held, "Queue": queue, "Watchdog": watchdog}, tokens


def digest_text(slug: str, last: dt.datetime | None, seen: dict | None = None) -> tuple[str | None, dict[str, int]]:
    """(the digest body, the ledger totals it covers); the body is None when every section is empty and no tokens were used."""
    totals = _totals(ds.load(slug)["ledger"])
    sections, tokens = _sections(ds.load(slug), last, seen or {})
    if not tokens and not any(sections.values()):
        return None, totals
    lines: list[str] = []
    for head, entries in sections.items():
        if entries:
            lines += [f"{head}:", *[f"- {e}" for e in entries]]
    lines.append(f"Tokens: {tokens:,}")
    return "\n".join(lines), totals


def digest(slug: str, cfg: notify_config.Config, state: dict, doc: dict, when: dt.datetime) -> None:
    """Send the daily digest on every digest channel (slack, email); sets `last_digest` when one went out."""
    body, totals = digest_text(slug, notify._parse(state.get("last_digest")), state.get("ledger_seen"))
    if body is None:
        return
    sent = False
    for channel in notify_config.digest_channels(cfg):
        try:
            if channel == "slack":
                sent = notify._slack(cfg, f"*Digest {slug}*\n{body}") or sent
            elif cfg.email.get("host") and cfg.email.get("to") and cfg.email.get("from"):
                notify.send_mail(cfg, f"[sdlc-foundry] digest {slug}", body + "\n")
                sent = True
        except Exception as e:  # noqa: BLE001
            notify._log(f"digest on {channel} failed: {e}")
    if sent:
        state["last_digest"] = notify._iso(when)
        state["ledger_seen"] = totals


__all__ = ["KINDS", "digest", "digest_text", "inbox", "notify_hold", "notify_kinds", "notify_pass", "stuck_need", "write_needs"]
