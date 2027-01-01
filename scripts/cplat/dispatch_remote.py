"""Spec 265: the ends of remote units on the dispatcher (design.md "report-claim", "Lease expiry").

  expire(repo, slug) -> Step            every `out` claim whose lease passed is `lost`; records older than 90 days go
  end(repo, slug, record, outcome) -> Step   the action an outcome calls for: land, done, escalate, unfinished, usage-limit
  land(repo, slug, claim_id) -> int     land the claim's pull request in a transient checkout (the hidden `land-claim` verb)
  advance_landings(repo, slug) -> Step  a `landing` claim whose land process died: take its result, start it again, or stuck
  land_alive(pid)                       the pid runs `dispatch report-claim` or `dispatch land-claim`
  publish(repo, slug, policy, needs)    the gate's needs plus `needs` into the inbox, then the notifications

The functions print nothing and return the lines. A remote unit is its claim record seen as a unit dict without `worktree`, so the
local end path (`dispatch_units._end`, `escalate`, `finish_done`) serves it. `dispatch_cycle` imports this module, never the other way.
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

import claim
import dispatch_budget
import dispatch_claims
import dispatch_gate
import dispatch_notify
import dispatch_state as ds
import dispatch_units as du
import events
import runs
import usage_readings
from core import PlatformError

KEEP_DAYS = 90
LOST_TWICE = "slot lost twice"
LEASE_RAN_OUT = "lease ran out"
COUNTED = ("unfinished", "lost")        # the previous remote ends that make a second one `stuck`


# ---------------- seams ----------------

def origin_head(repo: Path | str, branch: str) -> str | None:   # tests replace this
    """The commit `branch` points to on the repo's origin; None when it is not there."""
    out = du.git(["ls-remote", "origin", f"refs/heads/{branch}"], cwd=repo, check=False)
    return out.split()[0] if out.split() else None


def spawn_land(repo: Path | str, slug: str, rec: dict) -> int:   # tests replace this
    """Start `cplat dispatch land-claim <claim_id>` detached. Returns its pid. Raises OSError."""
    env = {**os.environ}
    if rec.get("run_id"):
        env["CPLAT_RUN_PARENT"] = rec["run_id"]
    env = du._app_env(Path(repo), _view(rec), env)
    cmd = [*du.cplat_cmd(), "dispatch", "land-claim", rec["claim_id"], "--repo", str(repo)]
    return du._detach(cmd, repo, env, dispatch_claims.path(slug, rec["claim_id"]).with_suffix(".land.log"))


def land_alive(pid: int | None) -> bool:
    """True while the process runs and is a `dispatch report-claim` or `dispatch land-claim` (a reused pid is not ours)."""
    if not pid:
        return False
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        if done == pid:
            return False
    except ChildProcessError:
        pass
    except OSError:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, check=False)
    if out.returncode != 0 or not out.stdout.strip():
        return False
    return "dispatch report-claim" in out.stdout or "dispatch land-claim" in out.stdout


# ---------------- helpers ----------------

def _view(rec: dict) -> dict:
    """The claim record as a unit dict without a worktree."""
    booked = rec.get("booked") if isinstance(rec.get("booked"), dict) else {}
    return {"unit": rec.get("unit"), "item": rec.get("item"), "key": rec.get("key"), "kind": rec.get("kind"), "mode": rec.get("mode"),
            "branch": rec.get("branch"), "spec": rec.get("spec"), "tracks": rec.get("tracks") or [], "run_id": rec.get("run_id"),
            "started_at": rec.get("claimed_at"), "tokens": booked.get("tokens"), "pr": rec.get("pr"), "claim_id": rec.get("claim_id"),
            "log": None, "draft_pr": None}


def _mark(slug: str, claim_id: str, **fields) -> dict:
    return dispatch_claims.update(slug, claim_id, lambda r: r.update(fields))


def _previous(slug: str, rec: dict) -> dict | None:
    """The item's previous remote end when it was `unfinished` or `lost` (and not already the end that made it stuck)."""
    prev = dispatch_claims.last_end(slug, str(rec.get("key")))
    if prev and prev.get("claim_id") != rec.get("claim_id") and prev.get("status") in COUNTED and not prev.get("stuck"):
        return prev
    return None


def _twice_unfinished(unit: dict) -> str:
    return f"unit {unit['unit']} ended twice without finishing (cause environment); log: remote slot {unit['claim_id']}"


def _abandon(slug: str, rec: dict, outcome: str, reason: str | None = None) -> None:
    """The ends that leave the item ready: the run record `abandoned`, the history entry."""
    view = _view(rec)
    remote = {"claim_id": rec["claim_id"], "outcome": outcome}
    if reason:
        remote["reason"] = reason
    runs.finish(rec.get("run_id"), "abandoned", fields={"tokens": view["tokens"], "remote": remote})
    ds.history_add(slug, {"unit": view["unit"], "item": view["item"], "kind": view["kind"], "outcome": outcome, "pr": rec.get("pr"),
                          "tokens": view["tokens"], "reason": reason, "started_at": view["started_at"], "ended_at": ds.stamp(),
                          "run_id": view["run_id"]})


