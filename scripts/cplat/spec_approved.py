"""#1512: a build never changes an approved spec's criteria without a new approval.

Two findings against the build branch's fork point (`red_scope.base_commit`), each one line:

- a spec that was approved (or later) at the fork point and whose active criteria now differ (added, changed, removed,
  a `(guard)` mark), unless its Changelog gained an `approved` bullet since (an amendment the user approved) or the only
  removal is a criterion another spec replaces (spec 183);
- a test file the branch changed that named a criterion of another spec at the fork point, when no test file names that
  criterion any more (its tests were retagged or removed, so that spec's trace breaks).

The freeze gate (`cplat component build reviewed`), the red check line (`cplat component build tests <id> --red`) and
`cplat component ship pr` refuse while a finding is left.
"""
from __future__ import annotations

import re
from pathlib import Path

import core
import red_scope
import spec as specmod
from validate import matches

APPROVED = re.compile(r"^- \d{4}-\d{2}-\d{2} approved\b")


def _show(root: Path, base: str, rel: str) -> str | None:
    p = core.run(["git", "show", f"{base}:{rel}"], cwd=root, check=False)
    return p.stdout if p.returncode == 0 else None


def _status(text: str) -> str:
    import yaml
    m = specmod.FRONT.match(text)
    try:
        meta = yaml.safe_load(m.group(1)) if m else None
    except yaml.YAMLError:
        return ""
    return str(meta.get("status", "")) if isinstance(meta, dict) else ""


def _body(text: str) -> str:
    m = specmod.FRONT.match(text)
    return m.group(2) if m else text


def _approvals(body: str) -> int:
    return sum(1 for b in red_scope._bullets(body) if APPROVED.match(b))


def _replaced(specs: list) -> set[str]:
    import spec_replace
    return {old for sp in specs for _, old in spec_replace.markers(sp)}


def _recorded(root: Path) -> dict[str, dict[str, str | None]]:
    import corrections
    try:
        return corrections.recorded_criteria(root)
    except Exception:  # noqa: BLE001  # a failure reading the ledger means nothing is recorded
        return {}


def criteria_changes(root: Path, base: str, specs: list | None = None,
                     recorded: dict[str, dict[str, str | None]] | None = None) -> list[str]:
    """One line per spec approved at `base` whose active criteria changed since without a new approval.

    A spec whose every added, changed and removed criterion equals a recorded item (spec 269: `recorded` maps spec id to
    {criterion id: new text, or None when removed}, default the corrections ledger) is skipped; a further edit is reported."""
    specs = specmod.all_specs(root) if specs is None else specs
    recorded = _recorded(root) if recorded is None else recorded
    replaced = _replaced(specs)
    out: list[str] = []
    for sp in specs:
        rel = (Path(sp.dir).resolve() / "spec.md").relative_to(root.resolve()).as_posix()
        old_text = _show(root, base, rel)
        if old_text is None or specmod.RANK.get(_status(old_text), -1) < specmod.RANK["approved"]:
            continue
        old_body = _body(old_text)
        old, now = red_scope.criteria(old_body), red_scope.criteria(sp.body)
        if old == now or _approvals(sp.body) > _approvals(old_body):
            continue
        added = red_scope.sort_ids(set(now) - set(old))
        removed = red_scope.sort_ids(set(old) - set(now) - replaced)
        changed = red_scope.sort_ids(a for a in set(old) & set(now) if old[a] != now[a])
        parts = [f"{w} {', '.join(ids)}" for w, ids in (("added", added), ("changed", changed), ("removed", removed)) if ids]
        rec = recorded.get(sp.id) or {}
        if all(a in rec and rec[a] == now.get(a) for a in added + changed + removed):
            continue
        if parts:
            out.append(f"{rel}: the approved criteria of {sp.id} changed without a new approval ({'; '.join(parts)}); "
                       f"put them back (`git checkout {base[:7]} -- {rel}`), or amend the spec (`/component:spec --amend "
                       f"{sp.number}`) and have it approved")
    return out


def retags(root: Path, base: str, judged: list, specs: list | None = None) -> list[str]:
    """One line per test file the branch changed that no longer leaves another spec's criterion named in any test file."""
    specs = specmod.all_specs(root) if specs is None else specs
    own = {sp.number for sp in judged}
    others = {a for sp in specs if sp.number not in own for a in sp.active_acs()} - _replaced(specs)
    if not others:
        return []
    globs = specmod.repo_test_globs(root, specmod.repo_shape(root))
    diff = core.run(["git", "diff", "--name-only", "--no-renames", base, "--"], cwd=root, check=False)
    changed = [f for f in (diff.stdout.split() if diff.returncode == 0 else []) if matches(f, globs)]
    named_now: set[str] | None = None
    out: list[str] = []
    for f in sorted(changed):
        before = set(specmod.AC_ANY.findall(_show(root, base, f) or "")) & others
        if not before:
            continue
        if named_now is None:
            files = {p for g in globs for p in root.glob(g) if p.is_file()}
            named_now = {a for p in files for a in specmod.AC_ANY.findall(p.read_text(errors="ignore"))}
        gone = red_scope.sort_ids(before - named_now)
        if gone:
            out.append(f"{f}: no test names {', '.join(gone)} any more (another spec's criteria); keep those tests "
                       f"tagged as they were (`git checkout {base[:7]} -- {f}` for the retagged lines), since moving them "
                       "to a criterion of this build changes an approved spec")
    return out


def findings(root: Path, judged: list, base: str | None = None) -> list[str]:
    """Both kinds of finding against the fork point; none when it cannot be told."""
    root = root.resolve()
    base = base or red_scope.base_commit(root)
    if not base:
        return []
    specs = specmod.all_specs(root)
    return criteria_changes(root, base, specs) + retags(root, base, judged, specs)
