"""Spec 269: the check at the end of a task (`cplat spec task-done`).

Before a task is marked done the criteria changes of the branch (`spec_approved.criteria_changes`, against the fork point)
are sorted three ways: a change to the spec being built stops the build with one question (AC-269.4); a change to another
spec that is not a recorded item is refused with the command that records it (AC-269.3); a recorded one is only reported
as pending the person's approval.
"""
from __future__ import annotations

from pathlib import Path

import core
import red_scope
import spec as specmod
import spec_approved
import testdiff_defer as td


def _rel(sp) -> str:
    return f"docs/specs/{sp.id}/spec.md"


def _own_question(root: Path, base: str, sp) -> tuple[str, str]:
    rel = _rel(sp)
    old = red_scope.criteria(spec_approved._body(spec_approved._show(root, base, rel) or ""))
    now = red_scope.criteria(sp.body)
    ids = red_scope.sort_ids({a for a in set(old) | set(now) if old.get(a) != now.get(a)})
    log = core.run(["git", "log", "-1", "--format=%B", f"{base}..HEAD", "--", rel], cwd=root, check=False)
    why = " ".join((log.stdout or "").split()) if log.returncode == 0 else ""
    parts = "; ".join(f'{a}: "{old.get(a, "")}" -> "{now.get(a, "")}"' for a in ids)
    reason = f"the build changed the approved criteria of {sp.id} itself ({', '.join(ids)})"
    question = (f'{parts} (reason: {why or "none given"})? (suggested: put the approved text back and build as approved; '
                f"amend the spec with /component:spec --amend if the change is wanted)")
    return reason, question


def _follows(root: Path, built_id: str, changed_id: str) -> str:
    import corrections
    items = [e for e in corrections.entries(td.repo_slug(root), built_id)
             if e.get("target") == "criterion" and e.get("target_spec") == changed_id
             and e.get("status") in {"pending", "approved"}]
    return str(items[-1].get("follows")) if items else "?"


def end_of_task(root: Path, spec: str, task: str) -> tuple[int, list[str]]:
    """(exit code, lines to print): 0 the task may be marked done, 1 an unrecorded change, 4 the build stopped."""
    root = root.resolve()
    base = red_scope.base_commit(root)
    if not base:
        return 0, []
    built = specmod.find(root, spec)
    specs = specmod.all_specs(root)
    lines = spec_approved.criteria_changes(root, base, specs)
    if not lines:
        return 0, pending_lines(root, spec)
    by_id = {sp.id: sp for sp in specs}
    mine = [ln for ln in lines if ln.startswith(f"{_rel(built)}: ")]
    if mine:
        reason, question = _own_question(root, base, built)
        import ship
        if ship.load_state(root) is not None:
            ship.escalate(root, reason, "decision", questions=[question])
            return 4, [f"ESCALATED (cause decision): {question}"]
        return 4, [f"ESCALATE: {reason}", f"QUESTION: {question}"]
    others = [ln for ln in lines if ln.split(": ", 1)[0].startswith("docs/specs/")]
    if others:
        out: list[str] = []
        for ln in others:
            out.append(ln)
            sid = ln.split("/")[2]
            number = by_id[sid].number if sid in by_id else sid.split("-", 1)[0]
            out.append(f"  fix: cplat spec corrections add {number} --follows <spec|PR> --reason '<why>' --task {task}")
        return 1, out
    return 1, lines


def pending_lines(root: Path, spec: str) -> list[str]:
    """One line per spec whose criteria changed and are recorded: the change waits for the person's approval."""
    root = root.resolve()
    base = red_scope.base_commit(root)
    if not base:
        return []
    built = specmod.find(root, spec)
    out: list[str] = []
    for sid in sorted(spec_approved._recorded(root)):
        if sid == built.id:
            continue
        sp = next((s for s in specmod.all_specs(root) if s.id == sid), None)
        if sp is None:
            continue
        old_text = spec_approved._show(root, base, _rel(sp))
        if old_text is None or red_scope.criteria(spec_approved._body(old_text)) == red_scope.criteria(sp.body):
            continue
        out.append(f"{sid}: criteria change follows {_follows(root, built.id, sid)}: pending the person's approval before the merge")
    return out
