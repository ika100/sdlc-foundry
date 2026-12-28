"""Judge a reviewer's test-review reply against the seeded fixture (spec 230, AC-230.2).

The fixture is benchmark/seeds/test-review.json; the reply format is the reviewer's (`TEST FINDINGS: <tests> | <AC id> | <kind> | <what>`).
"""
from __future__ import annotations

import re

from testreview import KINDS

PREFIX = "TEST FINDINGS:"


def _test_name(raw: str) -> str:
    return re.sub(r"\[.*\]$", "", raw.strip().rsplit("::", 1)[-1]).strip()


def parse(reply: str) -> list[dict]:
    """The finding lines of a reply as `{"tests", "criterion", "kind", "what"}`; every other line is ignored."""
    found = []
    for line in reply.splitlines():
        line = line.strip()
        if line.startswith("- "):
            line = line[2:].strip()
        if line.startswith(PREFIX):
            line = line[len(PREFIX):].strip()
        parts = [p.strip() for p in line.split("|", 3)]
        if len(parts) != 4 or not all(parts) or parts[2] not in KINDS:
            continue
        tests = [_test_name(t) for t in parts[0].split(" + ")]
        found.append({"tests": tests, "criterion": parts[1], "kind": parts[2], "what": parts[3]})
    return found


def score(findings: list[dict], expected: dict) -> list[str]:
    """What the reply got wrong: seeds it missed, then findings on consistent tests. Empty: pass."""
    problems = []
    for seed in expected["seeds"]:
        wanted = set(seed["tests"])
        if not any(f["kind"] == seed["kind"] and wanted <= set(f["tests"]) for f in findings):
            problems.append(f"missed {seed['kind']}: " + " + ".join(seed["tests"]))
    named = {t for f in findings for t in f["tests"]}
    problems += [f"finding on a consistent test: {t}" for t in expected["consistent"] if t in named]
    return problems


def judge(reply: str, expected: dict) -> str | None:
    """None when the reply passes, else the problems in one line (at most 300 characters)."""
    problems = score(parse(reply), expected)
    return "; ".join(problems)[:300] if problems else None
