"""Spec 167: one scheduling pass of the dispatcher and its read-only twin for `cplat dispatch plan` (design.md "Units", "Budget").

  run_cycle(repo, policy, *, max_age=0, announce=None) -> CycleResult   observe and act on the units, book tokens, read the backlog,
                                                                      fill the free slots, write the needs, notify
  preview(repo, policy) -> list[dict]                                  the ready queue in `plan`'s order for `cplat next` (spec 193):
                                                                      no write, no agent call, no booking
  evaluate(repo, policy, *, max_age=0) -> dict                        the `plan --json` document: the same decisions, no write to
                                                                      GitHub, branches, worktrees or claims

Both share `_schedule`: the ready items in order take the free slots one by one (a ship candidate first meets ship-busy, overlaps and
the daily USD reservation of `dispatch_slots.ShipSlots`, up to `ship_slots` units at once, then a free slot; then the host check
(spec 270: a busy host holds the first start as `host busy`, the later ones queue); then the premise check of an issue, the
mode check of a spec, then `start`); `evaluate` only records what would happen. Whether anything starts comes from `dispatch_gate.gate`
(paused, drain, the plan pace, the USD and token caps, usage unknown); under a hold no agent call is made and the ready items are
held as `budget`. The pace band caps the running units. Agent usage is booked right after each call and the gate asked again, so a
cap also stops the calls. In the filler window, when no regular item is ready, the filler queue (filler-only items, filler tasks,
retro drafts) takes the free slots. Everything the cycle remembers is in `state.json` and the unit files.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

import dispatch_agent
import dispatch_backlog
import dispatch_budget
import dispatch_claims
import dispatch_drain
import dispatch_filler
import dispatch_gate
import dispatch_leftovers
import dispatch_notify
import dispatch_ready
import dispatch_remote
import dispatch_slots
import dispatch_stops
import dispatch_waits
import run_slot
import dispatch_state as ds
import dispatch_units as du
import dispatch_view
import dispatch_waiting
import host_load
import dispatch_watchdog
import spec as specmod
from core import PlatformError

SCHEMA = 1

_announced = False        # the `adopted <unit>` lines are printed by the first cycle of a process


@dataclass
class CycleResult:
    lines: list[str] = field(default_factory=list)        # the action lines `cplat dispatch start` prints
    why_not: str | None = None                            # paused | drain | daily budget reached | usage unknown
    started: list[str] = field(default_factory=list)      # the units started in this cycle
    queue: list[dict] = field(default_factory=list)       # ready items without a slot: {item, kind, mode}
    held: list[dict] = field(default_factory=list)        # held items: {item, reason, detail}
    unavailable: dict[str, str] = field(default_factory=dict)
    waiting: list[dict] = field(default_factory=list)     # the queue in processing order with the reason each waits (spec 272)
    titles: dict[str, str] = field(default_factory=dict)  # item -> title of every candidate of the pass
    ship: dict = field(default_factory=dict)              # `slots.ship` of the cycle (dispatch_slots.ShipSlots.doc)


@dataclass
class Entry:
    v: dispatch_ready.Verdict
    mode: str | None = None
    filler: bool = False                # a filler start (spec 210)
    slot: int | None = None
    premise: str | None = None          # holds | resolved | unchecked (issues), None for a spec
    started: bool = False
    closed: bool = False                # an issue the premise check closed as stale
    wait: dispatch_waiting.Wait | None = None    # why it did not start (spec 272)
    scheduled: bool = False             # made from the ordered ready items of `_schedule`


@dataclass
class Schedule:
    entries: list[Entry]
    lines: list[str] = field(default_factory=list)
    why_not: str | None = None
    why_text: str | None = None
    started: list[str] = field(default_factory=list)
    closed: bool = False
    gate: dispatch_gate.Gate | None = None
    unavailable: dict[str, str] = field(default_factory=dict)
    declined: list[str] = field(default_factory=list)      # items a starter declined (spec 265): still ready, no slot used
    ships: dispatch_slots.ShipSlots | None = None          # the ship holders after the pass (spec 270)
    host_busy: str | None = None                           # the detail when a start was held for the host (spec 270)


class _Host:
    """The host reading of one pass (spec 270, AC-270.11): read the first time it is asked, never when no start is due. `hold`
    holds the next start as `host busy` once and then keeps every later start of the pass in the queue."""

    def __init__(self, policy) -> None:
        self.policy = policy
        self.detail: str | None = None
        self.read = False
        self.held = False                  # a candidate of this pass was held for the host

    def hold(self, v: dispatch_ready.Verdict, e: Entry) -> bool:
        """True when this start must not go ahead; `e` is then held (the first time) or left in the queue."""
        if not self.read:
            self.read = True
            self.detail = host_load.read(self.policy).busy()
        if self.detail is None:
            return False
        e.wait = dispatch_waiting.host_busy(self.detail)
        if not self.held:
            self.held = True
            e.v = _held(v, "host busy", self.detail)
        return True


def _first(error: object) -> str:
    return (str(error).splitlines() or [""])[0]


# ---------------- slots and the reasons not to start ----------------

def effective_slots(state: dict, policy) -> int:
    """The `slots` override of `cplat dispatch slots`, else the policy's."""
    n = (state.get("steering") or {}).get("slots")
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else int(policy.values["slots"])


