"""Spec 275: which Changelog answers of a spec the person really gave.

`cplat dispatch answer` records the sha of every commit that writes an `answer to the stop of ... approved by the user:` line in
the machine-local ledger `<runs state dir>/answer-commits.json`; a remote runner gets them as `CPLAT_ANSWER_COMMITS`. A
Changelog answer counts only when the default branch holds the line or a recorded commit (an ancestor of HEAD) added it. The
module also finds the spec whose answers count (AC-275.3). `testdiff_defer` imports this module, so it is imported lazily here.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Iterator

import core
import runs

LEDGER = "answer-commits.json"
_HEX = re.compile(r"^[0-9a-f]{7,40}$")
_RED_SUBJECT = re.compile(r"acceptance tests for (\d{3,}-[\w-]+|\d{3,})\b")
_DATE = re.compile(r"^-\s+(\d{4}-\d{2}-\d{2})\b")


# ---------------- the ledger ----------------

def _path() -> Path:
    return runs.state_dir() / LEDGER


@contextlib.contextmanager
def _lock() -> Iterator[None]:
    d = runs.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ".answer-commits.lock", "a") as lock:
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


def record(repo: str | None, spec_id: str, commit: str, unit: str, text: str,
           file: str | None = None, sha256: str | None = None, lines: str | None = None,
           verdict: str | None = None, blob: str | None = None) -> dict:
    """Append the commit that wrote one answer line; returns the entry."""
    import testdiff_defer
    entry = {"repo": repo, "spec": spec_id, "commit": commit, "unit": unit, "file": file, "sha256": sha256,
             "lines": lines, "verdict": verdict, "blob": blob, "text": text, "at": testdiff_defer._now()}
    with _lock():
        items = _read()
        items.append(entry)
        _write(items)
    return dict(entry)


def entries(repo: str | None, spec_id: str) -> list[dict]:
    with _lock():
        return [e for e in _read() if e.get("repo") == repo and e.get("spec") == spec_id]


def commits(repo: str | None, spec_id: str) -> list[str]:
    """Ledger commits of the spec, then those of CPLAT_ANSWER_COMMITS, deduplicated in that order."""
    found = [str(e.get("commit") or "") for e in entries(repo, spec_id)]
    found += re.split(r"[,\s]+", os.environ.get("CPLAT_ANSWER_COMMITS", ""))
    out: list[str] = []
    for c in found:
        if _HEX.match(c) and c not in out:
            out.append(c)
    return out


def answered(repo: str | None, spec_id: str) -> dict[str, list[dict]]:
    """file -> its ledger entries, newest last."""
    out: dict[str, list[dict]] = {}
    for e in entries(repo, spec_id):
        if e.get("file"):
            out.setdefault(str(e["file"]), []).append(e)
    return out


# ---------------- git ----------------

def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, errors="replace")


def _resolves(root: Path, ref: str) -> bool:
    return _git(root, "rev-parse", "--verify", "-q", ref).returncode == 0


def default_ref(root: Path) -> str | None:
    """Default branch as the clone knows it, without a fetch: origin/HEAD, else origin/main, else main."""
    out = _git(root, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    head = out.stdout.strip()
    if out.returncode == 0 and head and _resolves(root, head):
        return head
    for ref in ("refs/remotes/origin/main", "main"):
        if _resolves(root, ref):
            return ref
    return None


def _spec_dirs(root: Path, ref: str | None) -> list[str]:
    if ref is None:
        return []
    out = _git(root, "ls-tree", "--name-only", ref, "docs/specs/")
    return [Path(ln).name for ln in out.stdout.splitlines() if ln.strip()] if out.returncode == 0 else []


def _has_spec(root: Path, spec_id: str, ref: str | None) -> bool:
    return any(_git(root, "cat-file", "-e", f"{r}:docs/specs/{spec_id}/spec.md").returncode == 0
               for r in ("HEAD", ref) if r)


def _resolve_id(root: Path, ident: str, ref: str | None) -> str | None:
    if ident.isdigit():
        names = {n for r in ("HEAD", ref) if r for n in _spec_dirs(root, r) if n.startswith(f"{ident}-")}
        if len(names) != 1:
            return None
        ident = next(iter(names))
    return ident if _has_spec(root, ident, ref) else None


def spec_for_answers(root: Path, red: str) -> str | None:
    """AC-275.3: the spec whose Changelog answers count: ship state, else the red commit's subject, else the branch."""
    ref = default_ref(root)
    candidates: list[str] = []
    d = core.git_dir(root)
    try:
        state = json.loads((d / "cplat-ship.json").read_text()) if d else {}
    except (OSError, ValueError):
        state = {}
    if isinstance(state, dict) and state.get("spec"):
        candidates.append(str(state["spec"]))
    if red and (m := _RED_SUBJECT.search(_git(root, "log", "-1", "--format=%s", red).stdout)):
        candidates.append(m.group(1))
    branch = _git(root, "branch", "--show-current").stdout.strip()
    if branch.startswith("feature/") and branch != "feature/":
        candidates.append(branch.removeprefix("feature/"))
    for c in candidates:
        if (found := _resolve_id(root, c, ref)):
            return found
    return None


def trusted_answer_lines(root: Path, spec_id: str) -> list[dict]:
    """The answer lines the person gave, newest first, as `{"date", "text", "commit"}`: lines of the default branch's spec.md
    (`commit` None), plus lines a recorded commit that is an ancestor of HEAD added (`commit` is that commit). HEAD order,
    last first, then lines gone from HEAD by date."""
    import testdiff_defer
    rx = testdiff_defer._CHANGELOG_ANSWER
    path = f"docs/specs/{spec_id}/spec.md"

    def lines(text: str) -> list[str]:
        return [m.group(0).strip() for m in rx.finditer(text)]

    trusted: dict[str, str | None] = {}
    ref = default_ref(root)
    if ref and (out := _git(root, "show", f"{ref}:{path}")).returncode == 0:
        trusted.update({ln: None for ln in lines(out.stdout)})
    slug = testdiff_defer.repo_slug(root)
    for c in commits(slug, spec_id):
        if _git(root, "merge-base", "--is-ancestor", c, "HEAD").returncode != 0:
            continue
        shown = _git(root, "show", "--format=", "-U0", c, "--", path)
        if shown.returncode == 0:
            added = "\n".join(ln[1:] for ln in shown.stdout.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
            for ln in lines(added):
                trusted.setdefault(ln, c)
    head = _git(root, "show", f"HEAD:{path}")
    in_head = lines(head.stdout) if head.returncode == 0 else []
    ordered = [ln for ln in reversed(in_head) if ln in trusted]
    seen = set(ordered)
    rest = sorted((ln for ln in trusted if ln not in seen),
                  key=lambda ln: (_DATE.match(ln).group(1) if _DATE.match(ln) else ""), reverse=True)
    found: list[dict] = []
    for ln in [*ordered, *rest]:
        m, d = rx.match(ln), _DATE.match(ln)
        if m and not any(e["text"] == m.group(1) for e in found):
            found.append({"date": d.group(1) if d else "", "text": m.group(1), "commit": trusted[ln]})
    return found


def trusted_answers(root: Path, spec_id: str) -> list[str]:
    """The texts of the answer lines the person gave, newest first (see `trusted_answer_lines`)."""
    return [e["text"] for e in trusted_answer_lines(root, spec_id)]
