"""Spec 269: the person approves or rejects a pending correction (`cplat spec corrections approve|reject`, and the keyed answer
of `cplat dispatch answer`).

A settlement is committed, so it reaches a remote slot and survives a lost git dir: a Changelog line in the built spec (and, for
a criterion, the `approved:` line of the changed spec). A rejection puts the approved content back, reopens the task and sends the
ship state back to the build (`corrections_rebuild`). Contract: design.md of spec 269, Decisions 9 and 12.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import core
import corrections
import red_scope
import runs
import ship
import spec as specmod
import testdiff_defer as td
from core import PlatformError

NOT_PERSON = "only the person approves spec changes"


# ---------------- the checkout ----------------

def _branch(path: Path) -> str:
    return core.run(["git", "branch", "--show-current"], cwd=path, check=False).stdout.strip()


def _checkout(root: Path, e: dict) -> Path:
    """The entry's worktree when it exists and is on the entry's branch, else this checkout when it is on that branch."""
    branch = str(e.get("branch") or "")
    wt = e.get("worktree")
    if branch and wt and Path(wt).is_dir() and _branch(Path(wt)) == branch:
        return Path(wt)
    if branch and _branch(root) == branch:
        return root
    raise PlatformError(f"check out {branch or 'the branch of the build'}, or answer with cplat dispatch answer")


def _pending(root: Path, spec_id: str, cid: str, item: dict | None) -> dict:
    if not corrections.person_present():
        raise PlatformError(NOT_PERSON)
    found = corrections.entry(td.repo_slug(root), spec_id, cid) or item
    if not found or found.get("status", "pending") != "pending":
        raise PlatformError(f"{cid}: no pending spec correction for {spec_id}")
    return found


# ---------------- text edits ----------------

def _spec_file(wt: Path, spec_id: str) -> Path:
    path = wt / "docs" / "specs" / spec_id / "spec.md"
    if not path.is_file():
        raise PlatformError(f"{spec_id}: unknown spec in {wt}")
    return path


def _changelog(path: Path, line: str) -> None:
    text = path.read_text()
    m = specmod.FRONT.match(text)
    if m:
        path.write_text(text[:m.start(2)] + specmod.add_changelog(m.group(2), line))
    else:
        path.write_text(specmod.add_changelog(text, line))


def _block(lines: list[str], start: int, hi: int) -> int:
    """End (exclusive) of the criterion bullet that starts at `start`: its indented continuation lines are part of it."""
    end = start + 1
    while end < hi and lines[end].strip() and lines[end][:1].isspace() and not specmod.AC_LINE.match(lines[end]):
        end += 1
    return end


def _ac_range(lines: list[str]) -> tuple[int, int]:
    lo = next((i + 1 for i, ln in enumerate(lines) if re.match(r"^## +acceptance criteria\s*$", ln, re.I)), None)
    if lo is None:
        raise PlatformError("the spec has no Acceptance criteria section")
    hi = next((i for i in range(lo, len(lines)) if re.match(r"^## +\S", lines[i])), len(lines))
    return lo, hi


def put_criteria_back(text: str, old_lines: dict[str, str], ids: list[str]) -> str:
    """Each criterion of `ids` goes back to its approved bullet (`old_lines`): a removed one is inserted after its predecessor,
    an added one (no old line) is removed."""
    lines = text.split("\n")
    for aid in red_scope.sort_ids(ids):
        lo, hi = _ac_range(lines)
        at = next((i for i in range(lo, hi) if (m := specmod.AC_LINE.match(lines[i])) and m.group(2) == aid), None)
        if at is not None:
            end = _block(lines, at, hi)
            lines[at:end] = old_lines[aid].split("\n") if aid in old_lines else []
        elif aid in old_lines:
            before = [(i, m.group(2)) for i in range(lo, hi) if (m := specmod.AC_LINE.match(lines[i]))
                      and red_scope.sort_ids([m.group(2), aid])[0] == m.group(2) and m.group(2) != aid]
            if before:
                at = _block(lines, before[-1][0], hi)
            else:
                at = lo + 1 if lo < len(lines) and not lines[lo].strip() else lo
            lines[at:at] = old_lines[aid].split("\n")
    return "\n".join(lines)


def _reopen(plan: Path, task: str) -> bool:
    """Remove `done: true` of `task` in plan.md's front matter by editing only its line; False when nothing changed."""
    if not plan.is_file():
        return False
    text = plan.read_text()
    m = re.match(r"---\n(.*?\n)---\n", text, flags=re.S)
    if not m:
        return False
    lines = m.group(1).splitlines(keepends=True)
    ident = rf"(?:id:\s*{re.escape(task)}\b|\{{[^\n]*?\bid:\s*{re.escape(task)}\b)"
    start = next((i for i, ln in enumerate(lines) if re.match(rf"\s*-\s+{ident}", ln)), None)
    if start is None:
        return False
    if re.match(r"\s*-\s+\{", lines[start]):
        ln = lines[start]
        new = re.sub(r",\s*done:\s*true\b", "", ln, count=1)
        if new == ln:
            new = re.sub(r"\bdone:\s*true\s*,\s*", "", ln, count=1)
        if new == ln:
            new = re.sub(r"\{\s*done:\s*true\s*\}", "{}", ln, count=1)
        if new == ln:
            return False
        lines[start] = new
    else:
        indent = re.match(r"\s*", lines[start]).group(0)
        end = start + 1
        while end < len(lines) and re.match(rf"{indent}\s+\S", lines[end]) and not re.match(rf"{indent}-\s", lines[end]):
            end += 1
        hit = next((i for i in range(start + 1, end) if re.match(r"\s+done:\s*true\s*$", lines[i])), None)
        if hit is None:
            return False
        del lines[hit]
    plan.write_text(text[:m.start(1)] + "".join(lines) + text[m.end(1):])
    return True