def free_numbers(running: list[dict], total: int) -> list[int]:
    """The slot numbers a start can take: the lowest numbers no running unit holds, as many as `total` minus the units that occupy
    a slot (a landing unit does not, up to `total` of them; #1033)."""
    used = {int(u.get("slot") or 0) for u in running}
    out: list[int] = []
    n = 0
    while len(out) < max(0, total - du.occupied(running, total)):
        n += 1
        if n not in used:
            out.append(n)
    return out


def _running(units: list[dict]) -> list[dict]:
    return [u for u in units if u.get("status") not in du.ENDED]


def _manual(slug: str) -> list[dict]:
    """Placeholder rows (no slot number) for the manual `cplat headless` runs that hold a slot of the pool (spec 184)."""
    return [{} for h in run_slot.holders(slug) if h.unit is None]


def _usage_now(slug: str, before: dispatch_budget.Usage) -> dispatch_budget.Usage:
    """Today's booked usage with the unknown units of the pass's first booking."""
    now = dispatch_budget.usage_today(slug)
    return replace(now, unknown=before.unknown, unknown_usd=before.unknown_usd)


# ---------------- the candidates ----------------

def _judge(repo: Path, slug: str, policy, snap, state: dict, units: list[dict], gate: dispatch_gate.Gate):
    """(the regular ready verdicts in the order they take slots, the held verdicts in the order of the candidates, the filler-only
    verdicts that are ready in the filler window)."""
    cands = dispatch_backlog.candidates(snap, policy)
    verdicts = dispatch_ready.judge(cands, snap, state, units, policy, slug=slug, shape=specmod.repo_shape(repo),
                                    remote=dispatch_claims.held_keys(slug))
    ready = [v for v in verdicts if v.ready]
    pins = (state.get("steering") or {}).get("pinned") or []
    ordered = dispatch_ready.order(ready, policy.values["priority"], pins)
    regular, filler, filler_held = dispatch_filler.split(policy, ordered, gate.filler, pins)
    return regular, [v for v in verdicts if not v.ready] + filler_held, filler


def _entry(v: dispatch_ready.Verdict, scheduled: bool = False) -> Entry:
    fix = v.cand.kind == "fix"
    return Entry(v, mode="single" if fix else None, premise="unchecked" if fix else None, scheduled=scheduled)


def _hold(sched: Schedule) -> dispatch_waiting.Wait | None:
    """The start hold of the schedule at this moment (paused and drain included), as a waits-for."""
    return dispatch_waiting.line(sched.why_not, sched.why_text) if sched.why_not else None


def _held(v: dispatch_ready.Verdict, reason: str, detail: str | None) -> dispatch_ready.Verdict:
    return replace(v, verdict="held", reason=reason, detail=detail, approve=None)


