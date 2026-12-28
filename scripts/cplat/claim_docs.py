"""The two documents of a remote slot (spec 265): the claim the dispatcher hands out and the outcome the slot reports back.

Pure module both machines share: it builds each document from inputs and checks it field by field, and it issues the hash that
ties a claim to the text of its issue. No I/O and no imports of dispatcher modules. The tables are in the design of spec 265
and on the public page `docs/JSON-OUTPUTS.md`. The caller checks `schema` through `schema_of`, so the line "schema <n> is not
supported" is theirs.
"""
from __future__ import annotations

import hashlib
import re

SCHEMA = 1
OUTCOMES = ("ready-to-land", "done", "escalated", "unfinished", "usage-limit")
KINDS = ("fix", "ship")
MODES = ("single", "team")
VALUE_LIMIT = 4096
BUDGET_KEYS = ("minutes", "invocations", "reruns", "cost")

CLAIM_ID = re.compile(r"^(issue-\d+|spec-\d{3,})\.\d+-[0-9a-f]{8}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

# The claim fields in the order of the document (a claim record carries more; these are handed out).
CLAIM_FIELDS = ("schema", "claim_id", "repo", "unit", "item", "kind", "mode", "spec", "branch", "base", "approve", "task",
                "budget", "loop_guard", "lease_expires_at", "resume", "resume_commit", "answer", "admission_value", "issue", "run_id")
TOKEN_KEYS = ("input", "output", "cache_read", "cache_write")


def issue_sha256(title: str, body: str) -> str:
    """64 lowercase hex of the UTF-8 text `title + "\\n" + body`."""
    return hashlib.sha256((title + "\n" + body).encode("utf-8")).hexdigest()


def schema_of(doc: object) -> int | None:
    """The `schema` of a document, None when it is no object or has no integer schema."""
    value = doc.get("schema") if isinstance(doc, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def claim_doc(record: dict, *, repo: str) -> dict:
    """The claim document from a claim record: exactly the claim fields, in order; `schema` and `repo` are set here."""
    issue = record.get("issue")
    doc = {name: record.get(name) for name in CLAIM_FIELDS}
    doc["schema"], doc["repo"] = SCHEMA, repo
    doc["issue"] = None if issue is None else {k: issue.get(k) for k in ("number", "title", "body", "sha256")}
    return doc


def outcome_doc(claim: dict, **fields: object) -> dict:
    """An outcome document for `claim`: `claim_id`, `unit` and `admission_value` are copied from it, the rest comes from `fields`."""
    doc: dict = {"schema": SCHEMA, "claim_id": claim.get("claim_id"), "unit": claim.get("unit"),
                 "admission_value": claim.get("admission_value")}
    doc.update({k: v for k, v in fields.items() if k not in ("schema", "claim_id", "unit", "admission_value")})
    return doc


# ---------------------------------------------------------------- checks

def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _num(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _str(doc: dict, name: str, problems: list[str], *, null: bool = False, label: str | None = None) -> str | None:
    label = label or name
    if name not in doc:
        problems.append(f"{label}: missing")
        return None
    value = doc[name]
    if value is None:
        if not null:
            problems.append(f"{label}: must not be null")
        return None
    if not isinstance(value, str):
        problems.append(f"{label}: must be a string")
        return None
    return value


def _object(doc: dict, name: str, problems: list[str], *, null: bool = False) -> dict | None:
    if name not in doc:
        problems.append(f"{name}: missing")
        return None
    value = doc[name]
    if value is None and null:
        return None
    if not isinstance(value, dict):
        problems.append(f"{name}: must be an object" + (" or null" if null else ""))
        return None
    return value


def _choice(value: str | None, name: str, allowed: tuple[str, ...], problems: list[str]) -> None:
    if value is not None and value not in allowed:
        problems.append(f"{name}: must be one of {', '.join(allowed)}")


def _counts(value: object, label: str, problems: list[str]) -> None:
    """`{input, output, cache_read, cache_write}`, each a non-negative integer."""
    if not isinstance(value, dict):
        problems.append(f"{label}: must be an object")
        return
    for key in TOKEN_KEYS:
        if key not in value:
            problems.append(f"{label}.{key}: missing")
        elif not _int(value[key]) or value[key] < 0:
            problems.append(f"{label}.{key}: must be a non-negative integer")


def _bounded(value: str | None, name: str, problems: list[str]) -> None:
    if value is not None and len(value) > VALUE_LIMIT:
        problems.append(f"{name}: longer than {VALUE_LIMIT} characters")


def validate_claim(doc: object) -> list[str]:
    """Problems of a claim document as `<field>: <why>`, `[]` when it is valid (`schema` is checked by the caller)."""
    if not isinstance(doc, dict):
        return ["claim: must be a JSON object"]
    problems: list[str] = []
    claim_id = _str(doc, "claim_id", problems)
    if claim_id is not None and not CLAIM_ID.match(claim_id):
        problems.append("claim_id: must be <unit>-<8 lowercase hex>")
    for name in ("repo", "unit", "item", "branch", "base", "task", "lease_expires_at", "run_id"):
        _str(doc, name, problems)
    kind = _str(doc, "kind", problems)
    _choice(kind, "kind", KINDS, problems)
    _choice(_str(doc, "mode", problems), "mode", MODES, problems)
    _str(doc, "spec", problems, null=True)
    _str(doc, "approve", problems, null=True)
    _str(doc, "answer", problems, null=True)
    _bounded(_str(doc, "admission_value", problems, null=True), "admission_value", problems)
    budget = _object(doc, "budget", problems)
    for key, value in (budget or {}).items():
        if key not in BUDGET_KEYS:
            problems.append(f"budget.{key}: unknown key")
        elif not (_num(value) or value == "off"):
            problems.append(f"budget.{key}: must be a number or \"off\"")
    guard = _object(doc, "loop_guard", problems)
    if guard is not None:
        for key in ("calls", "minutes"):
            if key not in guard:
                problems.append(f"loop_guard.{key}: missing")
            elif not _int(guard[key]):
                problems.append(f"loop_guard.{key}: must be an integer")
    if "resume" not in doc:
        problems.append("resume: missing")
    elif not isinstance(doc["resume"], bool):
        problems.append("resume: must be a boolean")
    commit = _str(doc, "resume_commit", problems, null=True)
    if doc.get("resume") is True and (commit is None or not _COMMIT.match(commit)):
        problems.append("resume_commit: must be a 40-hex commit when resume is true")
    elif commit is not None and not _COMMIT.match(commit):
        problems.append("resume_commit: must be a 40-hex commit")
    issue = _object(doc, "issue", problems, null=True)
    if issue is None and "issue" in doc and kind == "fix":
        problems.append("issue: a fix needs the text of its issue")
    elif issue is not None:
        if kind == "ship":
            problems.append("issue: must be null for a ship")
        if "number" not in issue:
            problems.append("issue.number: missing")
        elif not _int(issue["number"]):
            problems.append("issue.number: must be an integer")
        _str(issue, "title", problems, label="issue.title")
        _str(issue, "body", problems, label="issue.body")
        digest = _str(issue, "sha256", problems, label="issue.sha256")
        if digest is not None and not _SHA256.match(digest):
            problems.append("issue.sha256: must be 64 lowercase hex")
    return problems


def validate_outcome(doc: object) -> list[str]:
    """Problems of an outcome document as `<field>: <why>`, `[]` when it is valid (`schema` is checked by the caller)."""
    if not isinstance(doc, dict):
        return ["outcome: must be a JSON object"]
    problems: list[str] = []
    claim_id = _str(doc, "claim_id", problems)
    if claim_id is not None and not CLAIM_ID.match(claim_id):
        problems.append("claim_id: must be <unit>-<8 lowercase hex>")
    _str(doc, "unit", problems)
    _bounded(_str(doc, "admission_value", problems, null=True), "admission_value", problems)
    outcome = _str(doc, "outcome", problems)
    _choice(outcome, "outcome", OUTCOMES, problems)
    commit = _str(doc, "head_commit", problems, null=True)
    if commit is not None and not _COMMIT.match(commit):
        problems.append("head_commit: must be a 40-hex commit")
    _str(doc, "pull_request", problems, null=True)
    _str(doc, "reset_at", problems, null=True)
    _str(doc, "ended_at", problems)
    usage = _object(doc, "usage", problems)
    if usage is not None:
        if "tokens" not in usage:
            problems.append("usage.tokens: missing")
        else:
            _counts(usage["tokens"], "usage.tokens", problems)
        by_model = usage.get("by_model")
        if "by_model" not in usage:
            problems.append("usage.by_model: missing")
        elif not isinstance(by_model, dict):
            problems.append("usage.by_model: must be an object")
        else:
            for model, counts in by_model.items():
                _counts(counts, f"usage.by_model.{model}", problems)
        _str(usage, "model", problems, null=True, label="usage.model")
        if "cost_usd" not in usage:
            problems.append("usage.cost_usd: missing")
        elif usage["cost_usd"] is not None and not _num(usage["cost_usd"]):
            problems.append("usage.cost_usd: must be a number or null")
        if "complete" not in usage:
            problems.append("usage.complete: missing")
        elif not isinstance(usage["complete"], bool):
            problems.append("usage.complete: must be a boolean")
    readings = _object(doc, "readings", problems, null=True)
    for window in ("five_hour", "seven_day"):
        if readings is not None and not isinstance(readings.get(window), list):
            problems.append(f"readings.{window}: must be an array")
    escalation = _object(doc, "escalation", problems, null=True)
    if escalation is not None:
        for key in ("cause", "reason"):
            if not isinstance(escalation.get(key), str):
                problems.append(f"escalation.{key}: must be a string")
    if "run_record" not in doc:
        problems.append("run_record: missing")
    elif not isinstance(doc["run_record"], list):
        problems.append("run_record: must be an array")
    return problems