# ---------------- git ----------------

def _commit(wt: Path, paths: list[str], subject: str) -> str:
    core.run(["git", "add", "--", *paths], cwd=wt)
    core.run(["git", "commit", "-q", "-s", "-m", subject, "--", *paths], cwd=wt)
    return core.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=wt).stdout.strip()


def _push(wt: Path, branch: str) -> None:
    if core.run(["git", "rev-parse", "--abbrev-ref", "--symbolic-full-name", f"{branch}@{{u}}"], cwd=wt, check=False).returncode:
        return
    out = core.run(["git", "push", "origin", branch], cwd=wt, check=False)
    if out.returncode != 0:
        lines = (out.stderr or out.stdout).strip().splitlines()
        print(f"note: could not push {branch}: {lines[-1] if lines else 'git push failed'}; the land pushes it later")


def _approvals(wt: Path) -> tuple[Path, dict]:
    path = specmod._approvals_path(wt)
    if path is None:
        raise PlatformError(f"{wt} is not a git checkout")
    try:
        data = json.loads(path.read_text())
        return path, data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return path, {}


# ---------------- the record ----------------

def _settled(root: Path, spec_id: str, e: dict, status: str, reason: str | None) -> None:
    repo = td.repo_slug(root)
    try:
        saved = corrections.update(repo, spec_id, e["id"], status=status, settle_reason=reason, settled_at=td._now())
        corrections._to_run(root, saved)
    except PlatformError:
        pass                                    # an item taken from the stop's ship state has no ledger entry here
    if warning := runs.correction_followup(e.get("run_id"), e["id"], status, reason or ""):
        print(warning, file=sys.stderr)


def _one_line(text: str) -> str:
    return " ".join(text.split())


# ---------------- approve ----------------

