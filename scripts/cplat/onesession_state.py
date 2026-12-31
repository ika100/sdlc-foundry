"""State of the one-session build path (spec 292): constants, start refusals, the git marker and rounds, the code-tree key,
the per-worktree state file and the per-commit check cache.

The path and the rounds live in git (the `Build-path` trailer and the `One-session-round` trailers on the feature branch),
so any worktree finds them. The state file `<git dir>/cplat-one-session.json` (ADR-051) caches what a driver learned per
commit: check results, the last outcome, the reviewed tree key, a running driver and a recorded stop.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable

import ci_reuse
import core
import runs
import spec as specmod

SHAPES = ("service-python", "library-python", "platform")
MAX_CRITERIA = specmod.MANY_CRITERIA
ROUND_CAP = 3
FAULT_BUDGET = 1800
FAULT_MAX = 20
MARKER = "Build-path: one-session"
ROUND_TRAILER = "One-session-round"
STATE_FILE = "cplat-one-session.json"
KEEP_COMMITS = 6                    # commits whose check results the state file keeps

CHECKLIST_OLD = "Acceptance tests were written from the approved spec before the code"
CHECKLIST_NEW = ("- [x] Built in one session: tests were written with the code; checks, a fault check and an independent "
                 "review judged them")
_OLD_LINE = re.compile(r"^\s*- \[[ xX]\] " + re.escape(CHECKLIST_OLD) + r"\s*$")
_ROUND_LINE = re.compile(rf"^{ROUND_TRAILER}:\s*(\d+)\s*$", re.M)


def _git(repo: Path, *args: str) -> str:
    return core.run(["git", *args], cwd=repo, check=False).stdout.strip()


def _revs(repo: Path, spec_id: str) -> list[str]:
    """HEAD and the feature branch of the spec, those that exist."""
    revs = ["HEAD"]
    ref = f"feature/{spec_id}"
    if core.run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{ref}"], cwd=repo, check=False).returncode == 0:
        revs.append(f"refs/heads/{ref}")
    return [r for r in revs if core.run(["git", "rev-parse", "--verify", "-q", r], cwd=repo, check=False).returncode == 0]


# ---------------- git marker and rounds ----------------

def is_one_session(repo: Path, spec_id: str) -> bool:
    """The `Build-path` marker is on HEAD's history or on `feature/<id>`."""
    for rev in _revs(repo, spec_id):
        out = _git(repo, "log", "--fixed-strings", f"--grep={MARKER}", "--format=%H", "-n", "1", rev, "--")
        if out:
            return True
    return False


def path_of(repo: Path, spec_id: str | None) -> str:
    return "one-session" if spec_id and is_one_session(repo, spec_id) else "role-agents"


def _trailer_rounds(repo: Path, spec_id: str) -> int:
    best = 0
    for rev in _revs(repo, spec_id):
        out = _git(repo, "log", f"--grep=^{ROUND_TRAILER}:", "--format=%B%x00", rev, "--")
        for m in _ROUND_LINE.finditer(out):
            best = max(best, int(m.group(1)))
    return best


def rounds(repo: Path, spec_id: str) -> int:
    """Rounds used: the state file, else the highest round trailer on the branch, else 0. The larger of the two when both exist."""
    st = load(repo, spec_id)
    n = st.get("rounds")
    return max(n, _trailer_rounds(repo, spec_id)) if isinstance(n, int) else _trailer_rounds(repo, spec_id)


def add_round(repo: Path, spec_id: str, cause: str) -> bool:
    """Count a round. False when ROUND_CAP rounds are used (nothing is added: the build stops)."""
    used = rounds(repo, spec_id)
    if used >= ROUND_CAP:
        return False

    def bump(st: dict) -> None:
        st["rounds"] = used + 1
        st.setdefault("causes", []).append({"round": used + 1, "cause": cause, "at": _now()})

    update(repo, spec_id, bump)
    return True


# ---------------- refusals ----------------

def _acceptance_commit(repo: Path, spec_id: str) -> str | None:
    for rev in _revs(repo, spec_id):
        out = _git(repo, "log", "--fixed-strings", f"--grep=acceptance tests for {spec_id}", "--format=%H", "-n", "1", rev, "--")
        if out:
            return out.splitlines()[0]
    return None


def refusal(repo: Path, sp: specmod.Spec) -> str | None:
    """The first reason a spec cannot start on the one-session path (AC-292.3), else None. Reads only."""
    if sp.status not in ("approved", "building"):
        return f"{sp.id} is {sp.status}; only an approved spec is built"
    if is_one_session(repo, sp.id):
        return None
    shape = specmod.spec_shape(sp, specmod.repo_shape(repo))
    if shape not in SHAPES:
        return f"shape {shape} has no fault check (one-session builds need service-python, library-python or platform)"
    if sp.meta.get("parent"):
        return f"{sp.id} is a part of system spec {sp.meta['parent']}"
    n = len(sp.active_acs())
    if n > MAX_CRITERIA:
        return f"{sp.id} has {n} active criteria (at most {MAX_CRITERIA})"
    if (sp.dir / "plan.md").is_file():
        return "today's path has started: plan.md exists"
    sha = _acceptance_commit(repo, sp.id)
    if sha:
        return f"today's path has started: acceptance tests committed in {sha[:7]}"
    return None


# ---------------- tree key ----------------