def _marker_seen(row: dict, state: dict | None = None) -> bool:
    """The issue was closed as stale once and is open again, so it is never closed as stale again. Two sources: the number
    in `state.json` (kept when the dispatcher closes it; survives a removed label) and the stale marker in its comments."""
    if int(row.get("number") or 0) in ((state or {}).get("stale_closed") or []):
        return True
    return any(du.STALE_MARK in str(c.get("body") or "") for c in row.get("comments") or [] if isinstance(c, dict))


# ---------------- the scheduling pass ----------------

def _band(state: dict, policy, gate: dispatch_gate.Gate) -> int:
    """The slots the pace band allows: the override or the policy's, capped by the band's `max_running`."""
    total = effective_slots(state, policy)
    return total if gate.max_running is None else min(total, gate.max_running)


def _ship_hold(slug: str, policy, state: dict, usage, ships: dispatch_slots.ShipSlots,
               v: dispatch_ready.Verdict) -> tuple[dispatch_ready.Verdict, dispatch_waiting.Wait | None] | None:
    """The hold of a ship candidate (spec 270) and what it waits for: `ship-busy` at the cap, `overlaps` with a holder's plan files,
    `budget` when the daily USD limit cannot cover one more unit; None when it may start."""
    if (busy := ships.busy()) is not None:
        items = ", ".join(ds.item_of(ds.unit_key(n)) if "." in n else n for n in busy.split(", "))
        return dispatch_ready.hold_ship_busy(v, busy), dispatch_waiting.ship_busy(items)
    if (over := ships.overlap(dispatch_slots.candidate_files(v.cand))) is not None:
        held = dispatch_ready.hold_overlaps(v, over)
        return held, dispatch_waiting.held(held)
    if (short := dispatch_slots.budget_short(slug, policy, state, usage, ships)) is not None:
        return _held(v, "budget", short), None
    return None


