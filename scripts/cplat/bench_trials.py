"""Pure trial maths shared by `runs benchmark --repeat` and the eval gate (spec 286).

pass^K (all of the K newest runs passed), pass@K (at least one did), the median and spread of the token counts, and the
token verdict for K > 1. No I/O and no imports of runs, evalgate or runs_bench, so both callers print the same numbers."""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field

Spread = tuple[int, int, int]  # (median, low, high)


@dataclass
class Judged:
    workflow: str
    k: int
    run_ids: list[str]  # newest first, at most k
    outcomes: list[str]
    tokens: list[int] = field(default_factory=list)  # of the judged runs that have tokens

    @property
    def passed(self) -> int:
        return sum(1 for o in self.outcomes if o == "done")

    @property
    def pass_all(self) -> bool:
        return len(self.run_ids) == self.k and self.passed == self.k

    @property
    def pass_any(self) -> bool:
        return self.passed > 0


def newest(records: list[dict], k: int) -> list[dict]:
    """The k newest records by `ended_at`, else `started_at`, newest first."""
    ordered = sorted(records, key=lambda r: r.get("ended_at") or r.get("started_at") or "", reverse=True)
    return ordered[:k]


def spread(values: list[int]) -> Spread | None:
    if not values:
        return None
    return (round(statistics.median(values)), min(values), max(values))


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def summary_line(j: Judged) -> str:
    return (f"{j.workflow}: pass^{j.k} {_yes(j.pass_all)}, pass@{j.k} {_yes(j.pass_any)} "
            f"({j.passed} of {j.k} passed; runs {', '.join(j.run_ids)})")


def zero_hint(w: str, k: int) -> str:
    return f"0 of {k} passed: check the task with cplat platform runs benchmark {w} --check-reference"


@dataclass
class TokenChange:
    fail: bool
    mine: Spread | None
    ref: Spread | None
    line: str


def _range(s: Spread) -> str:
    return f"{s[0]} ({s[1]} to {s[2]})"


def token_change(mine: list[int], ref: list[int], limit: float = 1.5) -> TokenChange:
    m, r = spread(mine), spread(ref)
    if m is None:
        return TokenChange(False, None, r, "tokens: no runs with token counts")
    if r is None:
        return TokenChange(False, m, None, f"tokens: median {_range(m)}; no baseline runs")
    diff = m[0] - r[0]
    larger = max(m[2] - m[1], r[2] - r[1])
    fail = m[0] > limit * r[0] and diff > larger
    head = f"tokens: median {_range(m)} vs REF median {_range(r)}: "
    if abs(diff) <= larger:
        return TokenChange(fail, m, r, head + "no change")
    pct = round(abs(diff) / r[0] * 100) if r[0] else 0
    sign = "+" if diff > 0 else "-"
    return TokenChange(fail, m, r, f"{head}{sign}{abs(diff)} ({sign}{pct}%)")


def repeat_line(w: str, outcomes: list[str], tokens: list[int]) -> str:
    n = len(outcomes)
    passed = sum(1 for o in outcomes if o == "done")
    s = spread(tokens)
    tok = f"tokens median {s[0]} (spread {s[1]} to {s[2]})" if s else "tokens none"
    return (f"benchmark {w} x{n}: pass^{n} {_yes(passed == n)}, pass@{n} {_yes(passed > 0)}, "
            f"{passed} of {n} runs passed; {tok}")
