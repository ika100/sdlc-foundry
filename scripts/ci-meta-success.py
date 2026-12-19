#!/usr/bin/env python3
"""ci-success of a meta run: the full run of the same commit passed (#1469).

  ci-meta-success.py    reads GH_TOKEN, GITHUB_REPOSITORY, GITHUB_RUN_ID, HEAD_SHA, MARKER_JOB and OWN_JOBS from the environment

A title edit or a label change starts a `ci` run that re-checks only what reads the title, body or labels; every other
job is skipped (the job named MARKER_JOB among them). This script waits for the newest full run of the same workflow on
HEAD_SHA (one not named as a meta run, that ran MARKER_JOB and was not cancelled) to complete, then fails when one of its jobs failed, apart from
the jobs this run re-checks itself (OWN_JOBS: comma-separated name prefixes). It never reports success while that run
is red or unfinished, and never fails only because this run skipped the heavy jobs.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

RED = {"failure", "cancelled", "timed_out", "startup_failure", "action_required"}
POLL = 30            # seconds between two looks at the runs
NO_RUN_GRACE = 600   # seconds to wait for the full run to be listed before failing
META_TITLE = re.compile(r"meta \((edited|labeled|unlabeled)\): ")   # the run-name of a meta run in ci.yml (#1482)


def api(path: str) -> list | dict:
    """`gh api` with every page of a list (the jobs of a run with matrices exceed one page)."""
    out = subprocess.run(["gh", "api", "--paginate", "--slurp", path], capture_output=True, text=True, check=True).stdout
    pages = json.loads(out)
    return pages if isinstance(pages, list) else [pages]


def runs(repo: str, own: str, sha: str) -> list[dict]:
    """The other runs of this run's workflow on `sha` from pull_request events, newest first."""
    wid = api(f"repos/{repo}/actions/runs/{own}")[0]["workflow_id"]
    found = [r for p in api(f"repos/{repo}/actions/workflows/{wid}/runs?head_sha={sha}&event=pull_request&per_page=100")
             for r in p.get("workflow_runs", [])]
    return sorted((r for r in found if str(r["id"]) != str(own)), key=lambda r: r["id"], reverse=True)


def jobs(repo: str, rid: int) -> list[dict]:
    return [j for p in api(f"repos/{repo}/actions/runs/{rid}/jobs?filter=latest&per_page=100") for j in p.get("jobs", [])]


def is_meta(run_jobs: list[dict], marker: str) -> bool:
    """A meta run skipped the marker job; a queued run with no jobs listed yet may be a full run."""
    return any(j["name"] == marker and j.get("conclusion") == "skipped" for j in run_jobs)


def named_meta(run: dict) -> bool:
    """The run's name marks it as a meta run; known from the moment it is queued (#1482: a queued meta run of the
    same commit is never the full run, and waiting on it waits on a run that waits for this one)."""
    return bool(META_TITLE.match(run.get("display_title") or ""))


def full_run(candidates: list[dict], jobs_of, marker: str) -> tuple[dict | None, list[dict]]:
    """The newest full run that was not cancelled, and its jobs; (None, []) when there is none."""
    for r in candidates:
        if r.get("conclusion") == "cancelled" or named_meta(r):
            continue
        rj = jobs_of(r["id"])
        if not is_meta(rj, marker):
            return r, rj
    return None, []


def red_jobs(run_jobs: list[dict], own: list[str]) -> list[str]:
    """The failed jobs of the full run that this run does not re-check itself."""
    return [j["name"] for j in run_jobs
            if j.get("conclusion") in RED and not any(j["name"].startswith(p) for p in own)]


def verdict(candidates: list[dict], jobs_of, marker: str, own: list[str]) -> tuple[str, str]:
    """("wait" | "pass" | "fail" | "none", message) for one look at the runs."""
    run, rj = full_run(candidates, jobs_of, marker)
    if run is None:
        return "none", "no full run of this commit (opened/synchronize/reopened) that was not cancelled"
    if run.get("status") != "completed":
        return "wait", f"full run {run['id']} is {run.get('status')}"
    red = red_jobs(rj, own)
    if red:
        return "fail", f"full run {run['id']} failed: " + ", ".join(red)
    return "pass", f"full run {run['id']} passed"


def main() -> int:
    repo, own, sha = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"], os.environ["HEAD_SHA"]
    marker = os.environ.get("MARKER_JOB", "detect what changed")
    own_jobs = [p.strip() for p in os.environ.get("OWN_JOBS", "").split(",") if p.strip()]
    start, said = time.monotonic(), ""
    while True:
        state, msg = verdict(runs(repo, own, sha), lambda rid: jobs(repo, rid), marker, own_jobs)
        if msg != said:
            print(msg, flush=True)
            said = msg
        if state == "pass":
            return 0
        if state == "fail" or (state == "none" and time.monotonic() - start > NO_RUN_GRACE):
            print(f"ERROR: {msg}", file=sys.stderr)
            return 1
        time.sleep(POLL)


if __name__ == "__main__":
    sys.exit(main())