def _schedule(repo: Path, slug: str, policy, snap, state: dict, units: list[dict], ordered: list, held: list, usage, *,
              act: bool, gate: dispatch_gate.Gate, filler: list | None = None, starter=None, limit: int | None = None) -> Schedule:
    """Fill the free slots with the ready items in order. `act` False only records the decisions (`plan`). `starter` replaces
    `dispatch_units.start` (spec 265: the claim command hands the item to a remote slot); a start it declines keeps the item ready
    and the slot free. `limit` ends the pass after that many starts. The filler queue runs only with the default starter."""
    custom = starter is not None
    starter = starter or du.start
    sched = Schedule([], gate=gate)
    running = _running(units) + _manual(slug) + dispatch_claims.slot_rows(slug)
    free = free_numbers(running, _band(state, policy, gate))
    ships = dispatch_slots.build(repo, slug, policy, state, units, gate)
    sched.ships = ships
    sched.why_not, sched.why_text = gate.why_not, gate.text
    rows = {int(r["number"]): r for r in snap.issues}
    host = _Host(policy)

    def stop() -> None:
        sched.gate = dispatch_gate.gate(slug, policy, state, _usage_now(slug, usage))
        sched.why_not, sched.why_text = sched.gate.why_not, sched.gate.text

    for i, v in enumerate(ordered):
        if limit is not None and len(sched.started) >= limit:
            sched.entries += [replace(_entry(x, True), wait=_hold(sched) or dispatch_waiting.fallback(x.cand.kind))
                              for x in ordered[i:]]
            break
        e = _entry(v, True)
        sched.entries.append(e)
        cand = v.cand
        e.wait = _hold(sched)
        if sched.why_not not in (None, dispatch_gate.PAUSED, dispatch_gate.DRAIN):
            e.v = _held(v, "budget", sched.why_text)         # a budget hold: nothing starts and no agent is asked
            continue
        if cand.kind == "ship" and (hold := _ship_hold(slug, policy, state, usage, ships, v)) is not None:
            e.v = hold[0]
            e.wait = e.wait or hold[1]
            continue
        if sched.why_not is None and not free:
            total = effective_slots(state, policy)
            e.wait = dispatch_waiting.no_slot(gate, total, len(free_numbers(running, total)))
            if gate.first_reading:
                e.v = _held(v, "budget", dispatch_gate.FIRST_READING_HELD)
            elif gate.new_reading:
                e.v = _held(v, "budget", dispatch_gate.NEW_READING_HELD)
            continue                                       # no free slot: it queues
        if sched.why_not is not None:
            continue                                        # paused or draining: nothing starts and no agent is asked
        if host.hold(v, e):
            sched.host_busy = host.detail
            continue                                        # a busy host: the first is held, the rest queue; no agent is asked
        if cand.kind == "fix":
            row = rows.get(int(cand.number))
            if row is not None and not _marker_seen(row, state):
                res = dispatch_agent.premise(repo, row, snap.main_sha or "")
                dispatch_budget.book_agent(slug, res.get("tokens"), res.get("cost_usd"), res.get("model"))
                e.premise = res["verdict"]
                if res["verdict"] == "resolved" and res.get("evidence"):
                    if act:
                        sched.lines += du.close_stale(repo, slug, int(cand.number), res["evidence"], str(res.get("why") or ""))
                        sched.closed = True
                    else:
                        e.v = dispatch_ready.hold_stale(v, res["evidence"])
                    e.closed = act
                    continue
        else:
            res = dispatch_agent.mode(repo, dispatch_backlog.as_spec(cand.spec))
            dispatch_budget.book_agent(slug, res.get("tokens"), res.get("cost_usd"), res.get("model"))
            e.mode = res["mode"]
        stop()                                              # the agent call itself may have reached a cap
        if sched.why_not is not None:
            e.v = _held(v, "budget", sched.why_text)
            e.wait = _hold(sched)
            continue
        if act and (ds.load(slug).get("steering") or {}).get("paused"):
            sched.why_not, sched.why_text = dispatch_gate.PAUSED, dispatch_gate.PAUSED   # #858: paused while this cycle read the backlog
            e.wait = _hold(sched)
            continue
        e.wait = dispatch_waiting.fallback(cand.kind)       # stays when the start does not happen
        slot = free[0]
        if act:
            try:
                start = starter(repo, slug, cand, e.mode or "single", slot, policy)
            except PlatformError as err:
                sched.lines.append(f"could not start {cand.item}: {_first(err)}")
                continue
            sched.lines += start.lines
            if start.declined:
                sched.declined.append(cand.item)
                continue
            if start.held:
                e.v = _held(v, start.held, start.detail)
                e.wait = dispatch_waiting.held(e.v) or e.wait
                continue
            if start.unit is None or start.unit.get("status") in du.ENDED:
                continue                                    # it ended at once (its escalation is in the lines): the slot is free
            e.started = True
            e.wait = None
            sched.started.append(start.unit["unit"])
        free.pop(0)
        e.slot = slot
        if cand.kind == "ship":
            ships.take(cand.item, dispatch_slots.candidate_files(cand))
    if not custom and gate.filler and sched.why_not is None and not any(e.v.ready for e in sched.entries):
        _fill(repo, slug, policy, snap, state, units, filler or [], free, ships, usage, sched, act=act, host=host)
    else:
        only = dispatch_waiting.Wait("checks", "filler-only", "filler only")
        sched.entries += [Entry(v, mode="single", filler=True, wait=_hold(sched) or only)
                          for v in filler or []]       # they wait for the window to be free
    sched.entries += [replace(_entry(v), wait=_hold(sched) or dispatch_waiting.held(v)) for v in held]
    return sched


