"""Spec 243: the CI side of secret delivery. `report()` turns the `DELIVERED_<NAME>` booleans a tokens workflow passes into one
`<NAME>: delivered` / `<NAME>: not delivered` line per needed name; `parse_log()` reads those lines back from a run log.

Only `DELIVERED_*` keys are read, never the environment variable of a secret itself, so no value can reach a line."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Mapping

import secret_needs

PREFIX = "DELIVERED_"
_LINE = re.compile(r"(?:^|\s)([A-Z][A-Z0-9_]*): (not delivered|delivered)\r?$")


def report(scope: str, repo_dir: Path, host: str, slug: str, env: Mapping[str, str]) -> list[str]:
    """The delivery lines of `scope` (`repo` | `run-store`); none when the environment holds no `DELIVERED_*` variable."""
    if not any(k.startswith(PREFIX) for k in env):
        return []
    app = any(str(env.get(PREFIX + n, "")).strip().lower() == "true" for n in secret_needs.APP_NEEDS)
    needs = secret_needs.run_store_needs() if scope == "run-store" else secret_needs.needed(repo_dir, host, slug, app=app)
    lines: list[str] = []
    for need in needs:
        key = PREFIX + need.name
        if key not in env:
            lines.append(f"::warning::{need.name}: this workflow does not report whether it receives {need.name}; run /platform:update")
        elif str(env[key]).strip().lower() == "true":
            lines.append(f"{need.name}: delivered")
        else:
            lines.append(f"{need.name}: not delivered")
    return lines


def parse_log(text: str) -> dict[str, str]:
    """NAME -> `delivered` | `not delivered` from a run log (job, step and timestamp prefixes allowed); the last line wins."""
    known = set(secret_needs.REPO_NEEDS) | set(secret_needs.RUN_STORE_NEEDS) | set(secret_needs.APP_NEEDS)
    found: dict[str, str] = {}
    for ln in text.splitlines():
        m = _LINE.search(ln)
        if m and m.group(1) in known:
            found[m.group(1)] = m.group(2)
    return found
