"""Spec 269: the corrections ledger, the data layer of mid-build test and criterion changes.

A correction is a recorded change to an approved contract (a frozen acceptance test, or another approved spec's criterion)
that the build makes and goes on with, held for one approval by the person before the merge. Recorded three times, like a
deferred approval (spec 239): the machine-local ledger `<runs state dir>/spec-corrections.json`, the run record's
`spec_corrections` items and, for a test, the approvals file (`kind: "corrected"`). Contract: spec 269 design.md, sections
Words and "Ledger entry and run-record item".
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Iterator

import core
import runs
import testdiff_defer as td
from core import PlatformError

LEDGER = "spec-corrections.json"
_PR = re.compile(r"^(?:#(\d+)|https://github\.com/[\w.-]+/[\w.-]+/pull/(\d+)/?)$")
_APPROVED_LINE = re.compile(r"^- \d{4}-\d{2}-\d{2} correction (C\d+) approved by the user\b", re.M)
_REJECTED_LINE = re.compile(r"^- \d{4}-\d{2}-\d{2} correction (C\d+) rejected by the user:[ \t]*(.*)$", re.M)


# ---------------- who and what ----------------

def person_present() -> bool:
    """False for a headless or unit session and for a system ship coordinator (A7)."""
    return not (td.unattended() or os.environ.get("CPLAT_SYSTEM_DIR"))


def built_spec(root: Path):
    """The spec being built: the ship state's spec, else the one building spec."""
    import spec
    sid = td._state(root).get("spec")
    if sid:
        found = [s for s in spec.all_specs(root) if s.id == str(sid)]
        if found:
            return found[0]
    else:
        building = [s for s in spec.judged_specs(root) if s.status == "building"]
        if len(building) == 1:
            return building[0]
    raise PlatformError("no single spec is being built here")


def _show_main(root: Path, rel: str) -> str | None:
    for ref in ("origin/main", "main"):
        out = core.run(["git", "show", f"{ref}:{rel}"], cwd=root, check=False)
        if out.returncode == 0:
            return out.stdout
    return None


def _main_spec_text(root: Path, ref: str) -> str | None:
    """spec.md of the spec `ref` (a full id, or its number) on main."""
    ref = ref.strip().rstrip("/")
    if re.fullmatch(r"\d{3,}", ref):
        for base in ("origin/main", "main"):
            out = core.run(["git", "ls-tree", "--name-only", base, "docs/specs/"], cwd=root, check=False)
            if out.returncode == 0:
                for ln in out.stdout.splitlines():
                    if Path(ln).name.startswith(f"{ref}-"):
                        return _show_main(root, f"{ln}/spec.md")
        return None
    return _show_main(root, f"docs/specs/{ref}/spec.md") if re.fullmatch(r"[\w.-]+", ref) else None


def validate_follows(root: Path, text: str) -> str | None:
    """The exit-1 message when `text` does not name a merged pull request or an approved spec on main, else None."""
    import spec_approved
    text = text.strip()
    pr = _PR.match(text)
    if pr:
        out = core.run(["gh", "pr", "view", pr.group(1) or text, "--json", "state"], cwd=root, check=False)
        try:
            state = json.loads(out.stdout).get("state") if out.returncode == 0 else None
        except (ValueError, AttributeError):
            state = None
        return None if state == "MERGED" else f"{text}: pull request is not merged"
    body = _main_spec_text(root, text)
    if body is not None and spec_approved._status(body) in {"approved", "building", "done"}:
        return None
    return f"{text}: not an approved spec on main"


# ---------------- the ledger ----------------

def _path() -> Path:
    return runs.state_dir() / LEDGER


@contextlib.contextmanager
def _lock() -> Iterator[None]:
    d = runs.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ".corrections.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _read() -> list[dict]:
    try:
        data = json.loads(_path().read_text())
        found = data.get("entries") if isinstance(data, dict) else None
        return [e for e in found if isinstance(e, dict)] if isinstance(found, list) else []
    except (OSError, ValueError):
        return []


def _write(items: list[dict]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"schema": 1, "entries": items}, indent=2) + "\n")
    os.replace(tmp, path)