def _fill(repo: Path, slug: str, policy, snap, state: dict, units: list[dict], filler_only: list, free: list[int],
          ships: dispatch_slots.ShipSlots, usage, sched: Schedule, *, act: bool, host: _Host | None = None) -> None:
    """The filler window with no regular item ready: filler-only items, then filler tasks, then a retro draft take the free slots.
    No premise or mode call is made; every start is marked filler. A busy host (the reading of the pass) starts none."""
    host = host or _Host(policy)
    window = ((sched.gate.plan or {}).get("seven_day") or {}).get("resets_at")
    if act:
        dispatch_filler.window_rollover(slug, window)
        state = ds.load(slug)
    first = [Entry(v, mode="single", filler=True) for v in filler_only]
    try:
        cands = dispatch_filler.extra(repo, slug, policy, snap, state, window, want_drafts=False)
        if free and len(free) > len(first) + len(cands):
            cands = dispatch_filler.extra(repo, slug, policy, snap, state, window, want_drafts=True)
    except PlatformError as err:
        sched.unavailable["retro"] = _first(err)
        cands = []
    entries = first + [Entry(dispatch_ready.Verdict(c, "ready"), mode="single", filler=True) for c in cands]
    for e in entries:
        sched.entries.append(e)
        cand = e.v.cand
        if cand.kind == "ship" and (hold := _ship_hold(slug, policy, state, usage, ships, e.v)) is not None:
            e.v = hold[0]
            e.wait = hold[1]
            continue
        if not free:
            e.wait = dispatch_waiting.no_slot(sched.gate, effective_slots(state, policy), 0)
            continue                                        # no free slot: it queues
        if host.hold(e.v, e):
            sched.host_busy = host.detail
            continue
        if act and (ds.load(slug).get("steering") or {}).get("paused"):
            sched.why_not, sched.why_text = dispatch_gate.PAUSED, dispatch_gate.PAUSED   # #858
            e.wait = _hold(sched)
            break
        e.wait = dispatch_waiting.fallback(cand.kind)
        slot = free[0]
        if act:
            try:
                start = du.start(repo, slug, cand, "single", slot, policy, filler=True)
            except PlatformError as err:
                sched.lines.append(f"could not start {cand.item}: {_first(err)}")
                continue
            sched.lines += start.lines
            if start.held:
                e.v = _held(e.v, start.held, start.detail)
                e.wait = dispatch_waiting.held(e.v) or e.wait
                continue
            if start.unit is None or start.unit.get("status") in du.ENDED:
                continue
            e.started = True
            e.wait = None
            sched.started.append(start.unit["unit"])
            _remember(slug, cand, start.unit["unit"])
        free.pop(0)
        e.slot = slot
        if cand.kind == "ship":
            ships.take(cand.item, dispatch_slots.candidate_files(cand))


def _remember(slug: str, cand, unit: str) -> None:
    """`state.filler`: the filler tasks and drafts started in this weekly window."""
    def go(st: dict) -> None:
        f = st.setdefault("filler", {})
        if cand.kind == "task":
            f.setdefault("tasks", {})[cand.title] = unit
        elif cand.kind == "draft":
            f.setdefault("drafts", []).append(unit)
    if cand.kind in du.FILLER:
        ds.update(slug, go)


# ---------------- one cycle ----------------

def _key(unit: dict) -> str:
    return str(unit.get("key") or ds.unit_key(str(unit.get("unit") or "")))


def _settle_units(repo: Path, slug: str, policy, lines: list[str], needs: list[dict]) -> None:
    """Steering and the ends of units: flags for a pause, resume of paused units first, then observe and act on each unit."""
    state = ds.load(slug)
    paused = (state.get("steering") or {}).get("paused")
    skipped = (state.get("steering") or {}).get("skipped") or {}
    units = du.adopt(repo, slug)
    if paused == "pause":
        du.pause_flags(units)
    else:
        du.clear_flags([u for u in units if u.get("status") in ("starting", "running")])
    order = sorted(units, key=lambda u: 0 if u.get("status") == "paused" else 1)       # paused units come first after `resume`
    total = effective_slots(state, policy)
    landing = [sum(1 for u in units if u.get("status") not in du.ENDED and du.is_landing(u))]     # #1622: at most `slots` land at once

    def land_room() -> bool:
        if landing[0] >= total:
            return False
        landing[0] += 1
        return True

    for u in order:
        try:
            if u.get("status") == "paused":
                if paused is None and _key(u) not in skipped:       # #858: a skipped item's unit stays paused until `resume <item>`
                    step = du.resume_paused(repo, slug, u, policy)
                else:
                    continue
            else:
                if paused == "pause" and du.observe(repo, slug, u).state == "restart":
                    continue                                # nothing is started again while paused
                step = du.advance(repo, slug, u, policy, land_room=land_room)
                now = ds.read_unit(u["worktree"]) or u
                if paused is None and now.get("status") == "paused" and _key(now) not in skipped:
                    step.lines += du.resume_paused(repo, slug, now, policy).lines
        except PlatformError as err:
            lines.append(f"error {u.get('unit')}: {_first(err)}")
            continue
        lines += step.lines
        needs += step.needs


