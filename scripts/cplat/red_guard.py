"""Spec 234 (AC-234.1, AC-234.2): the guard judgement of the red check.

A criterion ending with `(guard)` keeps existing behaviour, so its tests pass at red time. After `quiet_red.classify`, a row
whose test traces only to guard criteria is relabelled `passes (guard: <AC>)` (counts toward exit 0) or `<class> (guard: <AC>
must pass)` (does not); a row that also traces to an unmarked criterion is judged as before. `escalation_line` is the reason
the build escalates with after 2 tester rounds, naming the `(guard)` fix when a passing test traces to an unmarked criterion.
"""
from __future__ import annotations

from pathlib import Path

import red_scope

MISSING, ERROR, PASSES, SKIPPED = "missing behaviour", "test error", "passes", "skipped (not judged)"
GUARD_PASSES = "passes (guard:"
MISSING_DEPENDENCY = "(missing dependency:"

Row = tuple[str, str, str]


def specs(root: Path, spec_ref: str | None) -> list:
    """The spec of `--spec`, else the specs a first build judges (`building`, or the clone's open ship run)."""
    import spec
    try:
        found = [spec.find(root, spec_ref)] if spec_ref is not None else spec.judged_specs(root)
        return [s for s in found if hasattr(s, "guard_acs")]      # a stand-in without criteria judges nothing
    except Exception:  # noqa: BLE001  (specs that cannot be read mark no guard)
        return []


def criteria(path: Path, test: str, sps: list) -> set[str]:
    """The active criteria of the judged specs a test traces to."""
    found: set[str] = set()
    for sp in sps:
        found |= red_scope.test_criteria(path, test, sp.number, set(sp.active_acs()))
    return found


def guards(sps: list) -> set[str]:
    return {a for sp in sps for a in sp.guard_acs()}


def label(cls: str, ids: set[str], guard_ids: set[str]) -> str:
    """`cls` relabelled when the criteria are non-empty and all guards; the class of a skipped or missing-dependency row stays."""
    if not ids or not ids <= guard_ids or cls == SKIPPED or MISSING_DEPENDENCY in cls:
        return cls
    named = ", ".join(red_scope.sort_ids(ids))
    return f"{GUARD_PASSES} {named})" if cls == PASSES else f"{cls} (guard: {named} must pass)"


def counts(cls: str) -> bool:
    """A class that counts toward exit 0 of the red check of a first build."""
    return cls == MISSING or cls.startswith(GUARD_PASSES)


def _rows_criteria(rows: list[Row], sps: list, root: Path, files: list[str]) -> dict[str, set[str]]:
    return {node: criteria(red_scope._test_file(root, node.partition("::")[0], files), node.partition("::")[2], sps)
            for node, _, _ in rows}


def relabel(rows: list[Row], sps: list, root: Path, files: list[str]) -> list[Row]:
    guard_ids = guards(sps)
    if not guard_ids:
        return rows
    ids = _rows_criteria(rows, sps, root, files)
    return [(node, label(cls, ids[node], guard_ids), why) for node, cls, why in rows]


def escalation_line(rows: list[Row], sps: list, root: Path, files: list[str]) -> str | None:
    """`on escalation: …` for the rows that do not count toward exit 0 (None when there are none)."""
    listed = [(n, c, w) for n, c, w in rows
              if not counts(c) and c != SKIPPED and not c.startswith(red_scope.NOT_JUDGED) and MISSING_DEPENDENCY not in c]
    if not listed or not sps:
        return None
    guard_ids = guards(sps)
    ids = _rows_criteria([r for r in listed if r[1] == PASSES], sps, root, files)
    unmarked = {a for n, c, _ in listed if c == PASSES for a in ids[n] - guard_ids}
    parts = [f"{n} ({PASSES if c == PASSES else f'{c}: {w}' if w else c})" for n, c, w in listed]
    text = f"on escalation: wrong failures after 2 tester rounds: {'; '.join(parts)}"
    if unmarked:
        text += f"; if {', '.join(red_scope.sort_ids(unmarked))} keeps existing behaviour, mark it (guard) in the spec"
    return text
