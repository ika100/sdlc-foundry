"""Spec 270: the ship units that run at once (design.md "dispatch_slots", "Remote claims", "Pace cap", "Cost reservation").

  ShipSlots                                  the ship holders (local units, live remote claims, units started this cycle) against `cap`
    .busy() -> str | None                    the `ship-busy` detail while `len(holders) >= cap`
    .overlap(files) -> str | None            the `overlaps` detail: the first holder whose plan files overlap `files`
    .take(item, files)                       a ship unit started in this cycle
    .doc() -> dict                           the `slots.ship` object of `status --json` and `plan --json`
  total(policy, state) -> int                `min(ship_slots, effective slots)`
  build(repo, slug, policy, state, units, gate, *, now=None, read_plans=True) -> ShipSlots
  plan_files(text) -> frozenset | None       the files of the tasks of a plan that are not done and not of another repo
  candidate_files(cand) -> frozenset | None  the same from the snapshot's plan of a ship candidate
  overlapping(mine, theirs, repo=None)       the paths of `mine` that overlap one of `theirs`, sorted
  live_claims(slug, now=None) -> [dict]      the remote ship claims under a live lease (`state.json["claims"]`)
  pace_cap(pace, total, running, now)        `(cap, "pace" | None)`: the weekly projection lowers the ship cap toward 1
  estimate_usd(slug, policy, state)          what one ship unit costs, or None
  budget_short(slug, policy, state, usage, ships) -> str | None   the detail of a `budget` hold, None while the day still covers one more

Remote claims are written by spec 265 (not built yet); this module only reads them.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import math
import statistics
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import dispatch_backlog
import dispatch_gate
import dispatch_ready
import dispatch_state as ds

GLOB_CHARS = "*?["
HISTORY_DAYS = 7
MAX_SHOWN = 3


@dataclass(frozen=True)
class Holder:
    name: str                      # unit id (local), item (claim or started this cycle)
    item: str                      # spec-259
    source: str                    # "unit" | "claim" | "cycle"
    files: frozenset[str] | None   # plan files of tasks not done; None = no readable plan


@dataclass
class ShipSlots:
    total: int
    configured: bool
    cap: int
    cap_reason: str | None
    holders: list[Holder] = field(default_factory=list)
    repo: Path | None = None

    def busy(self) -> str | None:
        return ", ".join(h.name for h in self.holders) if len(self.holders) >= self.cap else None

    def overlap(self, files: frozenset[str] | None) -> str | None:
        if not files:
            return None
        for h in self.holders:
            if h.files and (hits := overlapping(files, h.files, self.repo)):
                return f"{h.name}: {', '.join(hits[:MAX_SHOWN])}"
        return None

    def take(self, item: str, files: frozenset[str] | None) -> None:
        self.holders.append(Holder(name=item, item=item, source="cycle", files=files))

    def doc(self) -> dict:
        return {"total": self.total, "running": len(self.holders), "claims": sum(1 for h in self.holders if h.source == "claim"),
                "cap": self.cap, "cap_reason": self.cap_reason, "configured": self.configured}


# ---------------- how many ----------------

def _effective_slots(state: dict, policy) -> int:
    n = (state.get("steering") or {}).get("slots")
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else int(policy.values["slots"])


def total(policy, state: dict) -> int:
    return min(int(policy.values.get("ship_slots", 1)), _effective_slots(state, policy))


# ---------------- plan files and overlap ----------------

def _norm(entry: object) -> str:
    s = str(entry).strip()
    while s.startswith("./"):
        s = s[2:]
    return s


def plan_files(text: str | None) -> frozenset[str] | None:
    """The files of the tasks that are not done and not of another repo; None for no text, no tasks or an unparsable plan."""
    if not text:
        return None
    try:
        meta, _ = dispatch_backlog._split(text)
    except Exception:                                  # noqa: BLE001  # yaml errors of any kind: an unreadable plan holds nothing
        return None
    tasks = meta.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        return None
    out: set[str] = set()
    for t in tasks:
        if not isinstance(t, dict) or t.get("done") is True or t.get("repo"):
            continue
        files = t.get("files")
        if isinstance(files, list):
            out.update(n for f in files if (n := _norm(f)))
    return frozenset(out)


def candidate_files(cand) -> frozenset[str] | None:
    return plan_files((cand.spec or {}).get("plan"))


def _is_dir(entry: str, repo: Path | None) -> bool:
    return entry.endswith("/") or (repo is not None and (repo / entry).is_dir())


def _glob(entry: str) -> bool:
    return any(c in entry for c in GLOB_CHARS)


def _pair(a: str, b: str, repo: Path | None) -> bool:
    a, b = _norm(a), _norm(b)
    if a.rstrip("/") == b.rstrip("/"):
        return True
    for x, y in ((a, b), (b, a)):
        if _is_dir(x, repo) and y.startswith(x.rstrip("/") + "/"):
            return True
        if _glob(x) and fnmatch.fnmatchcase(y, x):
            return True
    return False


def overlapping(mine: frozenset[str], theirs: frozenset[str], repo: Path | None = None) -> list[str]:
    """The paths of `mine` that equal, lie under, or glob-match one of `theirs` (or the reverse); sorted."""
    return sorted(m for m in mine if any(_pair(m, t, repo) for t in theirs))


# ---------------- holders ----------------

def live_claims(slug: str, now: dt.datetime | None = None) -> list[dict]:
    now = ds.now() if now is None else now
    out = []
    for claim in (ds.load(slug).get("claims") or {}).values():
        if not isinstance(claim, dict) or claim.get("kind") != "ship" or claim.get("reported_at"):
            continue
        try:
            expires = dt.datetime.fromisoformat(str(claim.get("lease_expires_at")))
        except ValueError:
            continue
        if expires.tzinfo:
            expires = expires.astimezone().replace(tzinfo=None)
        if expires > now:
            out.append(claim)
    return out


def _read(path: Path) -> str | None:
    try:
        return path.read_text()
    except OSError:
        return None


def _show(repo: Path, branch: str, spec: str) -> str | None:
    p = subprocess.run(["git", "show", f"refs/remotes/origin/{branch}:docs/specs/{spec}/plan.md"], cwd=repo,
                       capture_output=True, text=True, check=False)
    return p.stdout if p.returncode == 0 else None


def _unit_holder(u: dict, read_plans: bool) -> Holder:
    files = None
    if read_plans and u.get("worktree") and u.get("spec"):
        files = plan_files(_read(Path(str(u["worktree"])) / "docs" / "specs" / str(u["spec"]) / "plan.md"))
    return Holder(name=str(u.get("unit")), item=str(u.get("item")), source="unit", files=files)


def _claim_holder(repo: Path, claim: dict, read_plans: bool) -> Holder:
    files = None
    if read_plans:
        spec = claim.get("spec")
        text = _show(repo, str(claim["branch"]), str(spec)) if claim.get("branch") and spec else None
        files = plan_files(text)
    item = str(claim.get("item"))
    return Holder(name=item, item=item, source="claim", files=files)


def build(repo: Path, slug: str, policy, state: dict, units: list[dict], gate: dispatch_gate.Gate, *,
          now: dt.datetime | None = None, read_plans: bool = True) -> ShipSlots:
    now = ds.now() if now is None else now
    n = total(policy, state)
    local = sorted((u for u in units if u.get("kind") == "ship" and u.get("status") not in dispatch_ready.ENDED),
                   key=lambda u: str(u.get("started_at") or ""))
    holders = [_unit_holder(u, read_plans) for u in local]
    holders += [_claim_holder(repo, c, read_plans) for c in live_claims(slug, now)]
    running = sum(1 for u in units if u.get("status") not in dispatch_ready.ENDED)
    cap, reason = pace_cap(gate.pace, n, running, now)
    return ShipSlots(total=n, configured="ship_slots" not in policy.defaulted, cap=cap, cap_reason=reason, holders=holders, repo=repo)


# ---------------- pace ----------------

def pace_cap(pace, total: int, running: int, now: dt.datetime) -> tuple[int, str | None]:
    """The ship units the weekly pace allows: `total` while the projection stays within the target, else fewer (at least 1)."""
    burn = getattr(pace, "week_burn", None)
    target = getattr(pace, "week_target", None)
    seven = getattr(pace, "seven_day", None)
    if pace is None or burn is None or target is None or seven is None or seven.used is None or not seven.resets_at:
        return total, None
    left = (dt.datetime.fromisoformat(seven.resets_at) - now).total_seconds() / 3600
    if left <= 0 or burn <= 0 or seven.used + burn * left <= target:
        return total, None
    per = burn / max(1, running)
    cap = max(1, min(total, math.floor((target - seven.used) / (per * left)))) if target > seven.used else 1
    return cap, ("pace" if cap < total else None)


# ---------------- cost reservation ----------------

def estimate_usd(slug: str, policy, state: dict) -> float | None:
    cost = ((policy.values.get("budget") or {}).get("per_unit") or {}).get("cost")
    if isinstance(cost, (int, float)) and not isinstance(cost, bool):
        return float(cost)
    cutoff = (ds.now() - dt.timedelta(days=HISTORY_DAYS)).strftime("%Y-%m-%d")
    ledger = state.get("ledger") or {}
    costs = []
    for h in state.get("history") or []:
        if h.get("kind") != "ship" or str(h.get("ended_at") or h.get("started_at") or "")[:10] < cutoff:
            continue
        spent = [float(v) for day in ledger.values() if isinstance(day, dict) and isinstance(v := (day.get("usd") or {}).get(h.get("unit")), (int, float))]
        if spent:
            costs.append(sum(spent))
    return statistics.median(costs) if costs else None


def budget_short(slug: str, policy, state: dict, usage, ships: ShipSlots) -> str | None:
    """The detail of a `budget` hold for one more ship unit, None while the daily USD limit covers it (or no limit or no holder)."""
    limit = (policy.values.get("budget") or {}).get("usd_per_day")
    if limit is None or isinstance(limit, bool) or not ships.holders:
        return None
    est = estimate_usd(slug, policy, state)
    if est is None:
        return "daily budget: no estimate of a ship unit's cost yet; one ship unit at a time"
    counted = state.get("counted_usd") or {}
    reserve = sum(max(0.0, est - float(counted.get(h.name) or 0)) if h.source == "unit" else est for h in ships.holders)
    left = limit - usage.usd - reserve
    if left < est:
        return f"daily budget: {dispatch_gate.usd(left)} left after the running ship units, a ship unit needs about {dispatch_gate.usd(est)}"
    return None


__all__ = ["Holder", "ShipSlots", "budget_short", "build", "candidate_files", "estimate_usd", "live_claims", "overlapping",
           "pace_cap", "plan_files", "total"]
