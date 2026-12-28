"""`cplat spec corrections` (spec 269): list, add, review, approve and reject the corrections of the spec being built.

`<spec>` is the built spec for list, review, approve and reject, and the changed spec for add. The ledger is `corrections`';
settling is `corrections_settle`'s; the review verdict store is `testdiff_correct`'s. Contract: design.md, Contract.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import core
import corrections
import spec as specmod
import testdiff_correct as tc
import testdiff_defer as td
from core import PlatformError

ACTIONS = ("add", "review", "approve", "reject")


def add_parser(sub) -> None:
    p = sub.add_parser("corrections", help="list, record, review, approve or reject the mid-build corrections of a spec (spec 269)",
                       description="cplat spec corrections <spec> [--json]; add <spec> --follows X --reason TEXT; "
                                   "review <spec> <file> --verdict wrong|right --finding TEXT --by AGENT; "
                                   "approve <spec> C<n>; reject <spec> C<n> --reason TEXT")
    p.add_argument("words", nargs="+", metavar="[add|review|approve|reject] spec [file|C<n>]")
    p.add_argument("--follows", help="add: the merged pull request (#<n> or URL) or approved spec the change follows")
    p.add_argument("--reason", help="add, reject: why")
    p.add_argument("--task", help="the task being built")
    p.add_argument("--verdict", help="review: wrong or right")
    p.add_argument("--kind", help="review: design, existing or main-moved")
    p.add_argument("--finding", help="review: the reviewer's finding (names a criterion id)")
    p.add_argument("--by", help="review: the reviewing agent (never the coder, the tester or quality)")
    p.add_argument("--json", action="store_true")


def _err(text: str, code: int = 1) -> int:
    print(f"ERROR: {text}", file=sys.stderr)
    return code


def _list(root: Path, spec_id: str, as_json: bool) -> int:
    items = corrections.entries(td.repo_slug(root), spec_id)
    if as_json:
        print(json.dumps(items, indent=2))
    elif not items:
        print(f"no spec corrections for {spec_id}")
    else:
        for e in items:
            print(f"{e['id']}  {e.get('status')}  {e.get('kind')}  {e.get('file')}  task {e.get('task')}: {e.get('reason')}")
    return 0


def _review(root: Path, spec_id: str, file: str, ns) -> int:
    if bad := tc.check_review(ns.verdict, ns.kind, ns.finding, ns.by):
        return _err(bad, 2)
    import testdiff_base
    try:
        sha = testdiff_base.resolve(root)[0]
    except testdiff_base.NoBase as e:       # as `test-diff red`: the newest 'acceptance tests for' commit
        sha = core.run(["git", "log", "-1", "--format=%H", "--grep", "acceptance tests for"], cwd=root, check=False).stdout.strip()
        if not sha:
            return _err(f"no base: {e.why}", 2)
    red = specmod.frozen_base(root, sha)
    tc.record_review(root, red, file, ns.verdict, ns.kind, ns.finding, ns.by, ns.task)
    print(f"{file}: review recorded ({ns.verdict}{' ' + ns.kind if ns.kind else ''})")
    return 0


def _add(root: Path, spec_id: str, ns) -> int:
    import red_scope
    import spec_approved
    if not ns.follows or not ns.reason:
        return _err("cplat spec corrections add needs --follows and --reason", 2)
    built = corrections.built_spec(root)
    changed = specmod.find(root, spec_id)
    if changed.id == built.id:
        return _err(f"{changed.id}: a change to the criteria of the spec being built is not a correction: it stops the build")
    base = red_scope.base_commit(root)
    rel = f"docs/specs/{changed.id}/spec.md"
    pending = [ln for ln in (spec_approved.criteria_changes(root, base) if base else []) if ln.startswith(f"{rel}: ")]
    if not pending:
        return _err(f"{changed.id}: its approved criteria did not change on this branch")
    if bad := corrections.validate_follows(root, ns.follows):
        return _err(bad)
    saved = corrections.record_criterion(root, built, changed, ns.follows, ns.reason, ns.task)
    print(f"{saved['id']}: {changed.id}: criteria change follows {ns.follows} recorded ({', '.join(saved['new'])})")
    return 0


def _settle(root: Path, spec_id: str, cid: str, action: str, reason: str | None) -> int:
    import corrections_settle
    if action == "approve":
        lines = corrections_settle.approve(root, spec_id, cid)
    else:
        lines = corrections_settle.reject(root, spec_id, cid, reason or "")
    for ln in lines:
        print(ln)
    return 0


def main(ns, root: Path) -> int:
    words = list(ns.words)
    action = words.pop(0) if words[0] in ACTIONS else None
    try:
        if action is None:
            return _list(root, specmod.find(root, words[0]).id, ns.json)
        if not words:
            return _err(f"cplat spec corrections {action} needs a spec", 2)
        arg = words[1] if len(words) > 1 else None
        if action == "add":
            return _add(root, words[0], ns)
        if arg is None:
            return _err(f"cplat spec corrections {action} needs {'a file' if action == 'review' else 'a correction id (C<n>)'}", 2)
        if action == "review":
            return _review(root, specmod.find(root, words[0]).id, arg, ns)
        if action == "reject" and not ns.reason:
            return _err("cplat spec corrections reject needs --reason", 2)
        if not re.fullmatch(r"C\d+", arg):
            return _err(f"{arg}: not a correction id (C<n>)", 2)
        if not corrections.person_present():
            return _err("only the person approves spec changes")
        return _settle(root, specmod.find(root, words[0]).id, arg, action, ns.reason)
    except (OSError, PlatformError) as e:
        return _err(str(e))
