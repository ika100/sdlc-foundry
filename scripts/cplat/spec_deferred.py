"""`cplat spec deferred` (spec 239): list, confirm, revert and restore the deferred test approvals of a spec.

An unattended run records a frozen acceptance-test fix with `cplat spec test-diff --defer` (`testdiff_defer`); the user settles each
entry later: `confirm` records their approval, `revert` puts the last accepted content back through a commit on the run's pull
request (or a new one after the merge), `restore` is the build's own undo of a looser change. The ledger is `testdiff_defer`'s.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import core
import pr_rules
import runs
import spec as specmod
import testdiff_defer as td
from core import PlatformError

ACTIONS = ("confirm", "revert", "restore")


def add_parser(sub) -> None:
    p = sub.add_parser("deferred", help="list, confirm, revert or restore the deferred test approvals of a spec (spec 239)",
                       description="cplat spec deferred <spec> [--json|--reviewer]; confirm <spec> <file> --reason TEXT; "
                                   "revert <spec> <file>; restore <spec> <file> --finding TEXT")
    p.add_argument("words", nargs="+", metavar="[confirm|revert|restore] spec [file]")
    p.add_argument("--reason", help="confirm: why the user approves the change")
    p.add_argument("--finding", help="restore: the reviewer's finding (DEFERRED LOOSER)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--reviewer", action="store_true", help="one DEFERRED line per pending entry, for the reviewer")


def _err(text: str) -> int:
    print(f"ERROR: {text}", file=sys.stderr)
    return 1


def _now() -> str:
    return td._now()


def _pending(root: Path, spec_id: str, file: str) -> dict | None:
    slug = td.repo_slug(root)
    return next((e for e in td.entries(slug, spec_id) if e.get("file") == file and e.get("status") == "pending"), None)


def _gh(root: Path, *args: str):
    return core.run(["gh", *args], cwd=root, check=False)


def _pr(root: Path, branch: str) -> dict | None:
    """{"url", "state"} of the newest pull request of `branch`, else None."""
    try:
        out = _gh(root, "pr", "list", "--head", branch, "--state", "all", "--json", "url,state", "--limit", "1")
        found = json.loads(out.stdout or "[]") if out.returncode == 0 else []
    except (OSError, ValueError, PlatformError):
        return None
    return found[0] if isinstance(found, list) and found and isinstance(found[0], dict) else None


def _comment(root: Path, pr: dict | None, branch: str, text: str) -> None:
    if not pr:
        print(f"note: no pull request for {branch}; no comment posted")
        return
    try:
        out = _gh(root, "pr", "comment", str(pr.get("url")), "--body", text)
        if out.returncode != 0:
            print(f"note: could not comment on {pr.get('url')}: {out.stderr.strip()}")
    except (OSError, PlatformError) as e:
        print(f"note: could not comment on {pr.get('url')}: {e}")


def _approvals(root: Path) -> tuple[Path, dict]:
    path = specmod._approvals_path(root)
    if path is None:
        raise PlatformError(f"{root} is not a git checkout")
    try:
        data = json.loads(path.read_text())
        return path, data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return path, {}


def _put_back(root: Path, entry: dict) -> None:
    """The approvals-file record of the file becomes the one the deferral replaced (removed when there was none)."""
    path, data = _approvals(root)
    mine = data.setdefault(entry["red"], {})
    if entry.get("previous_approval"):
        mine[entry["file"]] = entry["previous_approval"]
    else:
        mine.pop(entry["file"], None)
    path.write_text(json.dumps(data, indent=2) + "\n")


def _followup(entry: dict, status: str, reason: str, ref: str) -> None:
    if warning := runs.deferred_followup(entry.get("run_id"), entry["file"], status, reason, ref):
        print(warning, file=sys.stderr)


def _settled(root: Path, spec_id: str, file: str, **fields) -> dict:
    return td.update(td.repo_slug(root), spec_id, file, settled_at=_now(), **fields)


# ---------------- list ----------------

def _list(root: Path, spec_id: str, as_json: bool, reviewer: bool) -> int:
    items = td.entries(td.repo_slug(root), spec_id)
    if as_json:
        print(json.dumps(items, indent=2))
    elif reviewer:
        lines = [f"DEFERRED: {e['file']} — {e['rule']} — {e['reason']}" for e in items if e.get("status") == "pending"]
        print("\n".join(lines) or "DEFERRED: none")
    elif not items:
        print(f"no deferred test approvals for {spec_id}")
    else:
        for e in items:
            print(f"{e['file']}  {e['status']}  rule: {e['rule']}  task: {e.get('task')}  {e['reason']}")
    return 0


# ---------------- confirm ----------------

def _confirm(root: Path, spec_id: str, file: str, reason: str) -> int:
    entry = _pending(root, spec_id, file)
    if entry is None:
        return _err(f"{file}: no pending deferred approval for {spec_id}")
    _settled(root, spec_id, file, status="confirmed", settle_reason=reason)
    path, data = _approvals(root)                         # A7: the user's approval of the deferred content (the entry's hash)
    data.setdefault(entry["red"], {})[file] = {"sha256": entry["sha256"], "reason": reason, "kind": "approved", "at": _now()}
    path.write_text(json.dumps(data, indent=2) + "\n")
    _comment(root, _pr(root, entry["branch"]), entry["branch"], f"deferred test approval confirmed: {file} — {reason}")
    _followup(entry, "confirmed", reason, "")
    print(f"{file}: deferred approval confirmed")
    return 0


# ---------------- revert ----------------

def _default_branch(root: Path) -> str:
    out = core.run(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd=root, check=False)
    name = out.stdout.strip()
    return name.removeprefix("origin/") if out.returncode == 0 and name else "main"


def _git(wt: Path, *args: str) -> str:
    return core.run(["git", "-C", str(wt), *args]).stdout.strip()


def _revert_commit(root: Path, entry: dict, base: str, push_to: str, local: str, number: str) -> str:
    """Commit the last accepted content in a temporary worktree on `base`, push it to `push_to`; the new commit's sha."""
    blob = td._git_bytes(root, "cat-file", "blob", str(entry["before_blob"]))
    if blob.returncode != 0:
        raise PlatformError(f"the last accepted content of {entry['file']} is gone from this repository's objects")
    core.run(["git", "-C", str(root), "fetch", "origin", base])
    tmp = Path(tempfile.mkdtemp(prefix="cplat-revert-"))
    wt = tmp / "wt"
    try:
        core.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", local, str(wt), f"origin/{base}"])
        target = wt / entry["file"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob.stdout)
        _git(wt, "add", "--", entry["file"])
        _git(wt, "commit", "-q", "-s", "-m", f"test({number}): revert deferred change to {entry['file']}")
        sha = _git(wt, "rev-parse", "HEAD")
        _git(wt, "push", "origin", f"HEAD:refs/heads/{push_to}")
        return sha
    finally:
        core.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], check=False)
        core.run(["git", "-C", str(root), "branch", "-D", local], check=False)
        core.run(["rm", "-rf", str(tmp)], check=False)