def run_cycle(repo: Path | str, policy, *, max_age: int = 0, announce: bool | None = None) -> CycleResult:
    """One scheduling pass. `max_age` is how old (seconds) a cached backlog snapshot may be: 0 reads GitHub again (`--once`); the loop
    passes 300. `announce` prints `adopted <unit> (pid N)` for the live units of a former dispatcher (default: the first cycle of
    this process)."""
    global _announced
    repo = Path(repo)
    slug = ds.slug_of(repo)
    out = CycleResult()
    if announce is None:
        announce = not _announced
    _announced = True
    if announce:
        out.lines += du.adopted_lines(du.adopt(repo, slug))
    prev_read = (ds.load(slug).get("last_cycle") or {}).get("read_at")
    new_needs: list[dict] = []
    _settle_units(repo, slug, policy, out.lines, new_needs)
    for step in (dispatch_remote.expire(repo, slug), dispatch_remote.advance_landings(repo, slug)):
        out.lines += step.lines
        new_needs += step.needs
    usage = dispatch_budget.book(slug, ds.all_units(slug))
    snap = dispatch_backlog.snapshot(repo, slug, max_age=max_age, fetch=True)
    out.unavailable = dict(snap.unavailable)
    out.lines += du.cleanup(repo, slug, snap.read_at)
    out.lines += dispatch_leftovers.sweep(repo, slug)     # #1899: containers and empty temp folders of ended runs
    units = ds.all_units(slug)
    _clear_merged_holds(slug, snap)
    state = ds.load(slug)
    gate = dispatch_gate.gate(slug, policy, state, usage)
    ordered, held, filler = _judge(repo, slug, policy, snap, state, units, gate)
    sched = _schedule(repo, slug, policy, snap, state, units, ordered, held, usage, act=True, gate=gate, filler=filler)
    out.unavailable.update(sched.unavailable)
    out.lines += sched.lines
    out.started = sched.started
    out.why_not = sched.why_not
    out.ship = sched.ships.doc() if sched.ships else {}
    if sched.why_text:
        out.lines.append(f"no starts: {sched.why_text}")
    if sched.host_busy:
        out.lines.append(f"no starts: host busy ({sched.host_busy})")
    if sched.closed:
        ds.update(slug, lambda st: st.__setitem__("snapshot", {}))      # the closed issue must not come back from the cache
    out.queue = [{"item": e.v.item, "kind": e.v.cand.kind, "mode": e.mode, **_roadmap_tag(e.v.cand)} for e in sched.entries
                 if e.v.ready and not e.started and not e.closed]
    out.held = [{"item": e.v.item, "reason": e.v.reason, "detail": e.v.detail, **_roadmap_tag(e.v.cand)} for e in sched.entries
                if not e.v.ready]
    pins = (state.get("steering") or {}).get("pinned") or []
    for e in sched.entries:
        e.wait = e.wait or dispatch_waiting.fallback(e.v.cand.kind)          # a queued entry always has a reason
    out.waiting = [dispatch_waiting.doc(e, i) for i, e in
                   enumerate(dispatch_waiting.queue(sched.entries, policy.values["priority"], pins), 1)]
    out.titles = {e.v.item: e.v.cand.title for e in sched.entries}
    final = ds.all_units(slug)
    _record(slug, snap, final, policy, out)
    needs = dispatch_gate.gate(slug, policy, ds.load(slug), _usage_now(slug, usage)).needs
    fresh = snap.read_at != prev_read and "issues" not in snap.unavailable
    wd = None
    try:
        wd = dispatch_watchdog.check(repo, slug, policy, out, gate, final)
    except Exception as err:  # noqa: BLE001  the watchdog only reports; it never stops the dispatcher
        print(f"watchdog failed: {_first(err)}", file=sys.stderr)
    dispatch_notify.write_needs(slug, needs + new_needs, snap.issues if fresh else None, watchdog=wd)
    try:
        dispatch_drain.settle(repo, slug)
    except Exception as err:  # noqa: BLE001  a failing drain event never stops the dispatcher
        print(f"drain event failed: {_first(err)}", file=sys.stderr)
    try:
        inbox = dispatch_notify.inbox(repo)
        _record_needs(slug, inbox)
        dispatch_stops.record(repo, slug, inbox)
        dispatch_notify.notify_pass(repo, slug, inbox, policy=policy)
    except Exception as err:  # noqa: BLE001  a failing notification never stops the dispatcher
        print(f"notify failed: {_first(err)}", file=sys.stderr)
    return out


