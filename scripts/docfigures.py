"""The rule `figures` of check-docs.py (spec 260, AC-260.5): no run figure typed by hand on the landing page and Proof.

A run figure (minutes, tokens, cost, percentages, counts of criteria, defects or tests) comes from the generated data
(`<Measure k="..."/>`, `<JourneyTable/>`), so a recorded journey updates both pages without an edit. Fenced code, comments,
`import`/`export` lines, URLs, link targets and `{...}` expressions are not scanned.
"""
from __future__ import annotations

import re
from pathlib import Path

UNIT = (r"(?<![\w.])[−-]?\d[\d,.]*\s*(?:%|min\b|minutes?\b|hours?\b|seconds?\b|M\b|k\b|tokens?\b|criteria\b|criterion\b"
        r"|defects?\b|tests?\b)")
FIGURE = re.compile(rf"{UNIT}|\bUSD\s*\d|\$\s?\d", re.I)
FENCE = re.compile(r"^\s*(```|~~~)")
BLOCK_COMMENT = re.compile(r"<!--.*?-->|\{/\*.*?\*/\}", re.S)
BLANK = re.compile(r"<(?:Measure|JourneyTable)\b[^>]*>|\]\([^)]*\)|https?://\S+|\{[^{}]*\}")


def check_figures(page: Path, rel: str) -> list[str]:
    """`<rel>:<line>: run figure '<match>' typed by hand: ...` for each hand-typed figure of the page."""
    text = BLOCK_COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), page.read_text(encoding="utf-8"))
    problems, fence = [], False
    for n, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            fence = not fence
            continue
        if fence or re.match(r"\s*(import|export)\b", line):
            continue
        for m in FIGURE.finditer(BLANK.sub(" ", line)):
            problems.append(f"{rel}:{n}: run figure '{m.group(0)}' typed by hand: take it from the measured data "
                            f"(<Measure k=\"…\"/>)")
    return problems
