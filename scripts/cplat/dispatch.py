"""cplat dispatch: run the backlog in slots (spec 167).

  cplat dispatch start [--once | --detach]       the loop: claim ready items, run each in its own worktree, land, report
  cplat dispatch build --slots N                 start a build: N slots, a build record, the loop in its own session (spec 193)
  cplat dispatch plan [--json]                   what the next cycle would do (reads, writes nothing to GitHub)
  cplat dispatch status [--json]                 slots, queue, held items, tokens of the day (local reads)
  cplat dispatch wait [--timeout S]              block until an escalation or red check (exit 1), idle or drained (0), the timeout (2) or no loop during a drain (3)
  cplat dispatch report [--since D] [--json]     per day: delivered, escalated, held, tokens
  cplat dispatch inbox [--json]                  what needs you in this repo (`cplat needs` in repo scope)
  cplat dispatch budget [--today N | --reset-today]   the day's limit, raised for today only (local state), or back to the policy
  cplat dispatch setup (--show [--json] | --tokens-per-day N)   the policy file from the 7-day hint, landed by a pull request
  cplat dispatch answer <item> --answer TEXT [--question K|C<n>|<file>] the answer to a stopped unit, written into its spec or issue
  cplat dispatch pause [--drain [--wait [--timeout S]]] | resume [<item>] | slots <N> | prioritize <item> | skip <item> --reason <text>
  cplat dispatch hold <item> (--reason <text> | --clear)   a caller hold: notifies the owner, needs no policy file (spec 264)
  cplat dispatch take <item> --session <id>      lease an open stop to one Claude session for two hours (spec 300)

  cplat dispatch sensor install | remove         record the plan's two usage windows from every interactive session (spec 210)

  cplat dispatch claim [--lease MINUTES] [--admit CMD]        hand out one ready unit as a claim document (JSON) for a remote slot
  cplat dispatch build-claim <file> [--out F] [--workdir D] [--keep]   on the slot: build the claim, write an outcome document
  cplat dispatch report-claim <file>             book the outcome of a remote unit, release it and end it

Every verb takes `--repo DIR` (default `.`; `build-claim` ignores it). The policy is `.platform/dispatch.yml` (see docs/dispatch.md).
`land` is the hidden verb the dispatcher spawns for a fix unit with an open pull request, `task <unit>` the one it spawns for a filler
task (spec 210), `land-claim <claim_id>` the one it spawns to merge the pull request of a remote unit (spec 265).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import signal
import sys
import time
from pathlib import Path

import dispatch_answer
import dispatch_budget
import dispatch_build_claim
import dispatch_claim
import dispatch_cycle
import dispatch_drain
import dispatch_drain_wait
import dispatch_hold
import dispatch_items
import dispatch_platform
import dispatch_policy
import dispatch_remote
import dispatch_report_claim
import dispatch_sensor
import dispatch_setup
import dispatch_state as ds
import dispatch_units as du
import dispatch_view
import needs as needsmod
import stops
import unattended
import waits
from core import PlatformError

DETACH_WAIT = 5.0          # seconds `start --detach` waits for the new loop to hold its lock
RESTART_WAIT = 300.0       # the same after a requirements change: uv first builds the new environment (#1546)
TICK = 5.0                # seconds between looks at the units
CYCLE_EVERY = 60.0         # a cycle at least this often
SNAPSHOT_AGE = 300         # the loop reads GitHub again when its snapshot is older than this
LEASE_MIN, LEASE_MAX, LEASE_DEFAULT = 30, 1440, 360   # minutes a remote slot holds a claim (spec 265)
INBOX_KINDS = ("approve", "answer", "escalation", "triage", "budget", "stuck", "hold")

DRAIN_RESULTS = {0: "reached", 1: "lifted", 2: "timeout", 3: "gone"}   # run record words of `pause --drain --wait`

WATCH_EVERY = 30.0       # seconds between the redraws of `status --watch`

sleep = time.sleep         # seams for tests
isatty = lambda: sys.stdout.isatty()   # noqa: E731
clock = time.monotonic
execv = os.execv


def _out(text: str) -> None:
    print(text, flush=True)


def _json(doc: object) -> None:
    _out(json.dumps(doc, indent=2))


# ---------------- the loop ----------------

def _live_pids(repo: Path, slug: str) -> set[int]:
    pids = set()
    for u in du.adopt(repo, slug):
        pid = u.get("land_pid") if u.get("status") == "landing" else u.get("pid")
        if isinstance(pid, int) and du.alive(pid):
            pids.add(pid)
    return pids


def _steering(slug: str) -> str:
    return json.dumps(ds.load(slug).get("steering"), sort_keys=True, default=str)


def _cycle(repo: Path, policy, last_no_starts: str | None, *, once: bool) -> str | None:
    """One cycle: print its action lines (the `no starts:` line of the loop only when it changed). Returns the last such line."""
    res = dispatch_cycle.run_cycle(repo, policy, max_age=0 if once else SNAPSHOT_AGE)
    no_starts = None
    for line in res.lines:
        if line.startswith("no starts:"):
            no_starts = line
            if not once and line == last_no_starts:
                continue
        _out(line)
    return no_starts


def _start(repo: Path, once: bool) -> int:
    policy = dispatch_policy.load(repo, require_file=True, require_budget=True)
    slug = ds.slug_of(repo)
    with ds.loop_lock(slug):
        if once:
            _cycle(repo, policy, None, once=True)
            return 0
        stop = {"now": False}

        def handler(signum, _frame) -> None:
            stop["now"] = True

        old = {s: signal.signal(s, handler) for s in (signal.SIGINT, signal.SIGTERM)}
        try:
            restart = _loop(repo, slug, policy, stop)
        finally:
            for s, h in old.items():
                signal.signal(s, h)
    if restart:        # the lock is released; the new process takes it again, all state is on disk (#1108)
        return _restart(repo)
    return 0


def _restart(repo: Path) -> int:
    """Run the loop again with the new code without nesting a process (#1546): re-execute in place (same pid, the same one `uv run`
    above it) while the requirements are unchanged; otherwise start a fresh loop detached (its own `uv run`) and end this one, so
    the `uv run` that waits for this process ends with it."""
    cmd = du.restart_cmd()
    if cmd is not None:
        _out("platform checkout moved: the loop restarts with the new code")
        argv = [*cmd, "dispatch", "start", "--repo", str(repo)]
        execv(argv[0], argv)
        return 0                      # only a test's execv returns
    _out("platform checkout moved and its requirements changed: the loop starts again detached, in a fresh environment")
    return _detach(repo, RESTART_WAIT)


def _moved(repo: Path, started_at: str | None, live: set[int]) -> bool:
    """True when the platform checkout is at another commit than when the loop started and no unit runs (#1108)."""
    if started_at is None or live:
        return False
    doc = dispatch_platform.state(repo)
    return bool(doc) and doc["commit"] != started_at


def _loop(repo: Path, slug: str, policy, stop: dict) -> bool:
    """Run cycles until stopped; True when the loop must re-execute itself because the platform checkout moved."""
    doc = dispatch_platform.state(repo)
    started_at = doc["commit"] if doc else None
    last_no_starts: str | None = None
    last_cycle = float("-inf")
    pids: set[int] = set()
    steering = _steering(slug)
    while not stop["now"]:
        now = clock()
        live = _live_pids(repo, slug)
        changed = _steering(slug)
        if now - last_cycle >= CYCLE_EVERY or pids - live or changed != steering:
            try:
                policy = dispatch_policy.load(repo, require_file=True, require_budget=True)
            except PlatformError as err:
                print(f"ERROR: {err} (keeping the policy of the last cycle)", file=sys.stderr, flush=True)
            try:
                last_no_starts = _cycle(repo, policy, last_no_starts, once=False) or last_no_starts
            except PlatformError as err:
                print(f"ERROR: {err}", file=sys.stderr, flush=True)
            except Exception as err:  # noqa: BLE001  one failed cycle never ends the dispatcher
                print(f"ERROR: dispatch cycle failed: {type(err).__name__}: {err}", file=sys.stderr, flush=True)
            last_cycle = clock()
            live = _live_pids(repo, slug)
            steering = _steering(slug)
            if not stop["now"] and _moved(repo, started_at, live):
                return True
        pids = live
        end = clock() + TICK
        while not stop["now"] and clock() < end:
            sleep(min(0.5, max(0.0, end - clock())))
    return False


def spawn_loop(repo: Path, log: Path) -> int:   # tests replace this
    """The loop in a new session: stdin closed, output appended to `log`. Returns its pid."""
    return du._detach([*du.cplat_cmd(), "dispatch", "start", "--repo", str(repo)], repo, dict(os.environ), log)


def _detach(repo: Path, wait: float = DETACH_WAIT) -> int:
    dispatch_policy.load(repo, require_file=True, require_budget=True)
    slug = ds.slug_of(repo)
    if ds.loop_alive(slug):
        _out(f"running: the build loop runs already (pid {ds.loop_pid(slug) or '?'})")
        return 0
    log = ds.base(slug) / "logs" / "loop.log"
    pid = spawn_loop(repo, log)
    end = clock() + wait
    while not ds.loop_alive(slug):
        if clock() >= end:
            print(f"ERROR: the build loop did not start within {wait:g} s; see {log}", file=sys.stderr, flush=True)
            return 1
        sleep(0.1)
    _out(f"started: the build loop (pid {ds.loop_pid(slug) or pid}), log {log}")
    return 0


def _build(repo: Path, slots: str) -> int:
    try:
        n = int(slots)
    except ValueError:
        n = 0
    if not 1 <= n <= ds.MAX_SLOTS:
        raise ds.ItemRefused(f"slots {slots} is not allowed (allowed: 1..{ds.MAX_SLOTS})")
    try:
        dispatch_policy.load(repo, require_file=True, require_budget=True)
    except PlatformError as err:
        raise ds.ItemRefused(str(err)) from err
    slug = ds.slug_of(repo)
    ds.set_slots(slug, n)
    ds.resume(slug)
    ds.open_build(slug, n)
    _out(f"slots: {n}")
    _out(f"build started at {ds.now().strftime('%H:%M')}")
    code = _detach(repo)
    if code == 0:
        _out("Undo: cplat dispatch pause --drain")
    return code


def _number(text: str, what: str) -> int:
    try:
        return int(str(text).replace(",", ""))
    except ValueError:
        raise ds.ItemRefused(f"{text} is not a whole number of {what}") from None


def _budget(repo: Path, today: str | None, reset: bool) -> int:
    policy = dispatch_policy.load(repo)
    slug = ds.slug_of(repo)
    day = ds.today()
    base_limit = dispatch_budget.policy_limit(policy)
    if reset:
        ds.reset_today(slug)
        _out(f"budget for {day}: back to {base_limit:,}" if base_limit is not None else f"budget for {day}: back to the policy")
        return 0
    limit = dispatch_budget.limit_of(policy, slug)
    if today is not None:
        if limit is None:
            raise ds.ItemRefused(f"{dispatch_policy.FILE} sets no {dispatch_policy.TOKENS_KEY}: there is no budget to raise")
        n = _number(today, "tokens")
        if n <= limit:
            raise ds.ItemRefused(f"{n:,} is not above today's budget of {limit:,}")
        ds.raise_today(slug, n)
        _out(f"budget for {day}: {n:,} tokens (the policy says {base_limit:,}; back to it at midnight)")
        _out("Undo: cplat dispatch budget --reset-today")
        return 0
    if limit is None:
        _out(f"budget for {day}: none (the policy sets no {dispatch_policy.TOKENS_KEY})")
    elif limit != base_limit:
        _out(f"budget for {day}: {limit:,} tokens (raised for today; the policy says {base_limit:,})")
    else:
        _out(f"budget for {day}: {limit:,} tokens")
    return 0


def _setup(repo: Path, show: bool, as_json: bool, tokens: str | None) -> int:
    slug = ds.slug_of(repo)
    if show:
        n = dispatch_setup.suggest(slug)
        file = dispatch_setup.text(n)
        if as_json:
            _json({"file": file, "tokens_per_day": n, "hint": dispatch_budget.history_hint(slug)})
        else:
            _out(file.rstrip("\n"))
        return 0
    if tokens is None:
        raise ds.ItemRefused("give --show or --tokens-per-day N")
    n = _number(tokens, "tokens")
    if n < 1:
        raise ds.ItemRefused(f"{n} tokens per day is not allowed (at least 1)")
    if (repo / dispatch_policy.FILE).exists():
        raise ds.ItemRefused(f"{dispatch_policy.FILE} exists already: edit it instead (docs/dispatch.md)")
    for line in dispatch_setup.apply(repo, n):
        _out(line)
    return 0


def _answer(repo: Path, item: str, text: str, question: str | None) -> int:
    dispatch_policy.load(repo)
    slug = ds.slug_of(repo)
    found = dispatch_items.resolve(repo, slug, item)
    for line in dispatch_answer.answer(repo, slug, found.key, text, question):
        _out(line)
    return 0


# ---------------- the read verbs ----------------

def _expire_and_publish(repo: Path, policy) -> None:
    """Lapsed remote leases end here too; a stuck need they raise is published (notified once) like the cycle's."""
    step = dispatch_remote.expire(repo, ds.slug_of(repo))
    if step is not None and step.needs:
        dispatch_remote.publish(repo, ds.slug_of(repo), policy, step.needs)


def _plan(repo: Path, as_json: bool) -> int:
    policy = dispatch_policy.load(repo)
    _expire_and_publish(repo, policy)
    dispatch_drain.settle(repo, ds.slug_of(repo))
    doc = dispatch_cycle.evaluate(repo, policy, max_age=0)
    _json(doc) if as_json else _out(dispatch_view.render_plan(doc))
    return 0


def _status(repo: Path, as_json: bool, all_items: bool = False, watch: bool = False) -> int:
    if watch and as_json:
        raise ds.ItemRefused("--watch cannot be combined with --json")
    if watch and not isatty():
        raise ds.ItemRefused("--watch needs a terminal (use cplat dispatch status or --json)")
    policy = dispatch_policy.load(repo)
    if watch:
        return _watch(repo, policy, all_items)
    _expire_and_publish(repo, policy)
    dispatch_drain.settle(repo, ds.slug_of(repo))
    doc = dispatch_view.status_doc(repo, ds.slug_of(repo), policy)
    _json(doc) if as_json else _out(dispatch_view.render_status(doc, **({"all_items": True} if all_items else {})))
    return 0


def _watch(repo: Path, policy, all_items: bool) -> int:
    """Redraw the status every WATCH_EVERY seconds until Ctrl-C; reads local files only and writes none."""
    import dispatch_status_text
    try:
        while True:
            doc = dispatch_view.status_doc(repo, ds.slug_of(repo), policy, readonly=True)
            text = dispatch_view.render_status(doc, all_items=all_items, width=dispatch_status_text.width())
            stamp = time.strftime("%H:%M:%S")
            sys.stdout.write(f"\x1b[H\x1b[2Jevery {WATCH_EVERY:g} s · updated {stamp} · Ctrl-C to stop\n\n{text}\n")
            sys.stdout.flush()
            sleep(WATCH_EVERY)
    except KeyboardInterrupt:
        return 0


def _wait(repo: Path, timeout: float) -> int:
    dispatch_policy.load(repo)
    slug = ds.slug_of(repo)

    def body() -> tuple[int, str]:
        code, lines = dispatch_view.wait_result(slug, timeout, repo=repo)
        for line in lines:
            _out(line)
        return code, "gone" if code == 3 else waits.RESULTS.get(code, "error")

    return waits.record(repo, "dispatch wait", body)


def _report(repo: Path, since: int, as_json: bool) -> int:
    dispatch_policy.load(repo)
    doc = dispatch_view.report_doc(ds.slug_of(repo), since)
    _json(doc) if as_json else _out(dispatch_view.render_report(doc))
    return 0


def _inbox(repo: Path, as_json: bool) -> int:
    dispatch_policy.load(repo)
    doc = needsmod.collect_repo(repo)
    doc = {**doc, "items": [i for i in doc["items"] if i.get("kind") in INBOX_KINDS]}
    _json(doc) if as_json else _out(needsmod.render(doc))
    return 0


# ---------------- steering ----------------

PAUSE_USE = "(cplat dispatch pause --drain --wait [--timeout S])"


def _pause_refusal(drain: bool, wait: bool, timeout: str | None) -> str | None:
    """The wrong use of `pause --wait` (spec 302): its ERROR line, or None."""
    if wait and not drain:
        return f"ERROR: --wait needs --drain {PAUSE_USE}"
    if timeout is not None and not wait:
        return f"ERROR: --timeout needs --wait {PAUSE_USE}"
    if timeout is not None:
        try:
            n = int(timeout)
        except ValueError:
            n = 0
        if not dispatch_drain_wait.TIMEOUT_MIN <= n <= dispatch_drain_wait.TIMEOUT_MAX:
            return (f"ERROR: --timeout {timeout} is not allowed "
                    f"(allowed: {dispatch_drain_wait.TIMEOUT_MIN}..{dispatch_drain_wait.TIMEOUT_MAX} seconds)")
    return None


def _pause(repo: Path, drain: bool, wait: bool = False, timeout: str | None = None) -> int:
    refused = _pause_refusal(drain, wait, timeout)
    if refused:
        print(refused, file=sys.stderr, flush=True)
        return 1
    dispatch_policy.load(repo)
    slug = ds.slug_of(repo)
    mode = ds.pause(slug, drain)
    _out("draining: running units finish, nothing new starts" if mode == "drain"
         else "paused: nothing new starts; running units stop at their next stop")
    dispatch_drain.settle(repo, slug)
    if not wait:
        return 0
    current = dispatch_drain.current(slug)
    since = current.since if current else ""
    seconds = int(timeout) if timeout is not None else waits.DEFAULT_TIMEOUT

    def body() -> tuple[int, str]:
        code, lines = dispatch_drain_wait.wait(repo, slug, since, seconds)
        for line in lines:
            _out(line)
        return code, DRAIN_RESULTS.get(code, "error")

    return waits.record(repo, "dispatch pause --wait", body)


def _resume(repo: Path, item: str | None) -> int:
    dispatch_policy.load(repo, require_file=True, require_budget=True)
    slug = ds.slug_of(repo)
    if item:
        found = dispatch_items.resolve(repo, slug, item)
        dispatch_hold.clear(repo, slug, found.key)
        ds.resume_item(slug, found.key)
        removed, kept = _lift_label(repo, slug, found.key)
        if kept:
            _out(f"still held: {found.label}: " + "; ".join(f"#{n} {why}" for n, why in kept))
            return 1
        _out(f"resumed: {found.label}")
        for n in removed:
            _out(f"label removed: #{n}")
        return 0
    ds.resume(slug)
    du.clear_flags(du.adopt(repo, slug))
    _out("resumed: starts continue, paused units restart first")
    return 0


def _tracked(slug: str, key: str) -> list[int]:
    """The issues of an item: a fix its issue; a spec the issues of its units (ended ones too) and the issues its spec tracks."""
    if key.startswith("issue-"):
        return [int(key.split("-", 1)[1])]
    numbers: list[int] = []
    for unit in ds.all_units(slug):
        if (unit.get("key") or ds.unit_key(str(unit.get("unit") or ""))) == key:
            numbers += du._issues_of(unit)
    snap = dispatch_items._snapshot(slug)
    if snap is not None:
        want = key.split("-", 1)[1].lstrip("0")
        for row in [*snap.specs, *snap.drafts]:
            if str(row.get("id") or "").split("-", 1)[0].lstrip("0") == want:
                numbers += [int(n) for n in row.get("tracks") or []]
    return list(dict.fromkeys(numbers))


def _lift_label(repo: Path, slug: str, key: str) -> tuple[list[int], list[tuple[int, str]]]:
    """Remove `needs-decision` from the open issues of the item that carry it and hold the dispatcher's own escalation comment.
    Returns the issues lifted and those that stay held, each with the reason."""
    removed: list[int] = []
    kept: list[tuple[int, str]] = []
    for n in _tracked(slug, key):
        try:
            doc = json.loads(du.gh(["issue", "view", str(n), "--json", "state,labels,comments"], cwd=repo) or "{}")
        except ValueError:
            kept.append((n, "cannot be read"))
            continue
        has = any(label.get("name") == du.NEEDS_DECISION for label in doc.get("labels") or [])
        if doc.get("state") != "OPEN" or not has:
            continue
        if key.startswith("spec-") and not any(du.ESCALATION_MARK in str(c.get("body") or "") for c in doc.get("comments") or []):
            kept.append((n, f"carries {du.NEEDS_DECISION} that a person set: remove it yourself"))
        elif du.gh(["issue", "edit", str(n), "--remove-label", du.NEEDS_DECISION], cwd=repo) is None:
            kept.append((n, f"{du.NEEDS_DECISION} could not be removed (gh failed)"))
        else:
            removed.append(n)
    return removed, kept


def _slots(repo: Path, n: int) -> int:
    dispatch_policy.load(repo)
    ds.set_slots(ds.slug_of(repo), n)
    _out(f"slots: {n}")
    return 0


def _prioritize(repo: Path, item: str) -> int:
    dispatch_policy.load(repo)
    slug = ds.slug_of(repo)
    found = dispatch_items.resolve(repo, slug, item)
    ds.pin(slug, found.key)
    _out(f"prioritized: {found.label}")
    return 0


def _skip(repo: Path, item: str, reason: str) -> int:
    dispatch_policy.load(repo)
    slug = ds.slug_of(repo)
    found = dispatch_items.resolve(repo, slug, item)
    ds.skip(slug, found.key, reason)
    _out(f"skipped: {found.label} (reason: {reason})")
    return 0


def _hold(repo: Path, item: str, reason: str | None, clear: bool) -> int:
    """A caller hold (spec 264): reads no policy file, so it works in any platform repo."""
    if clear:
        key, _spec = dispatch_hold.validate(repo, item, None)
        lines = dispatch_hold.clear(repo, ds.slug_of(repo), key)
    else:
        lines = dispatch_hold.raise_hold(repo, item, reason or "")
    for line in lines:
        _out(line)
    return 0


def _take(repo: Path, item: str, session: str) -> int:
    """Lease the open stop of an item to a session (spec 300): reads no policy file, so it works in any repo."""
    key = ds.parse_item(item)
    code, lines = stops.take(stops.slug_from(repo) or ds.slug_of(repo), key, session, dt.datetime.now(dt.timezone.utc))
    for line in lines:
        if line.startswith("ERROR: "):
            print(line, file=sys.stderr, flush=True)
        else:
            _out(line)
    return code


def _sensor(action: str) -> int:
    _out(dispatch_sensor.install() if action == "install" else dispatch_sensor.remove())
    return 0


def _land(repo: Path, unit: str) -> int:
    return du.land(repo, ds.slug_of(repo), unit)


def _task(repo: Path, unit: str) -> int:
    return du.run_task(repo, ds.slug_of(repo), unit)


# ---------------- remote slots (spec 265) ----------------

def _claim(repo: Path, lease: str, admit: str | None) -> int:
    missing = unattended.start_missing()
    if missing:
        raise PlatformError("missing credential: " + "; ".join(f"{n} ({why})" for n, why in missing),
                            f"export {missing[0][0]}=<value> (cplat platform doctor --unattended shows every row)")
    dispatch_policy.load(repo, require_file=True, require_budget=True)
    try:
        minutes = int(lease)
    except ValueError:
        minutes = 0
    if not LEASE_MIN <= minutes <= LEASE_MAX:
        raise ds.ItemRefused(f"lease {lease} is not allowed (allowed: {LEASE_MIN}..{LEASE_MAX} minutes)")
    _json(dispatch_claim.claim(repo, minutes, admit))
    return 0


def _land_claim(repo: Path, claim_id: str) -> int:
    return dispatch_remote.land(repo, ds.slug_of(repo), claim_id)


# ---------------- the command line ----------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat dispatch", description="Run the backlog in slots (spec 167).")
    sub = p.add_subparsers(dest="verb", required=True)

    def verb(name: str, help_text: str | None, *, json_flag: bool = False) -> argparse.ArgumentParser:
        v = sub.add_parser(name, help=help_text)
        v.add_argument("--repo", default=".", metavar="DIR", help="the repo (default .)")
        if json_flag:
            v.add_argument("--json", action="store_true")
        return v

    st = verb("start", "run the dispatcher loop")
    st.add_argument("--once", action="store_true", help="run one cycle and exit")
    st.add_argument("--detach", action="store_true", help="run the loop in its own session and return")
    verb("build", "start a build: slots, a build record and the loop").add_argument("--slots", required=True, metavar="N")
    b = verb("budget", "show the day's token budget, raise it for today or take the raise back")
    b.add_argument("--today", metavar="N", help="raise the limit of today (local state, never the policy file)")
    b.add_argument("--reset-today", action="store_true", help="back to the policy's limit")
    su = verb("setup", "the policy file from the 7-day hint, landed by a pull request", json_flag=True)
    su.add_argument("--show", action="store_true", help="print the file, write nothing")
    su.add_argument("--tokens-per-day", metavar="N", help="write the policy with this budget through a pull request")
    a = verb("answer", "answer the stop of an item")
    a.add_argument("item")
    a.add_argument("--answer", required=True, metavar="TEXT")
    a.add_argument("--question", metavar="K|C<n>|<file>", help="question K (1-based) of the stop, the key C<n> of a spec correction, or the file of a frozen-test question")
    verb("plan", "what the next cycle would do", json_flag=True)
    sv = verb("status", "slots, queue, held items and tokens", json_flag=True)
    sv.add_argument("--all", action="store_true", help="list every queued item, not the first 10")
    sv.add_argument("--watch", action="store_true", help="redraw every 30 s on a terminal until Ctrl-C")
    verb("inbox", "what needs you in this repo", json_flag=True)
    w = verb("wait", "block until something needs you or nothing runs")
    w.add_argument("--timeout", type=float, default=waits.DEFAULT_TIMEOUT, metavar="S", help="seconds (default 540)")
    r = verb("report", "delivered, escalated, held and tokens per day", json_flag=True)
    r.add_argument("--since", type=int, default=7, metavar="D", help="days (default 7)")
    pa = verb("pause", "stop new starts; running units stop at a checkpoint")
    pa.add_argument("--drain", action="store_true", help="let running units finish")
    pa.add_argument("--wait", action="store_true", help="with --drain: block until the drain is over (exit 0), lifted (1), timed out (2) or the dispatcher is gone (3)")
    pa.add_argument("--timeout", default=None, metavar="S", help="with --wait: 1..7200 seconds (default 540)")
    verb("resume", "allow starts again, or resume one item").add_argument("item", nargs="?")
    verb("slots", "set the number of slots (1..10)").add_argument("n", type=int, metavar="N")
    verb("prioritize", "start this item first").add_argument("item")
    s = verb("skip", "hold an item until `resume <item>`")
    s.add_argument("item")
    s.add_argument("--reason", required=True, metavar="TEXT")
    h = verb("hold", "hold an item with a reason and notify the owner, or clear the hold")
    h.add_argument("item")
    hg = h.add_mutually_exclusive_group(required=True)
    hg.add_argument("--reason", metavar="TEXT")
    hg.add_argument("--clear", action="store_true")
    t = verb("take", "lease the open stop of an item to one Claude session")
    t.add_argument("item")
    t.add_argument("--session", required=True, metavar="ID")
    verb("sensor", "install or remove the usage status line sensor", json_flag=True).add_argument(
        "action", choices=("install", "remove"))
    c = verb("claim", "hand out one ready unit as a claim document for a slot on another machine")
    c.add_argument("--lease", default=str(LEASE_DEFAULT), metavar="MINUTES", help=f"{LEASE_MIN}..{LEASE_MAX} (default {LEASE_DEFAULT})")
    c.add_argument("--admit", metavar="CMD", help="the admission command (default $CPLAT_DISPATCH_ADMIT)")
    bc = verb("build-claim", "on the slot: build a claim, write its outcome document")
    bc.add_argument("file")
    bc.add_argument("--out", metavar="FILE", help="the outcome file (default ./<claim_id>.outcome.json)")
    bc.add_argument("--workdir", metavar="DIR", help="the working directory (default under the state directory)")
    bc.add_argument("--keep", action="store_true", help="keep the working directory")
    verb("report-claim", "book the outcome of a remote unit and end it").add_argument("file")
    lc = sub.add_parser("land-claim", help=argparse.SUPPRESS)  # hidden: spawned by the dispatcher
    lc.add_argument("claim_id")
    lc.add_argument("--repo", default=".", metavar="DIR")
    lnd = sub.add_parser("land", help=argparse.SUPPRESS)       # hidden: spawned by the dispatcher
    lnd.add_argument("unit")
    lnd.add_argument("--repo", default=".", metavar="DIR")
    tsk = sub.add_parser("task", help=argparse.SUPPRESS)       # hidden: spawned by the dispatcher for a filler task
    tsk.add_argument("unit")
    tsk.add_argument("--repo", default=".", metavar="DIR")
    return p


def main(argv: list[str]) -> int:
    try:
        ns = build_parser().parse_args(argv)
    except SystemExit as e:
        return 1 if e.code else 0
    try:
        return _run(ns)
    except ds.ItemRefused as err:
        print(f"ERROR: {err}", file=sys.stderr, flush=True)
        return 2


def _run(ns: argparse.Namespace) -> int:
    repo = Path(ns.repo).resolve()
    v = ns.verb
    if v == "sensor":
        return _sensor(ns.action)
    if v == "start":
        missing = unattended.start_missing()
        if missing:
            raise PlatformError("missing credential: " + "; ".join(f"{n} ({why})" for n, why in missing),
                                f"export {missing[0][0]}=<value> (cplat platform doctor --unattended shows every row)")
        if dispatch_platform.is_platform(dispatch_platform.LAUNCHER):
            os.environ.setdefault("CPLAT_PLATFORM", str(dispatch_platform.LAUNCHER))   # units run this platform, not the repo's checkout (#1135)
        if ns.detach:
            if ns.once:
                raise ds.ItemRefused("--detach and --once cannot be combined")
            return _detach(repo)
        return _start(repo, ns.once)
    if v == "build":
        return _build(repo, ns.slots)
    if v == "budget":
        if ns.today is not None and ns.reset_today:
            raise ds.ItemRefused("--today and --reset-today cannot be combined")
        return _budget(repo, ns.today, ns.reset_today)
    if v == "setup":
        return _setup(repo, ns.show, ns.json, ns.tokens_per_day)
    if v == "answer":
        return _answer(repo, ns.item, ns.answer, ns.question)
    if v == "plan":
        return _plan(repo, ns.json)
    if v == "status":
        return _status(repo, ns.json, ns.all, ns.watch)
    if v == "wait":
        return _wait(repo, ns.timeout)
    if v == "report":
        return _report(repo, ns.since, ns.json)
    if v == "inbox":
        return _inbox(repo, ns.json)
    if v == "pause":
        return _pause(repo, ns.drain, ns.wait, ns.timeout)
    if v == "resume":
        return _resume(repo, ns.item)
    if v == "slots":
        return _slots(repo, ns.n)
    if v == "prioritize":
        return _prioritize(repo, ns.item)
    if v == "skip":
        return _skip(repo, ns.item, ns.reason)
    if v == "hold":
        return _hold(repo, ns.item, ns.reason, ns.clear)
    if v == "take":
        return _take(repo, ns.item, ns.session)
    if v == "claim":
        return _claim(repo, ns.lease, ns.admit)
    if v == "build-claim":
        return dispatch_build_claim.build(ns.file, ns.out, ns.workdir, ns.keep)
    if v == "report-claim":
        return dispatch_report_claim.report(repo, ns.file)
    if v == "land-claim":
        return _land_claim(repo, ns.claim_id)
    if v == "task":
        return _task(repo, ns.unit)
    return _land(repo, ns.unit)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
