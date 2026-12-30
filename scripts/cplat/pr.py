"""`pr wait`: wait for any pull request's CI and optionally merge it on green (spec 079).

  cplat pr wait <number|url> [-R owner/repo] [--merge] [--timeout S]

The same watch as `cplat ship land` (spec 072): one line per concluded check, the first red check ends the wait, a
stale or stuck run is rerun once, and a job that failed on a transient error (a download, a registry, the network)
is rerun once before it counts. Per workflow and head commit only the newest run that was not cancelled counts; a
cancelled run that no other run of its workflow replaces is rerun once (#510). A PR that conflicts with its base is never green: GitHub runs no CI on it (#221). Every rerun is asked of the run's budget first (spec 102): a refusal ends the wait red with
`budget exhausted: reruns`. Exit 0: green (and merged with --merge); 1: red, with the failure summary of each red check and its saved log path (spec 108; the tails with summaries off).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import sys
from collections.abc import Callable
from pathlib import Path

import core
import dispatch_policy
import land_merge
import merge_lock
import milestones
import pr_open
import runs
import ship
import waits
import datetime as dt
from core import PlatformError, run


def url_of(pr: str, slug: str | None, repo: Path | None = None) -> str:
    if pr.startswith("https://"):
        return pr
    if slug:
        return f"{core.web_url(slug, repo)}/pull/{pr.lstrip('#')}"    # the host of origin, else GH_HOST (#1358)
    return pr.lstrip("#")


class Closed(PlatformError):
    """The PR was closed without merging."""


MergeFailed = land_merge.MergeFailed   # every check passed but `gh pr merge` refused (spec 171)


def _error_message(e: BaseException) -> str:
    """The first non-empty line of the error text (cut to 200), else the class name; `interrupted` for Ctrl-C."""
    if isinstance(e, KeyboardInterrupt):
        return "interrupted"
    line = next((ln.strip() for ln in str(e).splitlines() if ln.strip()), "")
    return line[:200] or type(e).__name__


def _failure_section(e: BaseException) -> dict:
    """Spec 087 (AC-087.24): why the wait ended with an exception."""
    if isinstance(e, ship.ChecksPending):
        return {"result": "timeout", "checks": sorted(set(e.checks))}
    for cls, result in ((ship.NoChecks, "no-checks"), (Closed, "closed"), (MergeFailed, "merge-failed")):
        if isinstance(e, cls):
            return {"result": result}
    return {"result": "error", "message": _error_message(e)}


def wait(repo: Path, pr: str, merge: bool, timeout: float, interval: float, queue_timeout: float,
         slug: str | None = None, mode: land_merge.Mode = land_merge.CATCH_UP,
         before_merge: Callable[[], tuple[bool, list[str]]] | None = None) -> tuple[bool, list[str]]:
    """Spec 087: counts toward the repo's unfinished ship run, else records its own `pr-wait` run with a `pr_wait`
    section saying why the wait ended."""
    rid = runs.attach_point(repo)
    own = None if rid else runs.start("pr-wait", repo=slug or runs.repo_slug(repo))
    try:
        with core.network_patience(timeout):    # #1077: a lost network is waited out up to the wait's own timeout
            ok, lines, section = _wait(repo, pr, merge, timeout, interval, queue_timeout, rid or own, mode, before_merge)
    except BaseException as e:
        if own:
            runs.finish(own, "failed", fields={"pr_wait": _failure_section(e)})
        raise
    if own:
        runs.finish(own, "done" if ok else "failed", fields={"pr_wait": section})
    if merge and ok:    # spec 158: merged now or found merged; a plain wait posts nothing
        lines = [*lines, *milestones.pr_merged(repo, url_of(pr, slug, repo))]
    return ok, lines


def _wait(repo: Path, pr: str, merge: bool, timeout: float, interval: float, queue_timeout: float,
          run_id: str | None, mode: land_merge.Mode = land_merge.CATCH_UP,
          before_merge: Callable[[], tuple[bool, list[str]]] | None = None) -> tuple[bool, list[str], dict]:
    view = json.loads(ship.gh(["pr", "view", pr, "--json", "state,url,number,baseRefName,createdAt"], cwd=repo) or "{}")
    url = view.get("url") or pr
    if view.get("state") == "MERGED":
        return True, [f"{url} is already merged", *(land_merge.cleanup(repo, url, run, local=mode.local) if merge else [])], {"result": "merged"}
    if view.get("state") == "CLOSED":
        raise Closed(f"{url} was closed without merging")
    if merge and (sha := land_merge.landed(repo, url, view)):    # #1184: GitHub landed it while reporting a failure
        base = view.get("baseRefName") or "main"
        return True, [f"{url} already landed on {base} as {sha[:7]} although GitHub still shows it open: not merging it again",
                      f"check the pull request on GitHub; it should turn merged (else close it, its change is on {base})"], \
            {"result": "merged"}
    slug, who = merge_lock.slug_of(repo, url), merge_lock.who_of(url)
    whole = merge and "e2e" in dispatch_policy.serialize(repo)   # spec 167: with e2e the lock covers the whole land phase
    with land_merge.lock(repo, url, slug, who, timeout, min(interval, 5), mode) if whole else contextlib.nullcontext() as hold:
        return _watch(repo, url, merge, timeout, interval, queue_timeout, run_id, (slug, who, whole), mode, hold, before_merge)


def never_started(failed: list[dict]) -> bool:
    """#1084: every red check carries a `startedAt` that gh prints as 0001-01-01, so none of them ran."""
    def unstarted(c: dict) -> bool:
        try:
            return dt.datetime.fromisoformat(str(c["startedAt"]).replace("Z", "+00:00")).year < 2000
        except (KeyError, ValueError):
            return False
    return bool(failed) and all(unstarted(c) for c in failed)


