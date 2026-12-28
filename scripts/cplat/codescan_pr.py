"""Spec 241: the PR body block `Code-scanning alerts dismissed by the run` (design.md, Contract, "PR body block")."""
from __future__ import annotations

import re

START = "<!-- cplat:code-scanning -->"
END = "<!-- /cplat:code-scanning -->"
_BLOCK = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)


def section(entries: list[dict]) -> str | None:
    """The block for the dismissed entries of the ship state, or None when nothing was dismissed."""
    if not entries:
        return None
    rows = [f"- [#{e['number']}]({e['url']}) `{e['rule']}` {e['severity']} `{e['path']}:{e['line']}` — "
            f"{e['reason']} ({e['condition_text']}) — reopen: `{e['reopen']}`" for e in entries]
    return "\n".join([START, "## Code-scanning alerts dismissed by the run", "", *rows, END])


def apply(body: str, block: str) -> str:
    """`body` with `block` in place of an earlier block, else appended."""
    if _BLOCK.search(body):
        return _BLOCK.sub(lambda _m: block, body, count=1)
    return body.rstrip("\n") + "\n\n" + block + "\n"