def _stuck(repo: Path, slug: str, rec: dict, reason: str, stuck_reason: str) -> du.Step:
    return du.escalate(repo, slug, _view(rec), reason, "environment", status="stuck", event="stuck", stuck_reason=stuck_reason)


# ---------------- lease expiry ----------------

def expire(repo: Path | str, slug: str) -> du.Step:
    repo, out = Path(repo), du.Step()
    now = ds.now()
    for rec in dispatch_claims.records(slug):
        if rec.get("status") == dispatch_claims.BUILDING and dispatch_claims._lapsed(rec, now):
            step = _lost(repo, slug, rec)
            out.lines += step.lines
            out.needs += step.needs
    _prune(slug, now)
    return out


def _lost(repo: Path, slug: str, rec: dict) -> du.Step:
    cid = str(rec["claim_id"])
    prev = _previous(slug, rec)
    twice = prev is not None and prev.get("status") == "lost"
    stuck = prev is not None
    done = dispatch_claims.update(slug, cid, lambda r: r.update(status="lost", ended_at=ds.stamp(), **({"stuck": True} if stuck else {})))
    claim_event(slug, cid, "lost")
    line = f"lease expired {done['unit']}: {cid}"
    if stuck:
        reason = LOST_TWICE if twice else _twice_unfinished(_view(done))
        step = _stuck(repo, slug, done, reason, reason)
        return du.Step([line, *step.lines], step.needs)
    numbers = du._issues_of(_view(done))
    if numbers:
        claim.release(repo, numbers, f"the lease of remote slot {cid} ran out (cplat dispatch)")
    _abandon(slug, done, "lost", LEASE_RAN_OUT)
    return du.Step([line])


def _prune(slug: str, now: dt.datetime) -> None:
    limit = now - dt.timedelta(days=KEEP_DAYS)
    for rec in dispatch_claims.records(slug):
        if rec.get("status") in dispatch_claims.OPEN:
            continue
        when = dispatch_claims._naive(rec.get("ended_at") or rec.get("claimed_at"), now)
        if when is not None and when < limit:
            for p in (dispatch_claims.path(slug, str(rec["claim_id"])), dispatch_claims.path(slug, str(rec["claim_id"])).with_suffix(".lock"),
                      dispatch_claims.path(slug, str(rec["claim_id"])).with_suffix(".land.log")):
                p.unlink(missing_ok=True)


# ---------------- the outcome's actions ----------------

def end(repo: Path | str, slug: str, record: dict, outcome_doc: dict) -> du.Step:
    repo = Path(repo)
    cid, outcome = str(record["claim_id"]), str(outcome_doc.get("outcome"))
    rec = dispatch_claims.load(slug, cid) or record
    pr = outcome_doc.get("pull_request") or rec.get("pr")
    seen = {"outcome": outcome, "pr": pr, "head_commit": outcome_doc.get("head_commit") or rec.get("head_commit")}
    prev = _previous(slug, rec)
    if outcome == "ready-to-land":
        rec = _mark(slug, cid, **seen, status=dispatch_claims.LANDING, land_starts=1, landed=None, landed_summary=None, landed_cause=None)
        lines = [f"landing {rec['unit']}: {pr}"]
        land(repo, slug, cid)
        step = _landed(repo, slug, dispatch_claims.load(slug, cid) or rec)
        return du.Step(lines + step.lines, step.needs)
    if outcome == "done":
        rec = _mark(slug, cid, **seen)
        lines = du.finish_done(repo, slug, _view(rec), pr)
        _mark(slug, cid, status="done", ended_at=ds.stamp())
        return du.Step(lines)
    if outcome == "escalated":
        rec = _mark(slug, cid, **seen)
        esc = outcome_doc.get("escalation") or {}
        step = du.escalate(repo, slug, _view(rec), str(esc.get("reason") or "the remote run escalated"), esc.get("cause"), pr=pr)
        _mark(slug, cid, status="escalated", ended_at=ds.stamp())
        return step
    if outcome == "unfinished":
        if prev is not None:
            rec = _mark(slug, cid, **seen)
            step = _stuck(repo, slug, rec, _twice_unfinished(_view(rec)), _twice_unfinished(_view(rec)))
            _mark(slug, cid, status="stuck", ended_at=ds.stamp())
            return step
        rec = _mark(slug, cid, **seen, status="unfinished", ended_at=ds.stamp())
        _abandon(slug, rec, "unfinished")
        return du.Step([f"unfinished {rec['unit']}: ready again"])
    if outcome == "usage-limit":
        until = _epoch(outcome_doc.get("reset_at"))
        usage_readings.record_limit(until=until, reset_known=until is not None,
                                    message=f"usage limit reported by the remote slot of {cid}")
        rec = _mark(slug, cid, **seen, status="usage-limit", ended_at=ds.stamp())
        _abandon(slug, rec, "usage-limit")
        return du.Step([f"usage-limit {rec['unit']}: starts held until the reset"])
    raise PlatformError(f"unknown outcome {outcome!r} of claim {cid}")