def _red(repo: Path, url: str, watch: ship.CheckWatch, cs: list[dict], failed: list[dict], run_id: str | None) -> tuple[bool, list[str], dict]:
    names = sorted({c["name"] for c in failed})
    if watch.refused:      # spec 102: the budget refused a rerun; a ship run is escalated
        lines = ship.red(repo, url, cs, failed)
        section = {"result": "budget-refused", "checks": names}
        st = ship.load_state(repo) if run_id and runs.attach_point(repo) == run_id else None
        if st:
            return False, ship.refused(repo, st, watch.refused, lines), section
        return False, [watch.refused, *lines], section
    if never_started(failed):    # #1084: a blocked Actions run (billing, spending limit) fails every check without running it
        return False, [f"NOT RUN: {len(failed)} of {len(cs)} check(s) never started on {url}: {', '.join(names)}",
                       "GitHub Actions did not run them (a billing or spending-limit block, not a failure of the change); "
                       "nothing stops a manual merge, so run the CI gates locally as the merge gate: devbox run ci"], \
            {"result": "not-started", "checks": names}
    return False, ship.red(repo, url, cs, failed), {"result": "red", "checks": names}


def _watch(repo: Path, url: str, merge: bool, timeout: float, interval: float, queue_timeout: float, run_id: str | None,
           lock: tuple[str, str, bool], mode: land_merge.Mode = land_merge.CATCH_UP,
           hold: merge_lock.Hold | None = None,
           before_merge: Callable[[], tuple[bool, list[str]]] | None = None) -> tuple[bool, list[str], dict]:
    watch =ship.CheckWatch(repo, url, queue_timeout, run_id)
    rounds = land_merge.Rounds()
    try:
        if merge:    # only a land regenerates a conflict in a generated file; a plain wait leaves the branch alone
            status, cs, failed, lines = land_merge.wait_green(repo, url, watch, timeout, interval, rounds, run, mode=mode)
        else:
            (status, cs, failed), lines = ship.wait_checks(watch, timeout, interval), []
        if status == "red":
            return _red(repo, url, watch, cs, failed, run_id)
        lines.append(f"GREEN: all {len(cs)} check(s) passed on {url}")
        if merge:
            slug, who, whole = lock
            with contextlib.nullcontext(hold) if whole else land_merge.lock(repo, url, slug, who, timeout, min(interval, 5), mode) as hold:
                try:
                    settled = land_merge.settle(repo, url, watch, timeout, interval, rounds, run, before_merge=before_merge,
                                             mode=mode, hold=hold)
                finally:
                    land_merge.record_land(repo, url, watch, hold, mode)
            lines += settled.lines
            if settled.status == "red" and not settled.failed:    # before_merge refused: its lines say why
                return False, lines, {"result": "refused"}
            if settled.status == "red":
                return _red(repo, url, watch, settled.cs, settled.failed, run_id)
    except land_merge.Unresolvable as e:
        raise land_merge.Unresolvable(str(e), hint="a conflict with main is a human decision") from e
    except land_merge.AlreadyMerged as e:    # #1488: merged on GitHub while its checks ran
        return True, [f"{url} is already merged", *land_merge.cleanup(repo, url, run)], {"result": "merged"}
    return True, lines, {"result": "merged" if merge else "green"}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat pr", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("wait")
    p.add_argument("pr", help="PR number or URL")
    p.add_argument("-R", "--repo-slug", dest="slug", help="owner/repo when the PR is not in the current repo")
    p.add_argument("--merge", action="store_true", help="squash-merge (and delete the branch) when every check passed")
    p.add_argument("--timeout", type=float, default=3600)
    p.add_argument("--interval", type=float, default=20)
    p.add_argument("--queue-timeout", type=float, default=ship.QUEUE_TIMEOUT)
    p.add_argument("--repo", default=".")
    o = sub.add_parser("open", help="commit -s, push and open the PR in one step (spec 100)")
    o.add_argument("--title", required=True)
    o.add_argument("--body-file", default=core.PR_BODY)
    o.add_argument("--message")
    o.add_argument("--base", default="main")
    o.add_argument("--issues", default="")
    o.add_argument("--spec")
    o.add_argument("--no-pr", action="store_true")
    o.add_argument("--no-spec", action="store_true", help="platform repo: label the PR no-spec")
    o.add_argument("--docs-none", metavar="REASON", help="platform repo: state why no reader page changes (adds `Docs: none, REASON`)")
    o.add_argument("--json", action="store_true")
    o.add_argument("--repo", default=".")
    ns = ap.parse_args(argv)
    if ns.cmd == "open":
        return _open(ns)
    command = f"cplat pr wait {ns.pr}{' --merge' if ns.merge else ''}"
    with waits.running(command, Path.cwd()):
        ok, lines = wait(Path(ns.repo).resolve(), url_of(ns.pr, ns.slug, Path(ns.repo).resolve()), ns.merge, ns.timeout, ns.interval, ns.queue_timeout, ns.slug, mode=land_merge.CATCH_UP)
    print("\n".join(lines))
    return 0 if ok else 1


def _open(ns: argparse.Namespace) -> int:
    opts = pr_open.Opts(ns.title, ns.body_file, ns.message, ns.base, ns.issues, ns.spec, ns.no_pr, ns.no_spec, ns.docs_none)
    try:
        res = pr_open.open_pr(Path(ns.repo).resolve(), opts)
    except pr_open.Refused as e:
        print(f"ERROR: {e}", file=sys.stderr)
        if e.hint:
            print(f"  fix: {e.hint}", file=sys.stderr)
        return 2
    print(json.dumps(res.as_json()) if ns.json else "\n".join(res.lines()))
    return res.exit
