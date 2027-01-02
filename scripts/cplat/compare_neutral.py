"""Spec 291 (AC-291.13): the word check for names a comparison run can see.

  hits(kind, text, task, statement=False) -> list[str]   one `not neutral: ...` line per refused word found
  env_hits(env_added, task) -> list[str]                 the values, and the names outside FOUNDRY_ENV

A word counts when it stands between non-letters (or the text's edge), in any case, with an optional plural `s`.
"""
from __future__ import annotations

import re

WORDS = ("bench", "benchmark", "compare", "comparison", "trial", "eval", "evaluation", "pilot", "plain", "light", "full")
STATEMENT_WORDS = ("bench", "benchmark")
FOUNDRY_ENV = frozenset({"CPLAT_RUN_PARENT", "CPLAT_PLATFORM", "CPLAT_USAGE_LIMIT_END", "CPLAT_HEADLESS", "CPLAT_PLUGIN_DIRS",
                         "CPLAT_RUN_ALLOWLIST", "CPLAT_SETTING_SOURCES"})


def _found(text: str, word: str) -> bool:
    return re.search(rf"(?<![A-Za-z]){word}s?(?![A-Za-z])", text, re.IGNORECASE) is not None


def hits(kind: str, text: str, task: str, statement: bool = False) -> list[str]:
    words = STATEMENT_WORDS if statement else WORDS
    return [f'not neutral: {kind} "{text}" of {task} contains "{w}"' for w in words if _found(text, w)]


def env_hits(env_added: dict, task: str) -> list[str]:
    out: list[str] = []
    for name, value in env_added.items():
        if name not in FOUNDRY_ENV:
            out += hits("variable name", str(name), task)
        out += hits("variable value", str(value), task)
    return out