def entries(repo: str | None, spec_id: str) -> list[dict]:
    with _lock():
        return [e for e in _read() if e.get("repo") == repo and e.get("spec") == spec_id]


def entry(repo: str | None, spec_id: str, cid: str) -> dict | None:
    return next((e for e in entries(repo, spec_id) if e.get("id") == cid), None)


def pending(root: Path, spec_id: str) -> list[dict]:
    return [e for e in entries(td.repo_slug(root), spec_id) if e.get("status") == "pending"]


def update(repo: str | None, spec_id: str, cid: str, **fields) -> dict:
    """Set `fields` on entry `cid`; PlatformError when there is none."""
    with _lock():
        items = _read()
        for e in items:
            if e.get("repo") == repo and e.get("spec") == spec_id and e.get("id") == cid:
                e.update(fields)
                _write(items)
                return dict(e)
    raise PlatformError(f"{cid}: no spec correction for {spec_id}")


def _upsert(new: dict) -> dict:
    """Add `new`, or update the pending entry of the same target and file in place (it keeps its id). Returns the entry."""
    with _lock():
        items = _read()
        mine = [e for e in items if e.get("repo") == new["repo"] and e.get("spec") == new["spec"]]
        for e in mine:
            if e.get("status") == "pending" and (e.get("target"), e.get("file")) == (new["target"], new["file"]):
                keep = {k: e[k] for k in ("id", "previous_approval") if k in e}
                if new["target"] != "test":
                    keep.pop("previous_approval", None)
                e.update(new)
                e.update(keep)
                _write(items)
                return dict(e)
        new = {"id": f"C{len(mine) + 1}", **new}
        items.append(new)
        _write(items)
        return dict(new)


# ---------------- the run record ----------------

def _item(e: dict) -> dict:
    return {k: e.get(k) for k in ("id", "file", "kind", "old", "new", "reason", "follows", "finding", "task", "status", "at")}


def _to_run(root: Path, e: dict) -> None:
    item = _item(e)

    def upsert(rec: dict) -> None:
        rest = [i for i in rec.get("spec_corrections") or [] if not (isinstance(i, dict) and i.get("id") == item["id"])]
        rec["spec_corrections"] = [*rest, item]
    runs.mutate(e.get("run_id"), upsert)


def _context(root: Path, spec_id: str) -> dict:
    return {"repo": td.repo_slug(root), "spec": spec_id,
            "branch": core.run(["git", "branch", "--show-current"], cwd=root, check=False).stdout.strip(),
            "worktree": str(root.resolve()), "run_id": runs.current_run(root)}


# ---------------- recording ----------------

def record_test(root: Path, red: str, file: str, old: str, new_bytes: bytes, kind: str, reason: str, follows: str | None,
                finding: str | None, task: str | None) -> dict:
    import spec
    new = new_bytes.decode("utf-8", "replace")
    path = spec._approvals_path(root)
    if path is None:
        raise PlatformError(f"{root} is not a git checkout")
    try:
        data = json.loads(path.read_text())
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    sha = spec._red_sha(root, red)
    mine = data.setdefault(sha, {})
    previous = mine.get(file)
    digest = hashlib.sha256(new_bytes).hexdigest()
    at = td._now()
    ctx = _context(root, built_spec(root).id)
    before = td.store_blob(root, old.encode())
    kept = td.store_blob(root, new_bytes)
    ao, an = Counter(spec._assert_lines(old)), Counter(spec._assert_lines(new))
    cid = f"C{len(entries(ctx['repo'], ctx['spec'])) + 1}"
    prior = next((e for e in entries(ctx["repo"], ctx["spec"])
                  if e.get("status") == "pending" and e.get("target") == "test" and e.get("file") == file), None)
    if prior:
        cid = prior["id"]
    mine[file] = {"sha256": digest, "reason": reason, "kind": "corrected", "correction_kind": kind, "correction": cid,
                  "at": at, "blob": kept}
    path.write_text(json.dumps(data, indent=2) + "\n")
    saved = _upsert({**ctx, "target": "test", "target_spec": None, "file": file, "kind": kind,
                     "old": list((ao - an).elements()), "new": list((an - ao).elements()), "old_lines": {},
                     "reason": reason, "follows": follows, "finding": finding, "task": task, "red": sha, "sha256": digest,
                     "before_blob": before, "previous_approval": previous, "status": "pending", "at": at,
                     "settled_at": None, "settle_reason": None})
    _to_run(root, saved)
    return saved


