"""Spec 265: `cplat dispatch report-claim <outcome file>` on the dispatcher's machine (design.md "report-claim").

  report(repo, outcome_file) -> int     take an outcome document of a remote slot: check it, book its usage and readings, import its
                                        run records, release the GitHub claim and act on the outcome. Prints the lines.

Exit 0 reported or already reported, 1 refused (nothing written), 3 the claim was lost: the usage is booked, the outcome ignored.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import claim
import claim_docs
import dispatch_budget
import dispatch_claims
import dispatch_policy
import dispatch_remote
import dispatch_state as ds
import runs
import usage_cost
import usage_readings

STALE_EXIT = 3
RELEASE_REASON = "reported by the remote slot (cplat dispatch)"


def _refuse(text: str) -> int:
    print(f"ERROR: {text}", file=sys.stderr)
    return 1


def _is_num(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _cost(usage: dict, tokens: int) -> float:
    """The USD of a complete usage: the reported cost, else each model's tokens priced from the table; a part nobody can price is
    booked as `dispatch_budget._agent_cost` books an unknown model."""
    if _is_num(usage.get("cost_usd")):
        return float(usage["cost_usd"])
    prices = usage_cost.load_prices()
    parts = {m: c for m, c in (usage.get("by_model") or {}).items() if isinstance(c, dict)}
    if not parts:
        parts = {str(usage.get("model") or ""): usage["tokens"]}
    total = 0.0
    for model, counts in parts.items():
        priced = usage_cost.model_cost(prices, model, **{k: int(counts.get(k) or 0) for k in claim_docs.TOKEN_KEYS}) if model else None
        if priced is None:
            priced = dispatch_budget._agent_cost(sum(int(counts.get(k) or 0) for k in claim_docs.TOKEN_KEYS), None, model or None)[1]
        total += priced
    return total


def _booked(usage: dict) -> dict:
    if usage.get("complete") is not True:
        return {"tokens": None, "usd": None}
    tokens = sum(int(usage["tokens"].get(k) or 0) for k in claim_docs.TOKEN_KEYS)
    return {"tokens": tokens, "usd": _cost(usage, tokens)}


def _readings(doc: dict) -> None:
    found = doc.get("readings") or {}
    for window in ("five_hour", "seven_day"):
        points = [p for p in found.get(window) or [] if isinstance(p, dict) and _is_num(p.get("at")) and "used" in p]
        for point in sorted(points, key=lambda p: p["at"]):
            usage_readings.record_points({window: point}, "headless")


def _read(outcome_file: Path | str) -> tuple[dict | None, str | None]:
    """(document, None) or (None, the error line)."""
    try:
        doc = json.loads(Path(outcome_file).read_text())
    except OSError as e:
        return None, f"{outcome_file}: cannot read the outcome: {e.strerror or e}"
    except ValueError as e:
        return None, f"{outcome_file}: malformed outcome: not valid JSON ({str(e).splitlines()[0]})"
    if not isinstance(doc, dict):
        return None, f"{outcome_file}: malformed outcome: outcome: must be a JSON object"
    return doc, None


def _check(slug: str, name: str, doc: dict) -> tuple[dict | None, str | None]:
    """(record, None) or (None, error line): the order of the table, none of it writes."""
    schema = claim_docs.schema_of(doc)
    if schema is None:
        return None, f"{name}: malformed outcome: schema: must be an integer"
    if schema != claim_docs.SCHEMA:
        return None, f"{name}: outcome schema {schema} is not supported (expected {claim_docs.SCHEMA})"
    problems = claim_docs.validate_outcome(doc)
    if problems:
        return None, f"{name}: malformed outcome: {problems[0]}"
    cid = str(doc["claim_id"])
    record = dispatch_claims.load(slug, cid)
    if record is None:
        return None, f"unknown claim {cid} for {slug}"
    if "admission_value" not in doc:
        return None, f"{name}: malformed outcome: admission_value: missing"
    if doc["admission_value"] != record.get("admission_value"):
        return None, f"admission value of {cid} does not match its claim"
    return record, None


def report(repo: Path | str, outcome_file: Path | str) -> int:
    repo = Path(repo)
    policy = dispatch_policy.load(repo)
    slug = ds.slug_of(repo)
    expired = dispatch_remote.expire(repo, slug)
    for line in expired.lines:
        print(line)
    doc, error = _read(outcome_file)
    record = None
    if doc is not None:
        record, error = _check(slug, str(outcome_file), doc)
    if error or doc is None or record is None:
        if expired.needs:
            dispatch_remote.publish(repo, slug, policy, expired.needs)
        return _refuse(error or "malformed outcome")
    cid = str(doc["claim_id"])
    took: dict = {}

    def take(rec: dict) -> None:
        """Under the record's lock: only the first report of an `out` or an unreported `lost` claim is taken."""
        lost = rec.get("status") == "lost"
        if (rec.get("status") != dispatch_claims.BUILDING and not lost) or rec.get("reported_at") or rec.get("stale_reported"):
            return
        took["lost"] = lost
        rec.update(booked=_booked(doc["usage"]), reported_at=ds.stamp())
        if lost:
            rec["stale_reported"] = True

    record = dispatch_claims.update(slug, cid, take)
    if "lost" not in took:
        print(f"already reported: {cid}")
        if expired.needs:
            dispatch_remote.publish(repo, slug, policy, expired.needs)
        return 0
    dispatch_budget.book(slug, ds.all_units(slug))
    _readings(doc)
    runs.import_records(doc["run_record"])
    if took["lost"]:
        print(f"stale claim {cid}: usage booked, outcome ignored")
        dispatch_remote.publish(repo, slug, policy, expired.needs)
        return STALE_EXIT
    print(f"reported {cid}: {doc['outcome']}")
    dispatch_remote.claim_event(slug, cid, str(doc["outcome"]))
    if record.get("issues"):
        claim.release(repo, record["issues"], RELEASE_REASON)
    step = dispatch_remote.end(repo, slug, record, doc)
    for line in step.lines:
        print(line)
    dispatch_remote.publish(repo, slug, policy, [*expired.needs, *step.needs])
    return 0
