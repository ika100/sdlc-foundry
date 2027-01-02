"""Spec 291: the state of a comparison, read from the private run store and the local buffer.

  read() -> (records, followups)          `comparison` records and `comparison-*` follow-ups, store and buffer merged
  open_comparison(model, recs)            the comparison of a model that still lacks valid runs (None: none open)
  current(rec, task)                      the record's sample revision, statement and hidden tests are those of now
  valid_cell / valid_trials               the newest three valid current records of a cell / of a task's trial
  spent(comparison, recs)                 USD of every record of the comparison, valid or not
  qualification(task, comparison, recs, followups) -> (bool, reason); qualified(...) -> names
  stale_active()                          local active comparison runs left by a stopped command

Pure over the lists it gets, except `read`, `now` and `stale_active`. The design (291, "Validity, currency and
qualification") defines every rule here.
"""
from __future__ import annotations

import datetime
import secrets
from collections.abc import Callable, Iterable
from typing import Any

import runs
import runs_report
import usage_cost
from core import PlatformError

COMPARISON = "comparison"
TRIAL_RUNS = 3
RUNS_PER_CELL = 3
TOTAL_RUNS = 27
SINCE_DAYS = 90
SETUPS = ("plain", "light", "full")
CONFIRM = "comparison-confirm"


def now() -> datetime.datetime:   # tests replace this
    return runs.utcnow()


def new_id() -> str:
    return f"cmp-{now():%Y%m%d}-{secrets.token_hex(3)}"


def _bench(rec: dict) -> dict:
    b = rec.get("benchmark")
    return b if isinstance(b, dict) else {}


def _kept(rec: dict) -> bool:
    return rec.get("kind") == COMPARISON and bool(_bench(rec)) and bool(rec.get("run_id"))


def _followup_kept(f: dict) -> bool:
    return str(f.get("followup", "")).startswith("comparison-")


def read() -> tuple[list[dict], list[dict]]:
    """Records of kind `comparison` and `comparison-*` follow-ups, from the store (last 90 days) and the local buffer.

    A store failure is not caught: the command shows it as an unreachable store."""
    texts: list[str] = []
    slug = runs.configured_repo()
    if slug:
        today = now().date()
        days = [today - datetime.timedelta(days=n) for n in range(SINCE_DAYS, -1, -1)]
        texts = [text for _, text in runs.open_store(slug).read(days)]
    stored, stored_follow, _ = runs_report.parse(texts, comparisons=True)
    by_id: dict[str, dict] = {}
    for rec in stored + [r for r in runs._read_buffer() if "followup" not in r]:
        if _kept(rec):
            by_id[str(rec["run_id"])] = rec
    follows: dict[tuple, dict] = {}
    for f in stored_follow + [r for r in runs._read_buffer() if "followup" in r]:
        if _followup_kept(f):
            follows[(f.get("run_id"), f.get("followup"), f.get("at"), f.get("task"))] = f
    return list(by_id.values()), list(follows.values())


def _order(rec: dict) -> tuple[str, str]:
    return str(rec.get("ended_at") or ""), str(rec.get("run_id") or "")


def _start_rev(task: Any, setup: str) -> str:
    import compare_session   # the design's one definition of the revision a setup starts from
    return compare_session.start_rev(task, setup)


def _differs(rec: dict, task: Any, start_rev: str | None = None) -> str | None:
    """The first of `sample revision`, `statement`, `hidden tests` in which the record is outdated, else None."""
    import compare_tasks
    b = _bench(rec)
    rev = start_rev if start_rev is not None else _start_rev(task, str(b.get("setup")))
    if (b.get("sample") or {}).get("start_rev") != rev:
        return "sample revision"
    if b.get("statement_sha") != compare_tasks.statement_sha(task):
        return "statement"
    if b.get("hidden_tests_sha") != compare_tasks.hidden_tests_sha(task):
        return "hidden tests"
    return None


def current(rec: dict, task: Any, start_rev: str | None = None) -> bool:
    """AC-291.12: the record's start revision, statement and hidden tests equal the task's now."""
    return _differs(rec, task, start_rev) is None