def _bullet_lines(text: str) -> dict[str, str]:
    """Active criterion id -> its whole bullet line (continuation lines joined by newlines) in a spec's text."""
    import spec
    out: dict[str, str] = {}
    cur: str | None = None
    for ln in (spec.sections(text).get("acceptance criteria") or "").splitlines():
        m = spec.AC_LINE.match(ln)
        if m:
            cur = None if m.group(1) else m.group(2)
            if cur:
                out[cur] = ln
        elif cur and ln[:1].isspace() and ln.strip():
            out[cur] += "\n" + ln
        else:
            cur = None
    return out


def record_criterion(root: Path, built, changed_spec, follows: str, reason: str, task: str | None) -> dict:
    import red_scope
    import spec_approved
    base = red_scope.base_commit(root)
    rel = (Path(changed_spec.dir).resolve() / "spec.md").relative_to(root.resolve()).as_posix()
    old_text = spec_approved._show(root, base, rel) if base else None
    if old_text is None:
        raise PlatformError(f"{changed_spec.id}: its approved criteria did not change on this branch")
    old = red_scope.criteria(spec_approved._body(old_text))
    now = red_scope.criteria(changed_spec.body)
    ids = red_scope.sort_ids({a for a in set(old) | set(now) if old.get(a) != now.get(a)})
    if not ids:
        raise PlatformError(f"{changed_spec.id}: its approved criteria did not change on this branch")
    lines = _bullet_lines(spec_approved._body(old_text))
    saved = _upsert({**_context(root, built.id), "target": "criterion", "target_spec": changed_spec.id, "file": rel,
                     "kind": "follows", "old": {a: old[a] for a in ids if a in old}, "new": {a: now.get(a) for a in ids},
                     "old_lines": {a: lines[a] for a in ids if a in lines}, "reason": reason, "follows": follows,
                     "finding": None, "task": task, "red": None, "sha256": None, "before_blob": None,
                     "previous_approval": None, "status": "pending", "at": td._now(), "settled_at": None,
                     "settle_reason": None})
    _to_run(root, saved)
    return saved


def recorded_criteria(root: Path) -> dict[str, dict[str, str | None]]:
    """{changed spec id: {criterion id: new text, or None when removed}} of the criterion items still pending or approved."""
    repo = td.repo_slug(root)
    with _lock():
        items = [e for e in _read() if e.get("repo") == repo and e.get("target") == "criterion"
                 and e.get("status") in {"pending", "approved"} and e.get("target_spec") and isinstance(e.get("new"), dict)]
    out: dict[str, dict[str, str | None]] = {}
    for e in items:
        out.setdefault(e["target_spec"], {}).update(e["new"])
    return out


def sync(root: Path, spec_id: str) -> list[dict]:
    """Mark the pending entries of `spec_id` approved or rejected by the Changelog lines of its spec.md committed at HEAD."""
    out = core.run(["git", "show", f"HEAD:docs/specs/{spec_id}/spec.md"], cwd=root, check=False)
    if out.returncode != 0:
        return []
    approved = set(_APPROVED_LINE.findall(out.stdout))
    rejected = {cid: why.strip() for cid, why in _REJECTED_LINE.findall(out.stdout)}
    repo, marked = td.repo_slug(root), []
    for e in pending(root, spec_id):
        cid = e["id"]
        if cid in rejected:
            fields = {"status": "rejected", "settle_reason": rejected[cid]}
        elif cid in approved:
            fields = {"status": "approved", "settle_reason": None}
        else:
            continue
        marked.append(update(repo, spec_id, cid, settled_at=td._now(), **fields))
    return marked
