"""Spec 269: the PR block of the spec corrections and the land's wait for the person.

  section(repo, spec_id) -> str | None   the marked block (`Spec changes awaiting approval`, `Paths renamed on main`), None without items
  apply(body, block) -> str              replace an earlier block, else insert after the deferred block, else after the how-built block
  waiting(root, spec_id) -> list[dict]   the pending entries after syncing the committed Changelog lines
  lines(spec_id, items, attended) -> list[str]   the `waiting for the person:` report
  questions(items) -> (list[str], list[str])     one keyed question per item and its keys

Contract: docs/specs/269-*/design.md, sections PR blocks and `cplat component ship land`.
"""
from __future__ import annotations

import re
from pathlib import Path

import corrections
import deferred_pr
import feedback
import runs
import runs_built
import testdiff_defer as td

START, END = "<!-- cplat:spec-corrections -->", "<!-- /cplat:spec-corrections -->"
_BLOCK = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
INTRO = ("The build changed these approved test or criterion texts. Nothing merges until you answer each one: "
         "`cplat dispatch answer <item> --question C<n> --answer 'approve'` (or `'reject: <reason>'`), "
         "or `cplat spec corrections approve|reject <NNN> C<n>`.")


def _v(value) -> str:
    return " ".join(feedback.redact(str(value if value is not None else "")).split())


def _side(value) -> list[str]:
    """The old or new side of an entry as short texts: assertion lines (a test) or `AC-n text` (a criterion)."""
    if isinstance(value, dict):
        return [f"{k} {_v(v) if v is not None else '(removed)'}" for k, v in value.items()]
    return [_v(x) for x in value or []]


def _joined(value) -> str:
    return "; ".join(_side(value)) or "(none)"


def _renames(root: Path) -> list[dict]:
    rec = runs_built.find(runs.current_run(root))
    return [r for r in (rec or {}).get("paths_renamed_on_main") or [] if isinstance(r, dict)]


def section(repo: Path, spec_id: str) -> str | None:
    items = corrections.entries(td.repo_slug(repo), spec_id)
    renames = _renames(repo)
    if not items and not renames:
        return None
    out = [START]
    if items:
        out += ["## Spec changes awaiting approval", "", INTRO, ""]
        for e in items:
            where = f"follows {_v(e.get('follows'))}" if e.get("kind") == "follows" else _v(e.get("kind"))
            out.append(f"- **{_v(e.get('id'))}** `{_v(e.get('file'))}` ({where}, task {_v(e.get('task'))}, "
                       f"{_v(e.get('status'))}): {_v(e.get('reason'))}")
            for x in _side(e.get("old")):
                out.append(f"  - old: `{x}`")
            for x in _side(e.get("new")):
                out.append(f"  - new: `{x}`")
            if e.get("finding"):
                out.append(f"  - review: {_v(e.get('finding'))}")
        out.append("")
    if renames:
        out += ["## Paths renamed on main", ""]
        out += [f"- `{_v(r.get('file'))}`: `{_v(r.get('old'))}` -> `{_v(r.get('new'))}`" for r in renames]
        out.append("")
    out.append(END)
    return "\n".join(out)


def apply(body: str, block: str) -> str:
    if START in body and END in body:
        return _BLOCK.sub(lambda _m: block, body, count=1)
    for end in (deferred_pr.END, runs_built.END):
        if end in body:
            i = body.index(end) + len(end)
            return body[:i] + "\n\n" + block + body[i:]
    return body.rstrip("\n") + "\n\n" + block + "\n"


def waiting(root: Path, spec_id: str) -> list[dict]:
    """The entries still pending after the committed Changelog lines settled what they name."""
    corrections.sync(root, spec_id)
    return corrections.pending(root, spec_id)


def _item(e: dict) -> str:
    return f"{e['file']} ({e['kind']}): {_joined(e.get('old'))} -> {_joined(e.get('new'))}"


def lines(spec_id: str, items: list[dict], attended: bool) -> list[str]:
    nnn = deferred_pr.number(spec_id)
    out = [f"waiting for the person: {len(items)} spec change(s) of {spec_id} need approval before the merge"]
    out += [f"  {e['id']} {_item(e)}: {_v(e.get('reason'))}" for e in items]
    if attended:
        first = items[0]["id"]
        out.append(f"  answer each: cplat spec corrections approve {nnn} {first} | reject {nnn} {first} --reason '<why>'")
    return out


def questions(items: list[dict]) -> tuple[list[str], list[str]]:
    texts = [f"{e['id']}: approve the change of {_item(e)}, because {_v(e.get('reason'))}? (suggested: approve)" for e in items]
    return texts, [e["id"] for e in items]