def _revert(root: Path, spec_id: str, file: str) -> int:
    entry = _pending(root, spec_id, file)
    if entry is None:
        return _err(f"{file}: no pending deferred approval for {spec_id}")
    branch, number = entry["branch"], spec_id.split("-", 1)[0]
    pr = _pr(root, branch)
    state = str((pr or {}).get("state") or "").upper()
    if state not in ("OPEN", "MERGED"):
        return _err(f"{file}: the run's pull request is {'closed' if pr else 'missing'}: nothing to revert")
    local = f"cplat-revert-{number}-{os.getpid()}"
    title = f"test({number}): revert deferred change to {file}"
    if state == "OPEN":
        sha = _revert_commit(root, entry, branch, branch, local, number)
        ref, said = sha, f"{file}: reverted in {sha[:7]} on {branch}"
    else:
        default = _default_branch(root)
        new = f"revert/{number}-deferred-" + file.replace("/", "-").replace(".", "-")
        _revert_commit(root, entry, default, new, local, number)
        if pr_rules.title_error(title):
            title = pr_rules.fit(title)
        body = (f"Reverts the deferred test approval of {file} (spec {spec_id}, rule: {entry['rule']}).\n\n"
                f"Reason it was deferred: {entry['reason']}\nChange: {entry['diff']}\nThe run's pull request: {pr.get('url')}\n")
        created = _gh(root, "pr", "create", "--base", default, "--head", new, "--title", title, "--body", body)
        if created.returncode != 0:
            return _err(f"{file}: could not open the revert pull request: {created.stderr.strip()}")
        ref = created.stdout.strip().splitlines()[-1] if created.stdout.strip() else new
        said = f"{file}: revert opened as {ref}"
    _settled(root, spec_id, file, status="reverted", settle_ref=ref)
    _put_back(root, entry)
    _comment(root, pr, branch, f"deferred test approval reverted: {file} — {ref}")
    _followup(entry, "reverted", "", ref)
    print(said)
    return 0