def _of(recs: Iterable[dict], comparison: str, task: str, trial: bool) -> list[dict]:
    return [r for r in recs if _kept(r) and _bench(r).get("comparison") == comparison and _bench(r).get("task") == task
            and bool(_bench(r).get("trial")) == trial]


def valid_cell(recs: Iterable[dict], comparison: str, task: Any, setup: str, start_rev: str | None = None) -> list[dict]:
    """The newest three current records with `valid: true` of one cell of the comparison (not trial runs)."""
    found = [r for r in _of(recs, comparison, task.name, False)
             if _bench(r).get("setup") == setup and _bench(r).get("valid") is True and current(r, task, start_rev)]
    return sorted(found, key=_order)[-RUNS_PER_CELL:]


def _valid_trials_any(recs: Iterable[dict], comparison: str, task: Any) -> list[dict]:
    return [r for r in _of(recs, comparison, task.name, True) if _bench(r).get("setup") == "plain" and _bench(r).get("valid") is True]


def valid_trials(recs: Iterable[dict], comparison: str, task: Any, start_rev: str | None = None) -> list[dict]:
    """The newest three current valid trial runs (setup `plain`) of the task in the comparison."""
    found = [r for r in _valid_trials_any(recs, comparison, task) if current(r, task, start_rev)]
    return sorted(found, key=_order)[-TRIAL_RUNS:]


def valid_count(comparison: str, recs: list[dict], tasks: Iterable[Any] | None = None) -> int:
    """Valid comparison runs (at most three per cell). Without `tasks` currency is not looked at."""
    by_name = {t.name: t for t in tasks} if tasks is not None else None
    cells: dict[tuple[str, str], list[dict]] = {}
    for r in recs:
        b = _bench(r)
        if not _kept(r) or b.get("comparison") != comparison or b.get("trial") or b.get("valid") is not True:
            continue
        if by_name is not None and (b.get("task") not in by_name or not current(r, by_name[b["task"]])):
            continue
        cells.setdefault((str(b.get("task")), str(b.get("setup"))), []).append(r)
    return sum(min(len(v), RUNS_PER_CELL) for v in cells.values())


def open_comparison(model: str, recs: list[dict], tasks: Iterable[Any] | None = None) -> str | None:
    """The newest comparison of `model` that has fewer than 27 valid runs; it is opened by its first trial (A17, A24)."""
    newest: dict[str, str] = {}
    for r in recs:
        b = _bench(r)
        if _kept(r) and b.get("model") == model and b.get("comparison"):
            cid = str(b["comparison"])
            newest[cid] = max(newest.get(cid, ""), str(r["run_id"]))
    tasks = list(tasks) if tasks is not None else None
    for cid in sorted(newest, key=lambda c: newest[c], reverse=True):
        if valid_count(cid, recs, tasks) < TOTAL_RUNS:
            return cid
    return None


def _run_cost(rec: dict, prices: usage_cost.Prices) -> float:
    cost = _bench(rec).get("cost_usd")
    if isinstance(cost, (int, float)) and not isinstance(cost, bool):
        return float(cost)
    usage = rec.get("usage")
    by_model = usage.get("by_model") if isinstance(usage, dict) else None
    if not isinstance(by_model, dict) or not by_model:
        raise PlatformError(f"cost of run {rec.get('run_id')} cannot be priced")
    total = 0.0
    for model, u in by_model.items():
        if model == usage_cost.FAILED:
            continue
        entry = usage_cost.exact(prices, model)
        if entry is None or not isinstance(u, dict):
            raise PlatformError(f"cost of run {rec.get('run_id')} cannot be priced")
        total += usage_cost.model_cost(usage_cost.Prices(prices.taken, {model: entry}), model, int(u.get("input", 0)),
                                       int(u.get("output", 0)), int(u.get("cache_read", 0)), int(u.get("cache_write", 0))) or 0.0
    return total


