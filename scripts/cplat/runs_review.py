"""Spec 287: the transcript review of a failed run, stored as a `review` follow-up next to the run record.

  review_one(entry, model, again) -> Outcome        weekly limit, one reviewer session, the stored follow-up, the queue entry
  after(root_run_id) -> str | None                  the closing line of a command that owns a run tree (never raises)
  main(argv)                                        cplat platform runs review <run_id> [--again] [--model M] | --pending

`runs_review_select` holds the selection, the queue and the weekly ledger; `runs_review_session` runs the reviewer. The review text
is redacted here before it is buffered, because follow-ups are not scrubbed by `runs`.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
from dataclasses import dataclass

import feedback
import runs
import runs_review_select as select
import runs_review_session as session
import settings
from core import PlatformError

DEFAULT_MODEL = "haiku"
WEEKLY_LIMIT_WHY = "weekly limit"
LOOKBACK_DAYS = 14


@dataclass(frozen=True)
class Outcome:
    state: str            # "reviewed" | "unreviewable" | "pending"
    detail: str           # the class, or the reason

    @property
    def label(self) -> str:
        return self.detail if self.state == "reviewed" else f"{self.state} ({self.detail})"

    @property
    def ok(self) -> bool:
        return self.state != "pending"


def _has_session_this_week(run_id: str, now: datetime.datetime) -> bool:
    try:
        week = now.isocalendar()[:2]
        for line in select._ledger_path().read_text().splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            at = select._parse(item.get("at")) if isinstance(item, dict) else None
            if at is not None and item.get("run_id") == run_id and at.isocalendar()[:2] == week:
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _store(entry: dict, status: str, model: str | None, *, klass=None, evidence=None, finding=None, reason=None, usage=None) -> None:
    """Buffer (and flush) the review follow-up; a warning of the run store goes to stderr as `runs` writes it."""
    runs.followup(entry["run_id"], "review", {
        "run_ended_at": entry.get("ended_at"), "run_kind": entry.get("kind"), "rule": entry.get("rule"), "status": status,
        "model": model, "class": klass, "evidence": evidence,
        "finding": feedback.redact(finding) if finding else None, "reason": feedback.redact(reason) if reason else None,
        "usage": usage})


def _usage(result) -> dict | None:
    if result.tokens is None and result.cost_usd is None:
        return None
    return {"tokens": result.tokens, "cost_usd": result.cost_usd}


def _queue(run_id: str, **fields) -> None:
    select.update(run_id, **fields)


def review_one(entry: dict, model: str, again: bool = False) -> Outcome:
    """Review one queued run; the result is also written to the queue entry and (when final) to the run store."""
    run_id, now = entry["run_id"], runs.utcnow()
    done = entry.get("status") in ("reviewed", "unreviewable")
    if select.sessions_this_week(now) >= select.WEEKLY_LIMIT and not _has_session_this_week(run_id, now):
        if not done:
            _store(entry, "pending", None, reason=WEEKLY_LIMIT_WHY)
            _queue(run_id, status="pending", reason=WEEKLY_LIMIT_WHY)
        return Outcome("pending", WEEKLY_LIMIT_WHY)
    started = runs._iso(now)
    result = session.review_session(entry, model)
    if not isinstance(result, session.Unreviewable):
        select.session_started(run_id, started)
    if isinstance(result, session.Accepted):
        _store(entry, "reviewed", model, klass=result.klass, evidence=result.evidence, finding=result.finding, usage=_usage(result))
        _queue(run_id, status="reviewed", reason=None, **{"class": result.klass})
        return Outcome("reviewed", result.klass)
    if isinstance(result, session.Unreviewable):
        _store(entry, "unreviewable", None, reason=result.why)
        _queue(run_id, status="unreviewable", reason=result.why, **{"class": None})
        return Outcome("unreviewable", result.why)
    why = f"answer rejected: {result.why}" if isinstance(result, session.Rejected) else result.why
    if not done:
        _queue(run_id, status="pending", reason=why)
    return Outcome("pending", why)


def _pending(root: str | None = None) -> list[dict]:
    items = [e for e in select.entries().values() if e.get("status") == "pending"
             and (root is None or e.get("run_id") == root or root in (e.get("chain") or []))]
    return sorted(items, key=lambda e: (str(e.get("ended_at") or ""), str(e.get("run_id"))))


def _part(run_id: str, out: Outcome) -> str:
    return f"{run_id} {out.label}"


def after(root_run_id: str | None) -> str | None:
    """The closing line `review: ...` for the queued pending runs of a run tree; None when there is nothing to say. Never raises."""
    try:
        if os.environ.get("CPLAT_REVIEW") == "off" or not root_run_id:
            return None
        parts = []
        for entry in _pending(root_run_id):
            try:
                parts.append(_part(entry["run_id"], review_one(entry, DEFAULT_MODEL, False)))
            except Exception as e:  # noqa: BLE001
                parts.append(f"{entry['run_id']} pending (review error: {type(e).__name__})")
        return "review: " + "; ".join(parts) if parts else None
    except Exception as e:  # noqa: BLE001
        return f"review: {root_run_id} pending (review error: {type(e).__name__})"


# ---------------- the command ----------------

def _buffered(run_id: str) -> dict | None:
    for item in runs._safe_buffer():
        if item.get("run_id") == run_id and not item.get("followup"):
            return item
    return None


def _from_store(run_id: str) -> dict | None:
    slug = runs.configured_repo()
    if slug is None:
        return None
    today = runs.utcnow().date()
    try:
        first = datetime.datetime.strptime(run_id[:8], "%Y%m%d").date()
    except ValueError:
        first = today - datetime.timedelta(days=LOOKBACK_DAYS - 1)
    first = max(first, today - datetime.timedelta(days=LOOKBACK_DAYS - 1))
    days = [first + datetime.timedelta(days=n) for n in range((today - first).days + 1)]
    try:
        files = runs.open_store(slug).read(days, deadline=runs.monotonic() + runs.BUDGET_SECONDS)
    except Exception:  # noqa: BLE001
        return None
    for path, text in files:
        if path.rsplit("/", 1)[-1] == f"{run_id}.json":
            try:
                found = json.loads(text)
            except ValueError:
                continue
            if isinstance(found, dict):
                return found
    return None


def _find(run_id: str) -> dict:
    """The queue entry of `run_id`; a found record that `select` picks is queued first. Raises PlatformError."""
    entry = select.entries().get(run_id)
    if entry is not None:
        return entry
    rec = _buffered(run_id) or _from_store(run_id)
    if rec is None:
        raise PlatformError(f"run {run_id} not found on this machine or in the run store")
    select.note(rec)
    entry = select.entries().get(run_id)
    if entry is None:
        raise PlatformError(select.rule_text(rec, lambda other: other in select.entries()))
    return entry


def _review_one_run(run_id: str, model: str, again: bool) -> int:
    entry = _find(run_id)
    if entry.get("status") in ("reviewed", "unreviewable") and not again:
        have = entry.get("class") if entry.get("status") == "reviewed" else "unreviewable"
        raise PlatformError(f"run {run_id} already has a review ({have})", hint=f"cplat platform runs review {run_id} --again")
    out = review_one(entry, model, again)
    print(f"review {run_id}: {out.label}")
    return 0 if out.ok else 1


def _review_pending(model: str) -> int:
    todo = _pending()
    if not todo:
        print("no pending reviews")
        return 0
    counts = {"reviewed": 0, "unreviewable": 0, "pending": 0}
    for entry in todo:
        out = review_one(entry, model, False)
        counts[out.state] += 1
        print(f"review {entry['run_id']}: {out.label}")
    print(f"reviewed {counts['reviewed']}, unreviewable {counts['unreviewable']}, pending {counts['pending']}")
    return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="cplat platform runs review", description="Transcript review of a failed run (spec 287).")
    p.add_argument("run_id", nargs="?")
    p.add_argument("--again", action="store_true", help="review a run that has a review, and replace it")
    p.add_argument("--pending", action="store_true", help="review every queued run that has no review yet")
    p.add_argument("--model", default=DEFAULT_MODEL)
    ns = p.parse_args(argv)
    settings._check(ns.model, "--model")
    if ns.pending == bool(ns.run_id) or (ns.pending and ns.again):
        raise PlatformError("give one run id, or --pending (not with --again)",
                            hint="cplat platform runs review <run_id> [--again] [--model M]  |  cplat platform runs review --pending")
    return _review_pending(ns.model) if ns.pending else _review_one_run(ns.run_id, ns.model, ns.again)
