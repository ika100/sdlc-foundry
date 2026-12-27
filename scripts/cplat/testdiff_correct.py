"""Spec 269: `cplat spec test-diff --correct`: a frozen test an independent review finds wrong is corrected and recorded.

The review verdict is recorded by `cplat spec corrections review` (`record_review`, stored per red commit in the git dir);
`correct` reads only that record, judges the change by the AC-239.3 rules of `testdiff_defer.judge` and records an accepted
file through `corrections.record_test`. Contract: design.md, sections "`cplat spec corrections review`" and "`test-diff --correct`".
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import core
import corrections
import runs
import testdiff_defer as td
from core import PlatformError

REVIEWS = "cplat-test-reviews.json"
KINDS = ("design", "existing", "main-moved")
_AC = re.compile(r"AC-\d+\.\d+")
_BARRED = ("coder", "tester", "quality")
_APPROVED = re.compile(r"^- \d{4}-\d{2}-\d{2} correction (C\d+) approved by the user: (\S+) \(sha256 ([0-9a-f]{64})\)", re.M)


# ---------------- the review store ----------------

def _path(root: Path) -> Path:
    d = core.git_dir(root)
    if d is None:
        raise PlatformError(f"{root} is not a git checkout")
    return d / REVIEWS


def _load(root: Path) -> dict:
    try:
        data = json.loads(_path(root).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def check_review(verdict: str | None, kind: str | None, finding: str | None, by: str | None) -> str | None:
    """The exit-2 message of a review call that is not well formed, else None."""
    if verdict not in ("wrong", "right"):
        return "--verdict must be wrong or right"
    if not finding or not by:
        return "--finding and --by are required"
    if by in _BARRED or any(by.endswith(f":{b}") for b in _BARRED):
        return "the review is by an agent that is neither the task's coder nor the test's tester"
    if kind is not None and kind not in KINDS:
        return f"--kind must be one of {', '.join(KINDS)}"
    if verdict == "wrong" and kind is None:
        return f"a wrong verdict needs --kind ({', '.join(KINDS)})"
    if verdict == "wrong" and not _AC.search(finding):
        return "a wrong verdict needs a finding that names a criterion id (AC-<NNN>.<n>)"
    return None


def record_review(root: Path, red: str, file: str, verdict: str, kind: str | None, finding: str, by: str,
                  task: str | None) -> dict:
    import spec
    item = {"verdict": verdict, "kind": kind, "finding": finding, "by": by, "task": task, "at": td._now()}
    data = _load(root)
    data.setdefault(spec._red_sha(root, red), {})[file] = item
    path = _path(root)
    path.write_text(json.dumps(data, indent=2) + "\n")
    runs.add_to(runs.current_run(root), "test_reviews", {"file": file, **item})
    return item


def review_for(root: Path, red: str, file: str) -> dict | None:
    import spec
    found = _load(root).get(spec._red_sha(root, red))
    item = found.get(file) if isinstance(found, dict) else None
    return item if isinstance(item, dict) else None


# ---------------- committed approvals ----------------

def committed_approvals(root: Path) -> dict[tuple[str, str], str]:
    """{(file, sha256): "C<n>"} of the `correction C<n> approved by the user` lines the judged specs commit at HEAD."""
    import spec
    out: dict[tuple[str, str], str] = {}
    for sp in spec.judged_specs(root):
        text = core.run(["git", "show", f"HEAD:docs/specs/{sp.id}/spec.md"], cwd=root, check=False)
        if text.returncode == 0:
            for cid, f, sha in _APPROVED.findall(text.stdout):
                out[(f, sha)] = cid
    return out


# ---------------- --correct ----------------

def _escalate(file: str, cid: str) -> str:
    return (f"  escalate: cplat component ship escalate '{file}: the rebuild after the rejected correction {cid} cannot pass' "
            f"--cause decision --question 'How does the build go on with {file} as frozen? "
            "(suggested: build the code to the frozen test)'")


def correct(root: Path, red: str, file: str, task: str | None, kind: str, reason: str, follows: str | None) -> tuple[int, list[str]]:
    """(exit code, output lines); the checks of design.md in order, the first that applies decides. Code 2 lines are errors."""
    review = review_for(root, red, file)
    task = task or (review or {}).get("task")
    if kind not in KINDS or not reason:
        return 2, ["--correct needs --kind (design, existing or main-moved) and --reason"]
    if kind == "main-moved" and not follows:
        return 2, ["--kind main-moved needs --follows <spec|PR>"]
    if not task:
        return 2, ["--correct needs --task (no task in the review record)"]
    if follows and (bad := corrections.validate_follows(root, follows)):
        return 1, [bad]
    built = corrections.built_spec(root)
    rejected = [e for e in corrections.entries(td.repo_slug(root), built.id)
                if e.get("target") == "test" and e.get("file") == file and e.get("status") == "rejected"]
    if rejected:
        e = rejected[-1]
        return 1, [f"{file}: correction {e['id']} of this file was rejected ({e.get('settle_reason') or 'no reason given'}); "
                   "no second correction is recorded", _escalate(file, e["id"])]
    if review is None or review.get("verdict") != "wrong":
        return 1, [f"{file}: no independent review confirms this test is wrong"]
    old = td.last_accepted(root, red, file)
    raw = (root / file).read_bytes() if (root / file).is_file() else None
    new = raw.decode("utf-8", "replace") if raw is not None else None
    ok, what = td.judge(old, new, file, answer="correction")
    if not ok:
        return 1, [f"{file}: refused — {what}"]
    if old == new:
        return 0, [f"{file}: unchanged — nothing recorded"]
    corrections.record_test(root, red, file, old or "", raw or b"", kind, reason, follows, review.get("finding"), task)
    return 0, [f"{file}: correction recorded ({kind}), pending the person's approval before the merge"]