def _epoch(text: object) -> float | None:
    if not text:
        return None
    try:
        return dt.datetime.fromisoformat(str(text)).timestamp()
    except ValueError:
        return None


# ---------------- landing ----------------

def land(repo: Path | str, slug: str, claim_id: str) -> int:
    """Wait for the checks of the claim's pull request and merge it in a transient checkout, under the merge lock. The record gets
    `landed` (`merged`, `red`, `closed`, `merge-failed`), `landed_summary` and `landed_cause`. Exit 0 when merged."""
    rec = dispatch_claims.load(slug, claim_id)
    if not rec or not rec.get("pr"):
        raise PlatformError(f"no claim {claim_id} with a pull request in {ds.base(slug)}", "`cplat dispatch status` lists the claims")
    repo, branch = Path(repo), str(rec["branch"])
    _mark(slug, claim_id, land_pid=os.getpid(), landed=None, landed_summary=None, landed_cause=None)
    try:
        head = origin_head(repo, branch) or rec.get("head_commit")
        if not head:
            landed, summary, cause = "merge-failed", f"the branch {branch} is not on GitHub", None
        else:
            try:
                with dispatch_claims.checkout(repo, slug, claim_id, branch, str(head)) as wt:
                    landed, summary, cause, _ = du.land_pr(wt, slug, str(rec["pr"]))
            except RuntimeError as e:
                landed, summary, cause = "merge-failed", str(e), None
        _mark(slug, claim_id, landed="red" if cause else landed, landed_summary=summary, landed_cause=cause)
        return 0 if landed == "merged" else 1
    finally:
        _mark(slug, claim_id, land_pid=None)


def _landed(repo: Path, slug: str, rec: dict) -> du.Step:
    """Act on the result of a land: done, or escalate (red, closed, merge-failed). Needs `landed` to be set."""
    cid, landed = str(rec["claim_id"]), rec.get("landed")
    summary = du._one_line(rec.get("landed_summary")) or None
    if landed == "merged":
        lines = du.finish_done(repo, slug, _view(rec), rec.get("pr"))
        _mark(slug, cid, status="done", ended_at=ds.stamp())
        claim_event(slug, cid, "done")
        return du.Step(lines)
    if landed == "red":
        cause = rec.get("landed_cause") or "code"
        if cause != "code":
            summary = " ".join(str(rec.get("landed_summary") or "").split()) or summary
        reason = summary or "the checks of the pull request are red"
    else:
        cause = "decision"
        reason = summary or f"the pull request could not be merged ({landed})"
    step = du.escalate(repo, slug, _view(rec), reason, cause, event="red", pr=rec.get("pr"))
    _mark(slug, cid, status="escalated", ended_at=ds.stamp())
    claim_event(slug, cid, "escalated")
    return step


def claim_event(slug: str, claim_id: str, outcome: str) -> None:
    """The `run-ended` event of a claim on the dispatcher's machine (never raises)."""
    events.emit("run-ended", repo=slug, ref=claim_id, run_kind="dispatch", outcome=outcome)


def advance_landings(repo: Path | str, slug: str) -> du.Step:
    repo, out = Path(repo), du.Step()
    for rec in dispatch_claims.records(slug):
        if rec.get("status") != dispatch_claims.LANDING or land_alive(rec.get("land_pid")):
            continue
        cid = str(rec["claim_id"])
        if rec.get("landed"):
            step = _landed(repo, slug, rec)
        elif int(rec.get("land_starts") or 0) < du.MAX_STARTS:
            n = int(rec.get("land_starts") or 0) + 1
            rec = _mark(slug, cid, land_starts=n, landed=None, landed_cause=None, landed_summary=None)
            try:
                pid = spawn_land(repo, slug, rec)
            except OSError as e:
                _mark(slug, cid, land_pid=None, landed="merge-failed", landed_summary=f"the land process could not be started: {e}")
                continue
            _mark(slug, cid, land_pid=pid)
            step = du.Step([f"landing {rec['unit']}: {rec.get('pr')}"])
        else:
            reason = _twice_unfinished(_view(rec))
            step = _stuck(repo, slug, rec, reason, reason)
            _mark(slug, cid, status="stuck", ended_at=ds.stamp())
            claim_event(slug, cid, "escalated")
        out.lines += step.lines
        out.needs += step.needs
    return out


# ---------------- needs ----------------

def publish(repo: Path | str, slug: str, policy, needs: list[dict]) -> None:
    """The cycle's tail: the gate's needs and `needs` into the inbox, then the notifications (a failure is printed, never raised)."""
    gate = dispatch_gate.gate(slug, policy, ds.load(slug), dispatch_budget.usage_today(slug))
    dispatch_notify.write_needs(slug, gate.needs + list(needs))
    try:
        dispatch_notify.notify_pass(Path(repo), slug)
    except Exception as err:  # noqa: BLE001  a failing notification never stops the dispatcher
        print(f"notify failed: {str(err).splitlines()[0] if str(err) else type(err).__name__}", file=sys.stderr)
