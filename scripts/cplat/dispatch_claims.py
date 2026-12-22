"""Spec 265: the claim store of the dispatcher (design.md "Data").

One JSON record per remote claim under `<base>/claims/<claim_id>.json`, written with `ds.write_json` under the record's own lock
(`<claim_id>.lock`). `start_lock` serialises the steps that hand out an item. The module imports only `dispatch_state`, because
`dispatch_units`, `dispatch_cycle` and `dispatch_budget` import it.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import re
import secrets
import shutil
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import dispatch_state as ds

BUILDING = "out"
LANDING = "landing"
OPEN = (BUILDING, LANDING)


def _dir(slug: str) -> Path:
    return ds.base(slug) / "claims"


def path(slug: str, claim_id: str) -> Path:
    return _dir(slug) / f"{claim_id}.json"


def load(slug: str, claim_id: str) -> dict | None:
    return ds.read_json(path(slug, claim_id))


def records(slug: str) -> list[dict]:
    """All claim records, oldest first (by `claimed_at`, then id)."""
    out = [doc for p in _dir(slug).glob("*.json") if (doc := ds.read_json(p)) is not None and doc.get("claim_id")]
    return sorted(out, key=lambda d: (str(d.get("claimed_at") or ""), str(d["claim_id"])))


def update(slug: str, claim_id: str, fn: Callable[[dict], dict | None]) -> dict:
    """Read-modify-write of one record under its lock. `fn` changes the record in place (or returns the new one)."""
    with ds._flock(_dir(slug) / f"{claim_id}.lock"):
        rec = load(slug, claim_id) or {"schema": 1, "claim_id": claim_id}
        out = fn(rec)
        if isinstance(out, dict):
            rec = out
        ds.write_json(path(slug, claim_id), rec)
        return rec


def start_lock(slug: str) -> contextlib.AbstractContextManager[int]:
    return ds._flock(_dir(slug) / "start.lock")


def _naive(text: object, now: dt.datetime) -> dt.datetime | None:
    try:
        when = dt.datetime.fromisoformat(str(text))
    except ValueError:
        return None
    if when.tzinfo is not None:
        when = when.astimezone(now.astimezone().tzinfo).replace(tzinfo=None) if now.tzinfo else when.astimezone().replace(tzinfo=None)
    return when


def _lapsed(rec: dict, now: dt.datetime) -> bool:
    when = _naive(rec.get("lease_expires_at"), now)
    return when is not None and when <= now


def live(slug: str, now: dt.datetime | None = None) -> list[dict]:
    """Claims still holding their item: `out` with the lease not passed, or `landing`."""
    now = now or ds.now()
    return [r for r in records(slug)
            if r.get("status") == LANDING or (r.get("status") == BUILDING and not _lapsed(r, now))]


def live_key(slug: str, key: str) -> str | None:
    for r in live(slug):
        if r.get("key") == key:
            return str(r["claim_id"])
    return None


def live_count(slug: str) -> int:
    """Building claims only: a landing claim holds no build slot."""
    return sum(1 for r in live(slug) if r.get("status") == BUILDING)


def held_keys(slug: str) -> dict[str, str]:
    return {str(r["key"]): str(r["claim_id"]) for r in live(slug) if r.get("key")}


def slot_rows(slug: str) -> list[dict]:
    return [{"slot": r.get("slot"), "status": "landing" if r.get("status") == LANDING else "running", "unit": r.get("unit")}
            for r in live(slug)]


def booking_units(slug: str) -> list[dict]:
    out = []
    for r in records(slug):
        booked = r.get("booked")
        if isinstance(booked, dict):
            result = {"ended_at": r.get("reported_at"), "tokens": booked.get("tokens"), "cost_usd": booked.get("usd")}
            out.append({"unit": r.get("unit"), "result": result})
        else:
            out.append({"unit": r.get("unit"), "result": None})
    return out


def unknown_today(slug: str) -> list[str]:
    """Units of today's lost claims whose usage no report has brought."""
    today = ds.today()
    return [str(r.get("unit")) for r in records(slug)
            if r.get("status") == "lost" and not r.get("stale_reported")
            and str(r.get("ended_at") or r.get("lease_expires_at") or "").startswith(today)]


def _ended(rec: dict) -> bool:
    return rec.get("status") not in OPEN and rec.get("status") is not None


def last_end(slug: str, key: str) -> dict | None:
    """The newest ended record of the item."""
    for r in reversed(records(slug)):
        if r.get("key") == key and _ended(r):
            return r
    return None


def _ancestor(repo: Path | str, old: str, new: str) -> bool:
    p = subprocess.run(["git", "merge-base", "--is-ancestor", old, new], cwd=repo, capture_output=True, text=True, check=False)
    return p.returncode == 0


def resume_commit(repo: Path | str, slug: str, key: str, origin_head: str | None) -> str | None:
    """The head the last outcome reported, or the newest answer commit the dispatcher pushed on top of it; None when none."""
    if not origin_head:
        return None
    for r in reversed(records(slug)):
        head = r.get("head_commit")
        if r.get("key") != key or not _ended(r) or not head:
            continue
        answer = r.get("answer_commit")
        for cand in ([answer] if answer and _ancestor(repo, head, answer) else []) + [head]:
            if _ancestor(repo, cand, origin_head):
                return str(cand)
        return None
    return None


def new_id(unit: str) -> str:
    return f"{re.sub(r'[^A-Za-z0-9]+', '-', unit).strip('-')}-{secrets.token_hex(4)}"


def _git(args: list[str], cwd: Path | str) -> str:
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {(p.stderr or p.stdout).strip()}")
    return p.stdout.strip()


@contextlib.contextmanager
def checkout(repo: Path | str, slug: str, name: str, branch: str, commit: str) -> Iterator[Path]:
    """A transient shared clone of `repo` on `branch` at `commit`, its origin the repo's own origin URL."""
    dest = _dir(slug) / "checkouts" / name
    shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        url = _git(["remote", "get-url", "origin"], repo)
        _git(["clone", "-q", "--shared", str(repo), str(dest)], repo)
        _git(["remote", "set-url", "origin", url], dest)
        _git(["fetch", "-q", "origin", branch], dest)
        _git(["checkout", "-q", "-B", branch, commit], dest)
        yield dest
    finally:
        shutil.rmtree(dest, ignore_errors=True)