def _need_item(obj: dict) -> str:
    """`#<n>` for an issue, `spec-<NNN>` for a spec, else `-`."""
    if obj.get("issue"):
        return f"#{obj['issue']}"
    m = re.search(r"\d+", str(obj.get("spec") or ""))
    return f"spec-{int(m.group()):03d}" if m else "-"


def _record_needs(slug: str, inbox: dict) -> None:
    """`last_cycle.needs`: the inbox items of the pass, compact (the view merges them with what is local and fresher)."""
    items = []
    for i in inbox.get("items") or []:
        row = {"item": _need_item(i.get("object") or {}), "kind": i.get("kind"), "since": i.get("since"), "reason": i.get("reason"),
               "command": i.get("command")}
        cause = i.get("cause") or (i.get("consequence") or {}).get("cause")
        if cause:
            row["cause"] = cause
        questions = [{"key": q.get("key"), "answered": bool(q.get("answered"))} for q in i.get("questions") or [] if isinstance(q, dict)]
        if questions:
            row["questions"] = questions
        items.append(row)
    ds.update(slug, lambda st: st.setdefault("last_cycle", {}).__setitem__("needs", items))


def _clear_merged_holds(slug: str, snap) -> None:
    """#1078: a spec hold (needs-decision, stuck) of a spec that is no longer draft, approved or building on main is moot: it merged
    elsewhere. Only a snapshot that read the specs counts."""
    if "specs" in snap.unavailable or "git" in snap.unavailable:
        return
    live = {r["key"] for r in snap.specs} | {r["key"] for r in snap.drafts}
    for key in list((ds.load(slug).get("steering") or {}).get("holds") or {}):
        if key.startswith("spec-") and key not in live:
            ds.resume_item(slug, key)


def _record(slug: str, snap, units: list[dict], policy, out: CycleResult) -> None:
    """`last_cycle` (queue, held, slots) and the day's held items, for `status`, `wait`, `report` and the digest."""
    day = ds.today()
    running = _running(units) + _manual(slug) + dispatch_claims.slot_rows(slug)

    def go(st: dict) -> None:
        total = effective_slots(st, policy)
        st["last_cycle"] = {"at": ds.stamp(), "read_at": snap.read_at, "queue": out.queue, "held": out.held,
                            "waiting": out.waiting, "titles": out.titles, "needs": (st.get("last_cycle") or {}).get("needs", []),
                            "slots": {"total": total, "running": len(running), "free": max(0, total - du.occupied(running, total)),
                                      "ship": out.ship}}
        if out.held:
            record = st["days"].setdefault(day, {"held": {}}).setdefault("held", {})
            for h in out.held:
                record[h["item"]] = h["reason"]
    ds.update(slug, go)
    try:
        dispatch_waits.observe(slug, out.held, ds.now())
    except Exception as err:  # noqa: BLE001  a wait that cannot be recorded never stops the dispatcher
        print(f"waits not recorded: {_first(err)}", file=sys.stderr)


# ---------------- the plan ----------------

