"""`cplat system release wait` (spec 237, AC-237.6): a line per driver step, then exactly one result.

Reads the state and the driver's progress file under the gitops repo's git dir (`sysrelease.load_state`, `sysrelease.progress`) and polls
every `interval` seconds against a fixed deadline, so a call ends by `timeout` + the interval. Results, first match of each poll:
`DONE:` (exit 0), `STOPPED:` (1, also a driver that died without an end), `WAIT:` (0, a step moved during the call), `TIMEOUT:` (2).
Without a recorded driver it exits 1 at once, naming `cplat system release`.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import core
import sysrelease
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


def _pr_state(url: str) -> str | None:
    """The state of a follow-up PR the driver recorded no state for: one `gh pr view` (#1384); None when it cannot be read."""
    try:
        proc = core.run(["gh", "pr", "view", url, "--json", "state,mergedAt"], check=False, timeout=30)
        data = json.loads(proc.stdout or "") if proc.returncode == 0 else None
    except (core.PlatformError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("state"):
        return None
    return "merged" if data.get("mergedAt") or data["state"] == "MERGED" else str(data["state"]).lower()


def _follow_up(res: dict) -> str:
    """The Follow-up PR cell: `#6 merged`, or `#6 open: <why> <url>`, from the driver's record (#1384)."""
    url = res.get("follow_up")
    if not url:
        return "-"
    m = re.search(r"/pull/(\d+)", str(url))
    pr = f"#{m.group(1)}" if m else str(url)
    state = res.get("follow_up_state") or _pr_state(str(url))
    if state == "merged":
        return f"{pr} merged"
    return (f"{pr} {state or 'state unknown'}" + (f" {url}" if m else "")).replace("|", "/")


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _table(st: dict, comps: dict, dead: bool) -> tuple[list[str], list[tuple[str, str, str, list[str]]]]:
    """The report table and the stopped components as (name, step, reason, lines)."""
    rows = [_row(HEAD), _row(["---"] * len(HEAD))]
    stopped: list[tuple[str, str, str, list[str]]] = []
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
        rows.append(_row([n, version, commit, res.get("tag_job") or "-", _follow_up(res),
                          ", ".join(res.get("issues") or []) or "-"]))
    for s in st.get("skipped") or []:
        rows.append(_row([s["name"], "skipped", "-", "-", "-", str(s.get("reason"))]))
    return rows, stopped


def _report(st: dict, comps: dict, dead: bool, log: str) -> tuple[int, list[str]]:
    rows, stopped = _table(st, comps, dead)
    total = len(st.get("components") or [])
    system = st.get("system")
    if not stopped:
        head = f"DONE: system {system} released {total} component(s), skipped {len(st.get('skipped') or [])}"
        return 0, [head, *rows, f"log: {log}"]
    out = [f"STOPPED: system {system}: {len(stopped)} of {total} component(s) stopped", *rows]
    for n, step, reason, lines in stopped:
        out.append(f"{n} stopped at {step}: {reason}")
        out.extend(f"  {ln}" for ln in lines)
    out.append(f"log: {log}")
    return 1, out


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
                print("\n".join(out))
                return code
            if not sysrelease.alive(drv.get("pid")):
                code, out = _report(st, comps, True, log)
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
