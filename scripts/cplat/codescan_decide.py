"""Spec 241: the pure code-scanning decision (design.md, Contract, "Decision") and the texts it owns.

No GitHub, no git, no file writes: ship land and the dispatcher land call `decide` with what they read.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import codescan
from codescan import Alert

FALSE_POSITIVE_RULES = ("py/clear-text-logging-sensitive-data", "py/clear-text-storage-sensitive-data",
                        "js/clear-text-logging", "js/clear-text-storage-of-sensitive-data")   # A3, platform-owned
MAX_DISMISSALS = 5                                                                               # A6


@dataclass(frozen=True)
class Dismissal:
    alert: Alert
    reason: str
    condition: str          # "a" | "b"


@dataclass(frozen=True)
class Decision:
    restructure: list[Alert] = field(default_factory=list)
    dismiss: list[Dismissal] = field(default_factory=list)
    escalate: list[Alert] = field(default_factory=list)


def is_test(a: Alert) -> bool:
    import budget
    return bool(budget._TESTFILE.search(a.path)) or "test" in a.classes


def decide(alerts: list[Alert], restructured: set[str], dismissed: int, frozen: set[str], kind: str) -> Decision:
    if kind == "fix-unit":
        return Decision(escalate=list(alerts))
    restructure: list[Alert] = []
    dismiss: list[Dismissal] = []
    escalate: list[Alert] = []
    for a in alerts:
        if a.path in frozen:
            dismiss.append(Dismissal(a, "used in tests", "a"))
        elif a.key() not in restructured:
            restructure.append(a)
        elif is_test(a):
            dismiss.append(Dismissal(a, "used in tests", "a"))
        elif a.rule in FALSE_POSITIVE_RULES and a.severity != "critical":
            dismiss.append(Dismissal(a, "false positive", "b"))
        else:
            escalate.append(a)
    room = max(MAX_DISMISSALS - dismissed, 0)
    if len(dismiss) > room:
        escalate += [d.alert for d in dismiss[room:]]
        dismiss = dismiss[:room]
    if escalate:
        dismiss = []                       # all or nothing (A5)
    return Decision(restructure, dismiss, escalate)


def condition_text(d: Dismissal, frozen: set[str] | None = None) -> str:
    """The condition as shown in the comment, the PR block and the run record."""
    if d.condition == "a":
        return "a: test file, frozen acceptance test" if d.alert.path in (frozen or ()) else "a: test file, restructured once"
    return ("b: production code, restructured once, rule on the platform's false-positive list, "
            f"severity {d.alert.severity}")


def comment(run_id: str, pr_url: str, text: str) -> str:
    return f"dismissed by cplat in run {run_id} for {pr_url}: {text}"[:codescan.COMMENT_MAX]


def decision_reason(alerts: list[Alert], restructured_once: bool) -> str:
    ranked = codescan.ordered(alerts)
    items = [f"#{a.number} {a.rule} {a.severity} {a.path}:{a.line}" for a in ranked[:codescan.LINE_CAP]]
    if len(ranked) > codescan.LINE_CAP:
        items.append(f"… and {len(ranked) - codescan.LINE_CAP} more")
    return (f"no progress: ci: code scanning: {len(alerts)} alert(s) need a decision: {', '.join(items)}"
            + ("; restructured once" if restructured_once else ""))


def evidence(alerts: list[Alert]) -> str:
    return "\n".join(f"{a.line_text()} {a.url}" for a in codescan.ordered(alerts))
