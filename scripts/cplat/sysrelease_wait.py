"""`cplat system release wait` (spec 237, AC-237.6): a line per driver step, then exactly one result.

Reads the state and the driver's progress file under the gitops repo's git dir (`sysrelease.load_state`, `sysrelease.progress`) and polls
every `interval` seconds against a fixed deadline, so a call ends by `timeout` + the interval. Results, first match of each poll:
`DONE:` (exit 0; it does not wait for follow-up PRs, its head line ends `; <m> follow-up PR(s) merge in the background` while m waiters
run, spec 252), `STOPPED:` (1, also a driver that died without an end), `WAIT:` (0, a step moved during the call), `TIMEOUT:` (2).
Without a recorded driver it exits 1 at once, naming `cplat system release`.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import events
import sysrelease
import sysrelease_waiter
import waits

NO_DRIVER = "no release driver recorded here; start one with cplat system release"
DEAD = "the release driver ended without a result"
HEAD = ["Component", "Version", "Tagged commit", "Tag image job", "Follow-up PR", "Issues closed"]


def _snapshot(comps: dict) -> set[tuple]:
    return {(n, s.get("step"), s.get("at"), s.get("ended")) for n, c in comps.items() for s in c.get("steps") or []}


def _step_lines(comps: dict, seen: set[tuple]) -> list[str]:
    out = []
    for n, c in comps.items():
        for s in c.get("steps") or []:
            if s.get("ended") and (n, s.get("step"), s.get("at"), s.get("ended")) not in seen:
                out.append(f"{str(s['ended'])[11:19]} {n}: {s.get('step')} -> exit {s.get('code')}")
    return out


def _last_step(c: dict) -> str:
    steps = c.get("steps") or []
    return str(steps[-1].get("step")) if steps else "start"


def _since_last_step(comps: dict) -> float | None:
    """Seconds from the newest step `ended`/`at` stamp (wall-clock ISO) to now; None without a readable stamp."""
    newest = None
    for c in comps.values():
        for s in c.get("steps") or []:
            for key in ("ended", "at"):
                try:
                    t = dt.datetime.fromisoformat(str(s[key]))
                except (KeyError, ValueError):
                    continue
                if t.tzinfo is None:
                    t = t.astimezone()
                newest = t if newest is None or t > newest else newest
    if newest is None:
        return None
    return max(0.0, (dt.datetime.now(dt.timezone.utc) - newest).total_seconds())


def _follow_up(res: dict) -> tuple[str, str | None]:
    """The Follow-up PR cell and the waiter state it shows (None without a follow-up PR), from `sysrelease_waiter.status`.

    `#6 merged` only when GitHub says merged now, `#6 merging (log <path>)`, `#6 not merged: <reason> <url>`, `#6 state unknown <url>`.
    """
    url = res.get("follow_up")
    if not url:
        return "-", None
    st = sysrelease_waiter.status(str(url), res.get("follow_up_pid"), res.get("follow_up_log"))
    m = re.search(r"/pull/(\d+)", str(url))
    pr = f"#{m.group(1)}" if m else str(url)
    link = f" {url}" if m else ""
    if st["state"] == "merged":
        cell = f"{pr} merged"
    elif st["state"] == "merging":
        cell = f"{pr} merging (log {res.get('follow_up_log')})"
    elif st["state"] == "not-merged":
        cell = f"{pr} not merged: {st['reason']}{link}"
    else:
        cell = f"{pr} state unknown{link}"
    return cell.replace("|", "/"), st["state"]


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _table(st: dict, comps: dict, dead: bool, ask: bool = True) -> tuple[list[str], list[tuple[str, str, str, list[str]]], int]:
    """The report table, the stopped components as (name, step, reason, lines) and the number of `merging` follow-up cells.

    `ask=False` leaves the follow-up cells unread (no GitHub call): the caller wants only the stopped components."""
    rows = [_row(HEAD), _row(["---"] * len(HEAD))]
    stopped: list[tuple[str, str, str, list[str]]] = []
    merging = 0
    for e in st.get("components") or []:
        n = e["name"]
        c = comps.get(n) or {}
        res = c.get("result") or {}
        stop = c.get("stopped")
        if c.get("state") != "released" and not stop:
            stop = {"step": _last_step(c), "reason": DEAD if dead else "the release driver ended without a result", "lines": []}
        if stop:
            stopped.append((n, str(stop.get("step")), str(stop.get("reason")), list(stop.get("lines") or [])))
        version = res.get("version") or f"stopped at {stop.get('step')}"
        commit = waits.short(res["commit"]) if res.get("commit") else "-"
        cell, state = _follow_up(res) if ask else ("-", None)
        merging += state == "merging"
        rows.append(_row([n, version, commit, res.get("tag_job") or "-", cell,
                          ", ".join(res.get("issues") or []) or "-"]))
    for s in st.get("skipped") or []:
        rows.append(_row([s["name"], "skipped", "-", "-", "-", str(s.get("reason"))]))
    return rows, stopped, merging


def _report(st: dict, comps: dict, dead: bool, log: str) -> tuple[int, list[str]]:
    rows, stopped, merging = _table(st, comps, dead)
    total = len(st.get("components") or [])
    system = st.get("system")
    if not stopped:
        head = f"DONE: system {system} released {total} component(s), skipped {len(st.get('skipped') or [])}"
        if merging:
            head += f"; {merging} follow-up PR(s) merge in the background"
        return 0, [head, *rows, f"log: {log}"]
    out = [f"STOPPED: system {system}: {len(stopped)} of {total} component(s) stopped", *rows]
    for n, step, reason, lines in stopped:
        out.append(f"{n} stopped at {step}: {reason}")
        out.extend(f"  {ln}" for ln in lines)
    out.append(f"log: {log}")
    return 1, out


def _write_events(gitops: Path, st: dict, comps: dict, dead: bool) -> None:
    """Spec 282: one `release-finished` per component, once per release (`st["events_written"]`)."""
    if st.get("events_written"):
        return
    _, stopped, _ = _table(st, comps, dead, ask=False)
    failed = {s[0] for s in stopped}
    for e in st.get("components") or []:
        events.emit("release-finished", repo=e.get("repo"), ref="v" + str(e.get("version")).lstrip("v"),
                    outcome="failed" if e["name"] in failed else "done")
    st["events_written"] = True
    sysrelease.save_state(gitops, st)


def main_wait(gitops: Path, timeout: float, interval: float) -> int:
    gitops = Path(gitops)
    st = sysrelease.load_state(gitops)
    drv = (st or {}).get("driver")
    if not st or not drv:
        print(NO_DRIVER)
        return 1
    log = str(drv.get("log"))
    with waits.running("cplat system release wait", gitops):
        begin = waits.now()
        deadline = begin + timeout
        seen: set[tuple] | None = None
        changed = False
        last_change = begin
        while True:
            prog = sysrelease.progress(gitops, st) or {}
            comps = prog.get("components") or {}
            snap = _snapshot(comps)
            if seen is None:
                seen = snap
                ended_before = set(seen)
            else:
                if snap != seen:
                    changed = True
                    last_change = waits.now()
                for ln in _step_lines(comps, ended_before):
                    print(ln)
                ended_before |= {k for k in snap if k[3]}
                seen = snap
            end = prog.get("end")
            if end and end.get("kind") == "done":
                code, out = _report(st, comps, False, log)
                _write_events(gitops, st, comps, False)
                print("\n".join(out))
                return code
            if not sysrelease.alive(drv.get("pid")):
                code, out = _report(st, comps, True, log)
                _write_events(gitops, st, comps, True)
                print("\n".join(out))
                return code
            if waits.now() >= deadline:
                break
            waits.sleep(max(0.0, min(interval, deadline - waits.now())))
    if changed:
        print(f"WAIT: release driver still going, progress in the last {waits.duration(timeout)}; run the same wait again")
        return 0
    at = ", ".join(f"{n} at {_last_step(c)}" for n, c in comps.items() if c.get("state") == "running")
    idle = _since_last_step(comps)
    since = f"{int(idle // 60)} min" if idle is not None else waits.duration(waits.now() - last_change)
    print(f"TIMEOUT: system release {st.get('system')}: {at or 'no component started'}; "
          f"no driver step for {since}; log {log}")
    return 2