def spent(comparison: str, recs: Iterable[dict], prices: usage_cost.Prices | None = None) -> float:
    """USD over every record of the comparison, trial and comparison runs, valid, invalid and outdated alike.

    A record without a number as cost is priced from its usage at exact prices; when that is impossible this raises a
    PlatformError `cost of run <id> cannot be priced` (the next start is refused)."""
    mine = [r for r in recs if _kept(r) and _bench(r).get("comparison") == comparison]
    if not mine:
        return 0.0
    prices = prices if prices is not None else usage_cost.load_prices()
    return sum(_run_cost(r, prices) for r in mine)


def _passed(rec: dict) -> bool:
    g = _bench(rec).get("grade")
    return isinstance(g, dict) and not g.get("error") and (g.get("total") or 0) > 0 and g.get("passed") == g.get("total")


def _failed_a_test(rec: dict) -> bool:
    g = _bench(rec).get("grade")
    return bool(_bench(rec).get("pr")) and isinstance(g, dict) and bool(g.get("failing"))


def _confirmation(task: Any, comparison: str, followups: Iterable[dict], start_rev: str | None) -> tuple[dict | None, str | None]:
    """(the newest current confirmation of the task, else the reason of the newest outdated one)."""
    import compare_tasks
    mine = sorted((f for f in followups if f.get("followup") == CONFIRM and f.get("run_id") == comparison and f.get("task") == task.name),
                  key=lambda f: str(f.get("at") or ""))
    rev = start_rev if start_rev is not None else _start_rev(task, "plain")
    current_ones = [f for f in mine if f.get("sample_rev") == rev and f.get("statement_sha") == compare_tasks.statement_sha(task)
                    and f.get("hidden_tests_sha") == compare_tasks.hidden_tests_sha(task)]
    if current_ones:
        return current_ones[-1], None
    if mine:
        f = mine[-1]
        if f.get("sample_rev") != rev:
            return None, "sample revision"
        if f.get("statement_sha") != compare_tasks.statement_sha(task):
            return None, "statement"
        return None, "hidden tests"
    return None, None


def qualification(task: Any, comparison: str, recs: list[dict], followups: list[dict], start_rev: str | None = None) -> tuple[bool, str]:
    """(qualified, reason). Reasons in the design's order; a qualified task has the reason `qualified`."""
    trials = valid_trials(recs, comparison, task, start_rev)
    if len(trials) < TRIAL_RUNS:
        every = _valid_trials_any(recs, comparison, task)
        if len(every) >= TRIAL_RUNS:   # the runs exist, but they were made for another state of the task
            outdated = sorted((r for r in every if not current(r, task, start_rev)), key=_order)
            return False, f"{_differs(outdated[-1], task, start_rev)} changed since the trial"
        return False, f"{len(trials)} of {TRIAL_RUNS} valid trial runs"
    if all(_passed(r) for r in trials):
        return False, "plain passed all 3"
    if not any(_failed_a_test(r) for r in trials):
        return False, "no PR failed a hidden test"
    conf, outdated_why = _confirmation(task, comparison, followups, start_rev)
    if conf is None:
        return False, f"{outdated_why} changed since the trial" if outdated_why else "failed tests not confirmed"
    if conf.get("answer") != "yes":
        return False, "failed tests not covered by the statement"
    return True, "qualified"


def qualified(tasks: Iterable[Any], comparison: str, recs: list[dict], followups: list[dict],
              start_rev: Callable[[Any], str | None] | None = None) -> list[str]:
    """Names of the tasks that qualify. `start_rev(task)` gives the revision of `plain` (default: `compare_session`)."""
    return [t.name for t in tasks if qualification(t, comparison, recs, followups, start_rev(t) if start_rev else None)[0]]


def stale_active() -> list[str]:
    """Run ids of active `comparison` runs in the local state folder.

    Called by the command while it holds `compare.lock`, so no live command owns any of them: each is left by a stopped
    command and is finished as `invalid: interrupted`."""
    folder = runs.state_dir() / "active"
    found: list[str] = []
    try:
        names = sorted(p.stem for p in folder.glob("*.json"))
    except OSError:
        return []
    for rid in names:
        rec = runs.active(rid)
        if rec and rec.get("kind") == COMPARISON:
            found.append(rid)
    return found
