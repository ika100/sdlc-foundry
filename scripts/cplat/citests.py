"""Spec 238: the CI test core shared by the shard plugin and the ci-* scripts (standard library only).

Imported by `tests/cplat/sharding.py` (a pytest plugin), so it must not import other cplat modules.
"""
from __future__ import annotations

import hashlib
import json
import statistics
from dataclasses import dataclass
from pathlib import Path

RERUN_LIMIT = 5
BALANCE = 1.1
NO_DURATIONS = "no recorded durations: round-robin split"
NO_QUARANTINE = "quarantine list unavailable: all tests blocking"
TITLE_PREFIX = "[auto] flaky test: "
_ID_MAX = 100 - len(TITLE_PREFIX)


def signature(test_id: str) -> str:
    return "flaky:" + hashlib.sha256(test_id.encode()).hexdigest()[:16]


def title(test_id: str) -> str:
    if len(test_id) > _ID_MAX:
        test_id = "…" + test_id[-(_ID_MAX - 1):]
    return TITLE_PREFIX + test_id


def tail(text: str, n: int = 40) -> str:
    return "\n".join(text.rstrip().splitlines()[-n:])


@dataclass
class Plan:
    durations: dict[str, float] | None
    quarantine: dict[str, int] | None
    notes: list[str]


def load_plan(path: str | Path | None) -> Plan:
    """Read shard-plan.json; anything unreadable means round-robin and no quarantine."""
    fallback = Plan(None, None, [NO_DURATIONS, NO_QUARANTINE])
    if path is None:
        return fallback
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        durations, quarantine = data.get("durations"), data.get("quarantine")
        if durations is not None:
            durations = {str(k): float(v) for k, v in durations.items()}
        if quarantine is not None:
            quarantine = {str(k): int(v) for k, v in quarantine.items()}
        notes = [str(n) for n in data.get("notes") or []]
    except (OSError, ValueError, TypeError, AttributeError):
        return fallback
    if durations is None and NO_DURATIONS not in notes:
        notes.append(NO_DURATIONS)
    if quarantine is None and NO_QUARANTINE not in notes:
        notes.append(NO_QUARANTINE)
    return Plan(durations, quarantine, notes)


def split(node_ids: list[str], durations: dict[str, float] | None, total: int) -> tuple[list[list[str]], list[float] | None]:
    """Longest-first split into `total` shards (integer centiseconds, ties to the lower shard); round-robin without durations."""
    shards: list[list[str]] = [[] for _ in range(total)]
    if not durations:
        for k, node_id in enumerate(node_ids):
            shards[k % total].append(node_id)
        return shards, None
    median = statistics.median(durations.values())
    cs = {i: round(durations.get(i, median) * 100) for i in node_ids}
    sums = [0] * total
    for node_id in sorted(node_ids, key=lambda x: (-cs[x], x)):
        k = sums.index(min(sums))
        shards[k].append(node_id)
        sums[k] += cs[node_id]
    return shards, [s / 100 for s in sums]