def approve(root: Path, spec_id: str, cid: str, item: dict | None = None) -> list[str]:
    """Approve pending correction `cid` of the built spec; the lines to print."""
    e = _pending(root, spec_id, cid, item)
    wt = _checkout(root, e)
    built = _spec_file(wt, spec_id)
    number = spec_id.split("-", 1)[0]
    paths = [built.relative_to(wt).as_posix()]
    if e.get("target") == "criterion":
        changed = _spec_file(wt, str(e["target_spec"]))
        ids = ", ".join(red_scope.sort_ids((e.get("new") or {}).keys()))
        _changelog(changed, f"approved: {ids} follow {e.get('follows')} (spec {spec_id})")
        paths.append(changed.relative_to(wt).as_posix())
        _changelog(built, f"correction {cid} approved by the user: {e['file']}")
    else:
        path, data = _approvals(wt)
        data.setdefault(e["red"], {})[e["file"]] = {"sha256": e["sha256"], "reason": f"correction {cid}", "kind": "approved",
                                                   "at": td._now()}
        path.write_text(json.dumps(data, indent=2) + "\n")
        _changelog(built, f"correction {cid} approved by the user: {e['file']} (sha256 {e['sha256']})")
    _commit(wt, paths, f"docs(spec): approve correction {cid} of {number}")
    _settled(root, spec_id, e, "approved", None)
    return [f"{cid}: approved"]


# ---------------- reject ----------------

def _frozen(wt: Path, e: dict) -> bytes:
    blob = e.get("before_blob")
    if blob:
        out = td._git_bytes(wt, "cat-file", "blob", str(blob))
        if out.returncode == 0:
            return out.stdout
    text = td.last_accepted(wt, e["red"], e["file"])
    if text is None:
        raise PlatformError(f"the last accepted content of {e['file']} is gone from this repository")
    return text.encode()


def _to_build(wt: Path, spec_id: str, e: dict, reason: str) -> None:
    """The ship state (revived from its archive when the run ended escalated) goes back to the build with the rebuild recorded."""
    if not ship.state_path(wt).is_file():
        ship.revive_escalated(wt, spec_id)
    st = ship.load_state(wt)
    if not st:
        return
    rebuild = st.get("corrections_rebuild") if isinstance(st.get("corrections_rebuild"), dict) else {}
    tasks = [*(rebuild.get("tasks") or []), {"task": e.get("task"), "cid": e["id"], "file": e["file"], "reason": reason}]
    ship.save_state(wt, {**st, "phase": "build", "corrections_rebuild": {**rebuild, "tasks": tasks}})


def reject(root: Path, spec_id: str, cid: str, reason: str, item: dict | None = None) -> list[str]:
    """Reject pending correction `cid`: the approved content comes back, its task is built again; the lines to print."""
    reason = _one_line(reason)
    e = _pending(root, spec_id, cid, item)
    wt = _checkout(root, e)
    built = _spec_file(wt, spec_id)
    number = spec_id.split("-", 1)[0]
    paths = [built.relative_to(wt).as_posix()]
    if e.get("target") == "criterion":
        changed = _spec_file(wt, str(e["target_spec"]))
        ids = list({*(e.get("old_lines") or {}), *(e.get("new") or {})})
        changed.write_text(put_criteria_back(changed.read_text(), e.get("old_lines") or {}, ids))
        paths.append(changed.relative_to(wt).as_posix())
    else:
        if not td.write_back(wt, e["file"], _frozen(wt, e)):
            raise PlatformError(f"could not write {e['file']}")
        paths.append(e["file"])
        path, data = _approvals(wt)
        mine = data.setdefault(e["red"], {})
        if e.get("previous_approval"):
            mine[e["file"]] = e["previous_approval"]
        else:
            mine.pop(e["file"], None)
        path.write_text(json.dumps(data, indent=2) + "\n")
    _changelog(built, f"correction {cid} rejected by the user: {reason}")
    task = e.get("task")
    if task and _reopen(wt / "docs" / "specs" / spec_id / "plan.md", str(task)):
        paths.append(f"docs/specs/{spec_id}/plan.md")
    sha = _commit(wt, paths, f"test({number}): reject correction {cid} of {e['file']}")
    _push(wt, str(e.get("branch") or _branch(wt)))
    _to_build(wt, spec_id, e, reason)
    _settled(root, spec_id, e, "rejected", reason)
    again = f"; task {task} is built again" if task else ""
    return [f"{cid}: rejected; {e['file']} is back to its approved content in {sha}{again}"]
