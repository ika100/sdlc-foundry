"""`cplat system plan publish` — /system:plan's hand-off: the plan PR, merged on green CI.

  cplat system plan publish <spec> [--no-merge] [--timeout S] [--repo DIR]

Run in the gitops-app repo on `docs/spec-<id>` with the plan committed. Pushes the branch, opens (or reuses) the plan PR
and, unless `--no-merge`, waits for its checks and merges it on green (`cplat pr wait --merge`), then switches to an
up-to-date main, so that the next `/system:ship` starts without waiting on the plan PR. `--no-merge` leaves the PR for a
person's review; `cplat system ship publish` merges it later once it is green.
Exit 0: merged (or opened with --no-merge); 1: a red check or a refused merge (the PR stays open).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import appship
import appship_state as state
import pr as prmod
import ship
import spec as specmod
from core import PlatformError, run

DEFAULT_TIMEOUT = 3600
INTERVAL = 20


def git(repo: Path, *args: str) -> str:   # tests replace this
    return run(["git", *args], cwd=repo).stdout.strip()


def publish(repo: Path, ref: str, merge: bool, timeout: float) -> tuple[bool, list[str]]:
    sp = specmod.find(repo, ref)
    sid = sp.id
    branch = f"docs/spec-{sid}"
    current = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if current != branch:
        raise PlatformError(f"on branch {current or '?'}, not the plan's branch {branch}", hint=f"git switch {branch}")
    if not state.plan_path(repo, sid).is_file():
        raise PlatformError(f"docs/plan/{sid}.md does not exist", hint=f"/system:plan {sid}")
    if git(repo, "status", "--porcelain", "--", f"docs/plan/{sid}.md", f"docs/specs/{sid}"):
        raise PlatformError(f"the plan of {sid} has uncommitted changes", hint=f"commit docs/plan/{sid}.md first")
    git(repo, "push", "-q", "-u", "origin", branch)
    repos = state.plan_repos(repo, sid)
    body = (f"## Summary\n\nThe system spec and plan of {sid}: {len(sp.active_acs())} acceptance criteria across "
            f"{len(repos)} repos ({', '.join(r['id'] for r in repos)}), published by `/system:plan`.\n")
    url = appship.open_pr(repo, branch, f"docs(spec): {sid} — system spec and plan", body, spec=sid)
    if not merge:
        return True, [f"plan PR: {url}", "not merged (--no-merge): merge it after review, or `/system:ship` merges it once green"]
    ok, lines = prmod.wait(repo, url, True, timeout, INTERVAL, ship.QUEUE_TIMEOUT)
    if ok:
        git(repo, "switch", "-q", "main")
        git(repo, "pull", "-q", "--ff-only", "origin", "main")
    return ok, [f"plan PR: {url}", *lines]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat system plan", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("publish")
    p.add_argument("spec")
    p.add_argument("--no-merge", action="store_true", help="open the PR for a person's review; do not merge it")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    ns = ap.parse_args(argv)
    ok, lines = publish(Path(ns.repo).resolve(), ns.spec, not ns.no_merge, ns.timeout)
    print("\n".join(lines))
    return 0 if ok else 1