def _candidate_doc(e: Entry) -> dict:
    v = e.v
    return {"item": v.item, "key": v.key, "kind": v.cand.kind, "title": v.cand.title, "verdict": v.verdict, "reason": v.reason,
            "detail": v.detail, "mode": e.mode, "slot": e.slot, "premise": e.premise, "approve": v.approve,
            "filler": e.filler, **_roadmap_tag(v.cand)}


def _roadmap_tag(cand) -> dict:
    """`{"roadmap": "now (<item-id>)"}` for a spec of a Now or Next item, else nothing (spec 245)."""
    return {"roadmap": f"{cand.roadmap['section']} ({cand.roadmap['item']})"} if cand.roadmap else {}


def _ref(key: str) -> str:
    """`#123` for `issue-123`, `spec 123` for `spec-123`."""
    return f"#{key[6:]}" if key.startswith("issue-") else f"spec {int(key[5:])}"


def preview(repo: Path | str, policy) -> list[dict]:
    """The ready candidates and the ship-busy holds of `plan` in its order, numbered from 1 (spec 193). It judges as `evaluate` does and
    applies the ship-busy rule of `_schedule`, but asks no agent, books no tokens and writes nothing (a snapshot cached for up to 300
    seconds, never fetched). `after` is the ref of the ship unit that runs or of the earlier ship candidate a ship waits for."""
    repo = Path(repo)
    slug = ds.slug_of(repo)
    units = ds.all_units(slug)
    gone = du.dead_escalating(repo, slug, units)     # #1329: a dead escalating unit holds nothing
    units = [u for u in units if u.get("unit") not in gone]
    snap = dispatch_backlog.snapshot(repo, slug, max_age=300, fetch=False)
    state = ds.load(slug)
    gate = dispatch_gate.gate(slug, policy, state, dispatch_budget.usage_today(slug))   # today's usage, booking nothing
    ordered, _held, _filler = _judge(repo, slug, policy, snap, state, units, gate)
    ships = dispatch_slots.build(repo, slug, policy, state, units, gate or dispatch_gate.Gate())
    out: list[dict] = []
    for v in ordered:
        cand = v.cand
        after = None
        if cand.kind == "ship":
            files = dispatch_slots.plan_files((getattr(cand, "spec", None) or {}).get("plan"))
            holder = ships.busy() or ships.overlap(files)
            if holder:
                name = holder.split(",")[0].split(":")[0].strip()
                after = _ref(ds.unit_key(name) if "." in name else name)
            else:
                ships.take(cand.item, files)
        out.append({"n": len(out) + 1, "key": cand.key, "item": cand.item, "ref": _ref(cand.key), "kind": cand.kind,
                    "title": cand.title, "spec": cand.spec_id, "tracks": list(cand.tracks), "after": after})
    return out


def evaluate(repo: Path | str, policy, *, max_age: int = 0) -> dict:
    """The document of `cplat dispatch plan --json`. It reads GitHub (a cached snapshot only when younger than `max_age` seconds),
    fetches nothing and writes nothing to GitHub, branches, worktrees or claims; it may make the premise and mode calls of the items
    that would start (cached and booked) and updates the local ledger."""
    repo = Path(repo)
    slug = ds.slug_of(repo)
    units = ds.all_units(slug)
    usage = dispatch_budget.book(slug, units)
    snap = dispatch_backlog.snapshot(repo, slug, max_age=max_age, fetch=False)
    state = ds.load(slug)
    gate = dispatch_gate.gate(slug, policy, state, usage)
    ordered, held, filler = _judge(repo, slug, policy, snap, state, units, gate)
    sched = _schedule(repo, slug, policy, snap, state, units, ordered, held, usage, act=False, gate=gate, filler=filler)
    unavailable = {**snap.unavailable, **sched.unavailable}
    return dispatch_view.plan_doc(repo, slug, policy, [_candidate_doc(e) for e in sched.entries], read_at=snap.read_at,
                                  unavailable=[{"source": k, "error": v} for k, v in unavailable.items()], gate=sched.gate,
                                  roadmap_text=snap.roadmap)


__all__ = ["CycleResult", "Entry", "Schedule", "effective_slots", "evaluate", "free_numbers", "preview", "run_cycle"]
