"""#1513: `cplat component ship land` never merges a branch that takes the last test from a criterion of a built spec.

  lost(repo, base="origin/main") -> list[str]   "<spec id>: AC-…, AC-…" per built spec whose criteria a test on `base` names
                                                 and no test of the worktree names any more

A frozen acceptance test belongs to the spec it names. A later spec's session that retags it (journey 50: the tests of spec 001
retagged to a guard criterion of spec 002) passes the test-diff of its own spec, whose red commit already holds the retag, and
the warn-only spec check; the merge then leaves the built spec untraced on main. Only the person accepts that.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import spec as specmod

BUILT = {"building", "done"}
AC_ID = re.compile(r"AC-\d{3,}\.\d+")


def _named_on(repo: Path, base: str, globs: list[str]) -> set[str]:
    """Every criterion id a test file on `base` names; empty when git cannot tell (no base: nothing is called lost)."""
    res = subprocess.run(["git", "grep", "-I", "-h", "-o", "-E", r"AC-[0-9]{3,}\.[0-9]+", base, "--",
                          *(f":(glob){g}" for g in globs)], cwd=repo, capture_output=True, text=True, check=False)
    return set(AC_ID.findall(res.stdout)) if res.returncode == 0 else set()


def _merge_base(repo: Path, base: str) -> str:
    """The commit where the branch started; `base` itself when git cannot tell (#1843: tests main gained later are not lost)."""
    res = subprocess.run(["git", "merge-base", base, "HEAD"], cwd=repo, capture_output=True, text=True, check=False)
    out = res.stdout.strip()
    return out if res.returncode == 0 and out else base


def lost(repo: Path, base: str = "origin/main") -> list[str]:
    repo = Path(repo)
    base = _merge_base(repo, base)
    if not specmod.specs_dir(repo).is_dir():
        return []
    shape = specmod.repo_shape(repo)
    out: list[str] = []
    named: dict[tuple[str, ...], set[str]] = {}
    for s in specmod.all_specs(repo):
        own = specmod.spec_shape(s, shape)
        if s.status not in BUILT or own == "system":
            continue
        globs = specmod.repo_test_globs(repo, own)
        missing = [ac for ac, files in specmod.trace(repo, s, globs).items() if not files]
        if not missing:
            continue
        key = tuple(globs)
        if key not in named:
            named[key] = _named_on(repo, base, globs)
        gone = [ac for ac in missing if ac in named[key]]
        if gone:
            out.append(f"{s.id}: {', '.join(gone)}")
    return out


def reason(found: list[str]) -> str:
    return ("the branch takes the last test from criteria of built specs (" + "; ".join(found) + "); only the person accepts "
            "that: put the criterion ids back on their tests, or the person amends the spec")


def question(found: list[str]) -> str:
    return ("Only the person can accept that " + "; ".join(found) + " lose their last test: put the criterion ids back on "
            "their tests, or amend the spec in your own session?")