# ---------------- restore ----------------

def _restore(root: Path, spec_id: str, file: str, finding: str) -> int:
    entry = _pending(root, spec_id, file)
    if entry is None:
        return _err(f"{file}: no pending deferred approval for {spec_id}")
    blob = td._git_bytes(root, "cat-file", "blob", str(entry["before_blob"]))
    if blob.returncode != 0:
        return _err(f"the last accepted content of {file} is gone from this repository's objects")
    old = blob.stdout.decode("utf-8", "replace")
    result, back, kept, why = None, [], [], "the file changed after the deferral"
    try:
        now = (root / file).read_bytes()
    except OSError:
        now, why = None, "the file is gone"
    if now is not None and hashlib.sha256(now).hexdigest() == entry.get("sha256"):   # #1461: only the flagged changes
        result, back, kept, why = td.split_revert(old, now.decode("utf-8", "replace"), finding, entry.get("answer") or None, file)
    if not td.write_back(root, file, result.encode() if result is not None else blob.stdout):
        return _err(f"could not write {file}")
    _put_back(root, entry)
    _settled(root, spec_id, file, status="reverted", settle_reason=finding)

    def mark(rec: dict) -> None:
        for item in rec.get("deferred_test_approvals") or []:
            if isinstance(item, dict) and item.get("file") == file:
                item["status"] = "reverted"
    runs.mutate(entry.get("run_id"), mark)
    _followup(entry, "reverted", finding, "")
    if result is None:
        print(f"{file}: restored to its last accepted content (DEFERRED LOOSER: {finding})")
        if why:
            print(f"  whole file: {why}")
        return 0
    td._record(root, entry["red"], file, old, result.encode(), why, str(entry.get("answer") or "") if why == "answer" else "",
               entry.get("task"), str(entry.get("reason") or ""), spec_id)
    print(f"{file}: put back only the flagged change (DEFERRED LOOSER: {finding})")
    print(f"  put back: {'; '.join(back)}")
    print(f"  kept: {'; '.join(kept)} (deferred approval recorded again, rule: {why})")
    return 0


# ---------------- entry ----------------

def main(ns, root: Path) -> int:
    words = list(ns.words)
    action = words.pop(0) if words[0] in ACTIONS else None
    try:
        spec_id = specmod.find(root, words[0]).id
        file = words[1] if len(words) > 1 else None
        if action is None:
            return _list(root, spec_id, ns.json, ns.reviewer)
        if file is None or (action == "confirm" and not ns.reason) or (action == "restore" and not ns.finding):
            need = {"confirm": "<file> --reason", "revert": "<file>", "restore": "<file> --finding"}[action]
            print(f"ERROR: cplat spec deferred {action} needs {need}", file=sys.stderr)
            return 2
        if action != "restore" and td.unattended():
            return _err("only the user confirms a deferred approval")
        if action == "confirm":
            return _confirm(root, spec_id, file, ns.reason)
        if action == "revert":
            return _revert(root, spec_id, file)
        return _restore(root, spec_id, file, ns.finding)
    except (OSError, PlatformError) as e:
        return _err(str(e))
