"""The `Deferred test approvals` block of a PR body (spec 239, AC-239.4): the ledger's entries of this repo and spec, one bullet each
with the two commands that settle it. Contract: docs/specs/239-*/design.md, section PR block.

  section(repo, spec_id) -> str | None   the marked block, None without entries
  apply(body, section) -> str            replace an earlier block, else insert after the how-built block, else append
"""
from __future__ import annotations

import re
from pathlib import Path

import feedback
import runs
import runs_built
import testdiff_defer

START, END = "<!-- cplat:deferred-tests -->", "<!-- /cplat:deferred-tests -->"
_BLOCK = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
INTRO = "This unattended run changed frozen acceptance tests without your approval. They do not block the merge; settle each one:"


def _v(value) -> str:
    return " ".join(feedback.redact(str(value if value is not None else "")).split())


def number(spec_id: str) -> str:
    return spec_id.split("-", 1)[0]


def section(repo: Path, spec_id: str) -> str | None:
    items = testdiff_defer.entries(testdiff_defer.repo_slug(repo), spec_id)
    if not items:
        return None
    nnn = number(spec_id)
    lines = [START, "## Deferred test approvals", "", INTRO, ""]
    for e in items:
        f = _v(e.get("file"))
        lines.append(f"- `{f}` — task {_v(e.get('task'))}, rule: {_v(e.get('rule'))}, status: {_v(e.get('status'))}: "
                     f"{_v(e.get('reason'))} ({_v(e.get('diff'))})")
        lines.append(f"  - confirm: `cplat spec deferred confirm {nnn} {f} --reason '<why>'`")
        lines.append(f"  - revert: `cplat spec deferred revert {nnn} {f}`")
    lines.append(END)
    return "\n".join(lines)


def apply(body: str, block: str) -> str:
    if START in body and END in body:
        return _BLOCK.sub(lambda _m: block, body, count=1)
    if runs_built.END in body:
        i = body.index(runs_built.END) + len(runs_built.END)
        return body[:i] + "\n\n" + block + body[i:]
    return body.rstrip("\n") + "\n\n" + block + "\n"
