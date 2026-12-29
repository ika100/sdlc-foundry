"""Spec 238: the CI test core shared by the shard plugin and the ci-* scripts (standard library only).

Imported by `tests/cplat/sharding.py` (a pytest plugin), so it must not import other cplat modules.
"""
from __future__ import annotations

import hashlib
import json
import re
import statistics
from dataclasses import dataclass
from pathlib import Path

RERUN_LIMIT = 5
BALANCE = 1.1
NO_DURATIONS = "no recorded durations: round-robin split"
NO_QUARANTINE = "quarantine list unavailable: all tests blocking"
TITLE_PREFIX = "[auto] flaky test: "
_ID_MAX = 100 - len(TITLE_PREFIX)


_CHECKOUT = re.compile(r"#1395: .*changed the checkout.*: `git status --porcelain` differs from before the test \((.*?)\)\.")
_CHECKOUT_ENTRY = re.compile(r"(?:new|gone): (?:\?\?|[ MADRCU!?]{1,2}) ?(\S.*)")


def checkout_paths(failure: str) -> list[str]:
    """#1751: the paths the checkout guard names in a failure (`new: ?? .local/state/gh/device-id`), sorted; [] when the
    failure is not the guard's tree check or names no path. Whichever test the guard blames, the changed path is the cause."""
    m = _CHECKOUT.search(failure)
    if not m:
        return []
    paths = set()
    for entry in m.group(1).split("; "):
        e = _CHECKOUT_ENTRY.fullmatch(entry.strip())
        if e:
            paths.add(e.group(1).strip())
    return sorted(paths)


def signature(test_id: str, failure: str = "") -> str:
    """One signature per test; one per set of changed paths when the failure is the checkout guard's (#1751)."""
    paths = checkout_paths(failure)
    if paths:
        return "flaky:" + hashlib.sha256(("checkout\n" + "\n".join(paths)).encode()).hexdigest()[:16]
    return "flaky:" + hashlib.sha256(test_id.encode()).hexdigest()[:16]


def title(test_id: str, failure: str = "") -> str:
    paths = checkout_paths(failure)
    if paths:
        test_id = "the checkout changed: " + ", ".join(paths)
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
    _improve(shards, sums, cs)
    return shards, [s / 100 for s in sums]


def _improve(shards: list[list[str]], sums: list[int], cs: dict[str, int], limit: int = 500) -> None:
    """Issue 1634: move or swap single tests between the heaviest and lightest shard while that lowers the heaviest sum."""
    for _ in range(limit):
        hi, lo = sums.index(max(sums)), sums.index(min(sums))
        gap = sums[hi] - sums[lo]
        best: tuple[int, str, str | None] | None = None     # (new pair maximum, moved from hi, swapped from lo)
        for a in shards[hi]:
            if 0 < cs[a] < gap:
                new = max(sums[hi] - cs[a], sums[lo] + cs[a])
                if best is None or new < best[0]:
                    best = (new, a, None)
            for b in shards[lo]:
                d = cs[a] - cs[b]
                if 0 < d < gap:
                    new = max(sums[hi] - d, sums[lo] + d)
                    if best is None or new < best[0]:
                        best = (new, a, b)
        if best is None or best[0] >= sums[hi]:
            return
        _, a, b = best
        shards[hi].remove(a)
        shards[lo].append(a)
        d = cs[a]
        if b is not None:
            shards[lo].remove(b)
            shards[hi].append(b)
            d -= cs[b]
        sums[hi] -= d
        sums[lo] += d