def tree_key(repo: Path, rev: str = "HEAD") -> str:
    """sha256 over the paths and blob ids of the committed tree, without docs: a doc-only commit keeps it."""
    out = core.run(["git", "ls-tree", "-r", "-z", rev], cwd=repo, check=False).stdout
    h = hashlib.sha256()
    for ent in sorted(e for e in out.split("\0") if e):
        meta, _, path = ent.partition("\t")
        if ci_reuse.is_doc(path):
            continue
        h.update(f"{meta.split()[-1]} {path}\n".encode())
    return h.hexdigest()


def review_current(repo: Path, spec_id: str) -> bool:
    """The last outcome is `passed` and the reviewed code tree is HEAD's."""
    last = load(repo, spec_id).get("last") or {}
    return last.get("outcome") == "passed" and bool(last.get("tree")) and last["tree"] == tree_key(repo)


# ---------------- state file ----------------

def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def state_path(repo: Path) -> Path:
    base = core.git_dir(repo)
    if base is None:
        raise core.PlatformError(f"{repo} is not a git repository")
    return base / STATE_FILE


def load(repo: Path, spec_id: str) -> dict:
    """The state of this spec in this worktree; an empty dict when there is none (or it belongs to another spec)."""
    try:
        data = json.loads(state_path(repo).read_text())
    except (OSError, ValueError, core.PlatformError):
        return {}
    return data if isinstance(data, dict) and data.get("spec") == spec_id else {}


def save(repo: Path, spec_id: str, data: dict) -> None:
    """Atomic write of the state (temp file, then rename)."""
    runs._atomic_write(state_path(repo), json.dumps({**data, "spec": spec_id}, indent=2))


def update(repo: Path, spec_id: str, fn: Callable[[dict], None]) -> dict:
    """Read-modify-write under the run-state lock; `fn` must not call `update` again."""
    with runs._locked():
        data = load(repo, spec_id)
        fn(data)
        save(repo, spec_id, data)
        return data


def cached_check(repo: Path, spec_id: str, sha: str, name: str) -> dict | None:
    """The recorded result of check `name` on commit `sha`: {"result", "summary", "log"}, or None."""
    res = ((load(repo, spec_id).get("commits") or {}).get(sha) or {}).get("checks", {}).get(name)
    return res if isinstance(res, dict) else None


def put_check(repo: Path, spec_id: str, sha: str, name: str, result: dict) -> None:
    """Record one check result for a commit; only the newest KEEP_COMMITS commits stay."""
    def put(st: dict) -> None:
        commits = st.setdefault("commits", {})
        entry = commits.setdefault(sha, {"at": _now()})
        entry.setdefault("checks", {})[name] = result
        for old in sorted(commits, key=lambda k: commits[k].get("at", ""))[:-KEEP_COMMITS]:
            del commits[old]

    update(repo, spec_id, put)


def record_outcome(repo: Path, spec_id: str, sha: str, outcome: str, **extra: Any) -> dict:
    """The outcome of the driver for a commit (`red`, `refused`, `passed`); `passed` records the reviewed tree key."""
    last = {"commit": sha, "outcome": outcome, "at": _now(), **extra}
    if outcome == "passed":
        last["tree"] = tree_key(repo, sha)

    def put(st: dict) -> None:
        st["last"] = last

    update(repo, spec_id, put)
    return last


# ---------------- unfinished build, records, PR body ----------------

def unfinished_line(repo: Path, spec_id: str, not_done: list[str] | tuple[str, ...] = ()) -> str | None:
    """`not finished in one session: <k> of <m> criteria done, missing: <ids>` (AC-292.9), or None when nothing is missing.

    Missing: active criteria no test names plus `not_done`; when both are empty, every criterion without a `met` verdict
    recorded for the current tree."""
    sp = specmod.find(repo, spec_id)
    active = sp.active_acs()
    shape = specmod.spec_shape(sp, specmod.repo_shape(repo))
    traced = specmod.trace(repo, sp, specmod.repo_test_globs(repo, shape))
    missing = {a for a in active if not traced.get(a)} | {a for a in not_done if a in active}
    if not missing:
        last = load(repo, spec_id).get("last") or {}
        met = set(last.get("met") or []) if last.get("tree") == tree_key(repo) else set()
        missing = set(active) - met
    if not missing:
        return None
    ids = [a for a in active if a in missing]
    return f"not finished in one session: {len(active) - len(ids)} of {len(active)} criteria done, missing: {', '.join(ids)}"


def is_one_session_record(rec: dict) -> bool:
    bench = rec.get("benchmark")
    return rec.get("build_path") == "one-session" or (isinstance(bench, dict) and bench.get("build_path") == "one-session")


def pr_body(body: str, rounds: int, fault_line: str) -> str:
    """Replace the acceptance-tests-first checklist line by the one-session line and add the path line after the first heading."""
    lines = body.split("\n")
    out: list[str] = []
    replaced = False
    for ln in lines:
        if _OLD_LINE.match(ln):
            if not replaced:
                out.append(CHECKLIST_NEW)
                replaced = True
            continue
        out.append(ln)
    if not replaced:
        while out and out[-1] == "":
            out.pop()
        out.extend([CHECKLIST_NEW, ""])
    path_line = f"**Build path:** one-session, rounds {rounds} of {ROUND_CAP} · {fault_line}"
    at = next((i for i, ln in enumerate(out) if ln.startswith("#")), None)
    if at is None:
        return "\n".join([path_line, "", *out])
    return "\n".join([*out[:at + 1], "", path_line, *out[at + 1:]] if out[at + 1:at + 2] == [""] else
                     [*out[:at + 1], "", path_line, "", *out[at + 1:]])
