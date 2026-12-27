"""`cplat system ship` — /system:ship: ship a whole product spec across the repos of its plan (spec 097, ADR-042).

Run in the system repo (`--repo DIR`, default `.`). State: <git dir>/cplat-app-ship.json (never committed).

  cplat system ship start <spec> [--max N] [--context C] [--budget KEY=VALUE] [--until repos] [--no-preflight]
                                                           refuse or begin/resume; prints phase, repo table and the next step
                                                           (--until repos: stop done after the repos, before land; no cluster;
                                                           #1371: first every repo's secrets, clone trust and package token)
  cplat system ship status [--json]                        the state and what the scheduler does next
  cplat system ship phase <plan|publish|repos|complete|done>
  cplat system ship publish [--timeout S]                  spec and plan on main: PR merged on green checks (nothing to do when they are)
  cplat system ship next [--json]                          which repos start, run, wait, escalated; the action
  cplat system ship repo start <id> [--gitops-pr URL]...   mark running; prints the clone path (the entry: its worktree on compose/<spec>);
                                                           a component repo gets its spec from the plan and its own headless
                                                           `/component:ship` session (spec 155)
  cplat system ship repo result <id>                       read the clone's finished ship, evaluate the gate (exit 1: escalated)
  cplat system ship repo escalate <id> <reason> --cause C  a repo that escalated before its ship existed (open questions)
  cplat system ship repo resume <id> --answer TEXT [--gitops-pr URL]...  spec 186: the escalated repo's ship again in its own session, with your answer
  cplat system ship repo hold <id>                         spec 186: keep the escalated repo for the user; the run escalates once nothing runs
  cplat system ship entry apply <id>                    the plan's gitops operations in the entry worktree, a commit each, validate
  cplat system ship entry pr <id> --title T [--body-file F]  push the entry's branch and open (or reuse) its PR
                                                           (no file: a body from the plan's gitops operations)
  cplat system ship entry land <id> [--timeout S]          wait for all checks, merge through the merge slot
  cplat system ship land [--timeout S] [--wait-timeout S]  spec 144: merge the one dev PR, open the completion PR (spec 244),
                                                           Argo CD once, every dev smoke,
                                                           staging in one PR (exit 2: Argo CD timeout, run it again)
  cplat system ship complete [--timeout S]                 spec done + plan completed: merges the completion PR (opened
                                                           during land's dev wait) on green; prints the report
  cplat system ship escalate <reason> --cause C            end the run escalated
  cplat system ship finish                                 archive the state (an unrecorded run is recorded abandoned)
  cplat system ship drive                                  spec 216: start the detached driver (publish, repos, land, complete, finish
                                                           without a model); CPLAT_SYSTEM_DRIVER=0 leaves the loop to the session
  cplat system ship drive --loop                           (hidden) the driver process itself
  cplat system ship wait [--timeout T]                     spec 216: a line per driver step, then one result (DONE, ENTRY, WAIT,
                                                           ESCALATED, STOPPED, ENDED, TIMEOUT); exit 0, 1 or 2
  cplat system ship gate                                   Stop hook (reads the hook's JSON on stdin)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import appship_merge
import appship_report
import appship_sched
import appship_state as state
import budget
import core
import pr_rules
import pr_summary
import runs
import ship
import spec as specmod
from core import PlatformError, run
from uvscript import script_cmd

DEFAULT_TIMEOUT = 3600
INTERVAL = 20


def git(repo: Path, *args: str, check: bool = True) -> str:
    return run(["git", *args], cwd=repo, check=check).stdout.strip()


def say(lines: list[str]) -> None:
    print("\n".join(lines))


def show(st: dict) -> None:
    lines = state.describe(st).splitlines()
    say([*lines[:-1], *appship_report.state_table(st), lines[-1]])


# ---------------- system repo PRs ----------------

def open_pr(repo: Path, branch: str, title: str, body: str, *, spec: str) -> str:
    title = pr_rules.fit(title)
    existing = json.loads(ship.gh(["pr", "list", "--head", branch, "--state", "open", "--json", "number,url"], cwd=repo) or "[]")
    if existing:
        return existing[0]["url"]
    body, note = pr_summary.add(repo, body, title=title, spec=spec, base="origin/main")
    if note:
        print(note)
    out = ship.gh(["pr", "create", "--base", "main", "--head", branch, "--title", title, "--body", body], cwd=repo)
    return out.strip().splitlines()[-1]


def red_reason(what: str, pr: str, lines: list[str]) -> str:
    m = re.search(r"failed on \S+: (.*)$", lines[0]) if lines else None
    return f"{what} {pr} is red: {m.group(1) if m else (lines[0] if lines else 'checks failed')}"


def _switch(repo: Path, branch: str) -> None:
    have = run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], cwd=repo, check=False).returncode == 0
    git(repo, "switch", "-q", branch) if have else git(repo, "switch", "-q", "-c", branch)


def _land_main(repo: Path) -> None:
    git(repo, "switch", "-q", "main")
    git(repo, "pull", "-q", "--ff-only", "origin", "main")


def _guard_clean(repo: Path, allowed: list[str]) -> None:
    other = [ln[3:] for ln in run(["git", "status", "--porcelain"], cwd=repo).stdout.splitlines()
             if not any(ln[3:].strip('"').startswith(a) for a in allowed)]
    if other:
        raise PlatformError("the working tree holds other changes: " + ", ".join(other[:5]),
                            hint="commit or stash them first; the run only publishes the product spec and plan")


def publish(repo: Path, timeout: float) -> tuple[bool, list[str]]:
    st = state.require_state(repo)
    sid = st["spec"]
    paths = [f"docs/specs/{sid}", f"docs/plan/{sid}.md"]
    git(repo, "fetch", "-q", "origin")
    on_main = all(run(["git", "cat-file", "-e", f"origin/main:{p}"], cwd=repo, check=False).returncode == 0
                  for p in (f"docs/specs/{sid}/spec.md", paths[1]))
    same = run(["git", "diff", "--quiet", "origin/main", "--", *paths], cwd=repo, check=False).returncode == 0 \
        and not git(repo, "status", "--porcelain", "--", *paths)
    if on_main and same:
        state.set_phase(repo, "repos")
        return True, ["spec and plan are on main"]
    _guard_clean(repo, paths)
    branch = f"docs/spec-{sid}"
    _switch(repo, branch)
    git(repo, "add", "--", *paths)
    if run(["git", "diff", "--cached", "--quiet"], cwd=repo, check=False).returncode != 0:
        git(repo, *core.git_identity(repo), "commit", "-q", "-s", "-m", pr_rules.fit(f"docs(spec): {sid} — product spec and plan"))
    git(repo, "push", "-q", "-u", "origin", branch)
    acs = len(specmod.find(repo, sid).active_acs())
    repos = ", ".join(r["id"] for r in state.plan_repos(repo, sid))
    pr = open_pr(repo, branch, f"docs(spec): {sid} — product spec and plan",
                 f"## Summary\n\nThe product spec and plan of {sid} ({acs} acceptance criteria), published by `/system:ship` before "
                 f"any repo starts.\n\nRepos: {repos}\n", spec=sid)
    ok, lines = appship_merge.land(repo, pr, "publish", timeout, INTERVAL)
    if not ok:
        reason = red_reason("spec/plan PR", pr, lines)
        state.escalate(repo, reason, "code")
        return False, [reason, *lines]
    _land_main(repo)
    state.set_phase(repo, "repos")
    return True, [f"spec and plan merged: {pr}", *lines]


# ---------------- the gitops entry ----------------

def entry_ops(op: dict) -> list[str] | None:
    """One `gitops:` operation of the plan as the cplat command that applies it (ship-entry.md); None for an unknown one."""
    if "resource" in op:
        return ["resource", "add", str(op["resource"]), *(["--type", str(op["type"])] if op.get("type") else [])]
    if "uses" in op and "component" in op:
        return ["component", "set", str(op["component"]), "--uses", str(op["uses"])]
    if "replicas" in op and "component" in op:
        inst = ["--instance", str(op["instance"])] if op.get("instance") else []
        return ["component", "set", str(op["component"]), *inst, "--replicas", str(op["replicas"])]
    if isinstance(op.get("resources"), dict) and "component" in op:
        flat = [f"{sect}.{k}={v}" for sect, vals in op["resources"].items() for k, v in (vals or {}).items()]
        return ["component", "set", str(op["component"]), *[a for f in flat for a in ("--resources", f)]]
    if "expose" in op:
        return ["component", "set", str(op["expose"]), "--expose", *([str(op["host"])] if op.get("host") else [])]
    if isinstance(op.get("env"), dict) and "component" in op:
        return ["component", "set", str(op["component"]), *[a for k, v in op["env"].items() for a in ("--env", f"{k}={v}")]]
    return None


def entry_apply(repo: Path, repo_id: str) -> list[str]:
    """Apply the plan's `gitops:` operations in the entry's worktree, one commit each, and validate it. cplat does this so the
    session never runs git in a worktree inside the git dir (a headless session may not). An operation that changes
    nothing (already applied on a resume) gets no commit."""
    st = state.require_state(repo)
    wt = Path((st["repos"].get(repo_id) or {}).get("clone") or "")
    if not wt.is_dir():
        raise PlatformError(f"{repo_id} has no worktree yet", hint=f"cplat system ship repo start {repo_id}")
    entry = next((r for r in state.plan_repos(repo, st["spec"]) if r["id"] == repo_id), {})
    cplat = [sys.executable, str(Path(__file__).with_name("cplat.py"))]
    lines: list[str] = []
    operators: list[str] = []
    for op in entry.get("gitops") or []:
        args = entry_ops(op)
        if args is None:
            raise PlatformError(f"unknown gitops operation in the plan: {json.dumps(op)}", hint="ship-entry.md lists the operations")
        res = run([*cplat, *args, "--repo-dir", str(wt)], cwd=wt, check=False)
        if res.returncode != 0:
            raise PlatformError(f"`cplat {' '.join(args)}` failed: {(res.stderr or res.stdout).strip().splitlines()[-1:]}")
        operators += [ln for ln in (res.stdout or "").splitlines() if ln.startswith("operator ") and ln not in operators]
        git(wt, "add", "-A")
        if run(["git", "diff", "--cached", "--quiet"], cwd=wt, check=False).returncode == 0:
            lines.append(f"unchanged: cplat {' '.join(args)}")
            continue
        git(wt, *core.git_identity(wt), "commit", "-q", "-s", "-m", pr_rules.fit(f"feat(compose): {st['spec']} — {' '.join(args[:3])}"))
        lines.append(f"applied: cplat {' '.join(args)}")
    res = run(["devbox", "run", "validate"], cwd=wt, check=False, timeout=900)
    if res.returncode != 0:
        tail = (res.stdout + res.stderr).strip().splitlines()[-5:]
        raise PlatformError("`devbox run validate` is red in the entry worktree: " + " / ".join(tail))
    return [*lines, *operators, *cluster_steps(operators), "validate: green",
            f"next: cplat system ship entry pr {repo_id} --title 'feat(compose): {st['spec']} — <summary>'"]


def cluster_steps(operators: list[str]) -> list[str]:
    """What the pull requests named in the lines about missing operators ask for before the ship lands dev (#1744)."""
    prs = sorted({(m[1], m[2]) for ln in operators for m in re.finditer(r"https://github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)", ln)})
    return [f"before the ship lands dev: `cplat pr wait {n} -R {slug} --merge`, then `cplat cluster wait` in {slug}; open no second PR for it"
            for slug, n in prs]


def entry_body(repo: Path, st: dict, repo_id: str, wt: Path) -> str:
    """The entry PR's body when no file is given: the plan's gitops operations and the commits (a headless session may
    not write a file outside the worktree, and the worktree lives in the git dir)."""
    entry = next((r for r in state.plan_repos(repo, st["spec"]) if r["id"] == repo_id), {})
    ops = "\n".join(f"- `{json.dumps(op, sort_keys=True)}`" for op in entry.get("gitops") or []) or "- (none listed in the plan)"
    log = git(wt, "log", "--format=- %s", "origin/main..HEAD")
    return (f"## Summary\n\nThe gitops part of system spec {st['spec']} (`/system:ship`).\n\n## Operations of the plan\n\n{ops}\n\n"
            f"## Commits\n\n{log}\n")


def entry_pr(repo: Path, repo_id: str, title: str, body_file: Path | None) -> str:
    st = state.require_state(repo)
    wt = Path((st["repos"].get(repo_id) or {}).get("clone") or "")
    if not wt.is_dir():
        raise PlatformError(f"{repo_id} has no worktree yet", hint=f"cplat system ship repo start {repo_id}")
    if body_file is not None and not body_file.is_file():
        raise PlatformError(f"{body_file} does not exist", hint="write the PR body first, or leave out --body-file")
    title = ship.caller_title(title)
    git(wt, "fetch", "-q", "origin")
    if int(git(wt, "rev-list", "--count", "origin/main..HEAD") or 0) == 0:
        raise PlatformError("the entry branch has no commit ahead of origin/main", hint="commit the entry's changes in the worktree first")
    branch = git(wt, "branch", "--show-current")
    git(wt, "push", "-q", "-u", "origin", branch)
    existing = json.loads(ship.gh(["pr", "list", "--head", branch, "--state", "open", "--json", "number,url"], cwd=wt) or "[]")
    if existing:
        pr = existing[0]["url"]
    else:
        text = body_file.read_text() if body_file is not None else entry_body(repo, st, repo_id, wt)
        text, note = pr_summary.add(wt, text, title=title, spec=st["spec"], base="origin/main")
        if note:
            print(note)
        body = ["--body", text]
        pr = ship.gh(["pr", "create", "--base", "main", "--head", branch, "--title", title, *body], cwd=wt).strip().splitlines()[-1]
    state.update(repo, lambda s: s["repos"][repo_id].__setitem__("pr", pr))
    return pr


def entry_land(repo: Path, repo_id: str, timeout: float) -> tuple[bool, list[str]]:
    st = state.require_state(repo)
    cur = st["repos"].get(repo_id) or {}
    pr = cur.get("pr")
    if not pr:
        raise PlatformError(f"{repo_id} has no PR", hint=f"cplat system ship entry pr {repo_id} --title T --body-file F")
    if st.get("joint"):
        return _entry_green(repo, st, repo_id, pr, timeout)
    stop = operator_gate(repo, Path(cur.get("clone") or ""))
    if stop:
        appship_sched.escalate_repo(repo, repo_id, stop, "environment")
        return False, [stop]
    ok, lines = appship_merge.land(repo, pr, repo_id, timeout, INTERVAL)
    if not ok:
        appship_sched.escalate_repo(repo, repo_id, red_reason("gitops entry PR", pr, lines), "code")
        return False, lines
    wt = Path(cur.get("clone") or "")
    if wt.is_dir():
        run(["git", "worktree", "remove", "--force", str(wt)], cwd=repo, check=False)
    _land_main(repo)

    def change(s: dict) -> None:
        s["repos"][repo_id].update(state="passed", gate="entry", fix_rounds=0)
    state.update(repo, change)
    return True, lines


def _entry_green(repo: Path, st: dict, repo_id: str, pr: str, timeout: float) -> tuple[bool, list[str]]:
    """Spec 144 (decision 4): in a joint run the entry PR is the dev PR: green checks pass the entry, nothing is merged."""
    view = json.loads(ship.gh(["pr", "view", pr, "--json", "state,isDraft"], cwd=repo) or "{}")
    if view.get("isDraft"):
        ship.gh(["pr", "ready", pr], cwd=repo, check=False)
    status, cs, failed = ship.wait_checks(ship.CheckWatch(repo, pr, ship.QUEUE_TIMEOUT, st.get("run_id")), timeout, INTERVAL)
    if status == "red":
        lines = ship.red(repo, pr, cs, failed)
        appship_sched.escalate_repo(repo, repo_id, red_reason("gitops entry PR", pr, lines), "code")
        return False, lines

    def change(s: dict) -> None:
        s["repos"][repo_id].update(state="passed", gate="entry", fix_rounds=0)
        s["joint_pr"] = pr
    state.update(repo, change)
    return True, [f"gitops entry PR {pr} is green; it stays open and lands dev with the builds of the components "
                  "(`cplat system ship land`, spec 144)"]


def operator_gate(repo: Path, tree: Path | None = None) -> str | None:
    """Spec 247 (AC-247.4, replaces AC-142.2): /system:ship applies no operator. Before the gitops PR is merged, compare what the system
    needs in dev with what the cluster repo that lists it provides. Returns the line the run stops with, or None when nothing is missing
    or nothing can be known (no GitHub, no cluster repo lists the system). `tree` is the checkout that holds the PR's render."""
    import clusterops
    tree = tree if tree is not None and tree.is_dir() else repo
    gaps: dict[str, list[str]] = {}
    try:
        slug = clusterops.repo_slug(repo)
        clusters = clusterops.listing(slug.split("/", 1)[0], slug) if core.has_gh() else []
        if not clusters:
            return None
        have: set[str] = set()
        for c in clusters:
            with clusterops.Target(c).work() as cdir:
                have |= clusterops.provided(cdir, slug).get("dev", set())
        for system in clusterops.systems_of(tree):
            gap = clusterops.needs(tree, system, "metrics-server" in have).get("dev", set()) - have
            if gap:
                gaps[system] = sorted(gap)
    except PlatformError:
        return None
    if not gaps:
        return None
    ops = sorted({o for g in gaps.values() for o in g})
    pr = next((u for name in gaps if (u := clusterops.Target(clusters[0]).open_url(clusterops.operator_branch(name)))), None)
    return (f"stopped before deploying: {clusters[0]} does not provide {', '.join(ops)} for dev; "
            + (f"merge {pr}" if pr else "run the system command again to open the cluster PR"))


# ---------------- complete ----------------

def complete(repo: Path, timeout: float) -> tuple[bool, list[str]]:
    st = state.require_state(repo)
    sid = st["spec"]
    open_ = [i for i, r in st["repos"].items() if r.get("state") not in state.PASSED]
    if open_:
        raise PlatformError("repos not past their gate: " + ", ".join(open_), hint="cplat system ship next --json")
    if st.get("until") == "repos":                 # spec 156 (AC-156.3): nothing landed, so the spec is not done
        state.set_phase(repo, "done")
        return True, [f"product ship {sid}: stopped after the repos (--until repos); nothing landed, the spec stays "
                      f"'{specmod.find(repo, sid).status}'", *appship_report.state_table(state.require_state(repo))]
    import appship_joint
    if appship_joint.needs_land(st):
        raise PlatformError(f"the dev PR {st['joint_pr']} has not landed yet", hint="cplat system ship land")
    plan_stale = _plan_older_than_spec(repo, sid)   # before the done commit lands on main
    import appship_done
    ok, lines = appship_done.merge(repo, timeout)
    if not ok:
        return False, lines
    _land_main(repo)
    sp = specmod.find(repo, sid)
    steps = state.plan_meta(repo, sid).get("human_steps") or []
    state.set_phase(repo, "done")
    st = state.require_state(repo)
    runs.set_section(st.get("run_id"), "decisions", appship_report.decision_count(st))   # spec 141 (AC-141.3)
    return True, appship_report.final_report(st, str(sp.meta.get("title") or sid), steps, plan_stale)


def _plan_older_than_spec(repo: Path, sid: str) -> bool:
    """#1370: the spec was committed after the plan (an amendment mid-run), so the plan's human steps may be out of date."""
    def last(path: str) -> int:
        out = run(["git", "log", "-1", "--format=%ct", "--", path], cwd=repo, check=False).stdout.strip()
        return int(out) if out.isdigit() else 0
    plan = last(f"docs/plan/{sid}.md")
    return bool(plan) and last(f"docs/specs/{sid}/spec.md") > plan


# ---------------- CLI ----------------

def show_next(action: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(action, indent=2))
        return
    ans = action.get("answer")
    answer_lines = []
    if ans:
        answer_lines = [f"answer {ans['id']} (cause {ans['cause']}): {ans['reason']}"] + [
            f"  question: {q['text']}" + (f" ({appship_sched.suggestion_note(q)})" if q.get("suggested") or q.get("contract_change") else "")
            for q in ans["questions"]] + [f"  do: {ans['do']}"]
    say([f"action: {action['action']}"] + answer_lines + [f"start {s['id']} ({s['shape']}) in {s['clone']}" for s in action["start"]]
        + [f"running {i}" for i in action["running"]] + [f"blocked {b['id']} (waits for {', '.join(b['waits_for'])})"
                                                           for b in action["blocked"]]
        + [f"escalated {i}" for i in action["escalated"]] + [f"held {i}" for i in action.get("held") or []])


def _next_wait(repo: Path, ns: argparse.Namespace) -> int:
    """`next --wait` (spec 143): counts toward the system ship run."""
    import shipwait
    import waits

    def body() -> tuple[int, str]:
        code, action, lines = shipwait.next_wait(repo, ns.timeout, ns.json, ns.interval)
        if action is not None:
            show_next(action, ns.json)
            if lines:
                print("\n".join(lines), file=sys.stderr if ns.json else sys.stdout, flush=True)
        else:
            say(lines)
        return code, "progress" if action is not None and action["action"] == "wait" else waits.RESULTS[code]
    return waits.record(repo, "system ship next --wait", body)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat system ship", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start")
    p.add_argument("spec")
    p.add_argument("--max", type=int, default=None)
    p.add_argument("--context", default=None)
    p.add_argument("--budget", action="append", default=[], metavar="KEY=VALUE",
                   help="replace a limit of the product's budget (ship defaults times the plan's repos; spec 102)")
    p.add_argument("--until", choices=state.UNTIL, default=None,
                   help="stop the run done after every repo passed, before land: no cluster needed (benchmarks, spec 156)")
    p.add_argument("--no-preflight", action="store_true", help="skip the per-repo setup check (secrets, trust, package token; #1371)")
    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("phase")
    p.add_argument("phase", choices=state.PHASES)
    p = sub.add_parser("publish")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p = sub.add_parser("next")
    p.add_argument("--json", action="store_true")
    p.add_argument("--wait", action="store_true", help="block while the action is `wait` (spec 143)")
    p.add_argument("--timeout", type=float, default=540.0)
    p.add_argument("--interval", type=float, default=10.0, help=argparse.SUPPRESS)
    r = sub.add_parser("repo").add_subparsers(dest="rcmd", required=True)
    p = r.add_parser("start")
    p.add_argument("id")
    p.add_argument("--gitops-pr", action="append", default=[], help="a system repo PR that holds this repo's gitops change (spec 279)")
    p = r.add_parser("result")
    p.add_argument("id")
    p = r.add_parser("escalate")
    p.add_argument("id")
    p.add_argument("reason")
    p.add_argument("--cause", default=None)
    p.add_argument("--question", action="append", default=None)
    p = r.add_parser("resume")
    p.add_argument("id")
    p.add_argument("--answer", required=True)
    p.add_argument("--gitops-pr", action="append", default=[], help="a system repo PR that holds this repo's gitops change (spec 279)")
    p = r.add_parser("hold")
    p.add_argument("id")
    e = sub.add_parser("entry").add_subparsers(dest="ecmd", required=True)
    p = e.add_parser("apply", help="apply the plan's gitops operations in the entry worktree, one commit each, and validate")
    p.add_argument("id")
    p = e.add_parser("pr")
    p.add_argument("id")
    p.add_argument("--title", required=True)
    p.add_argument("--body-file", default=None, help="the PR body (default: the plan's gitops operations and the commits)")
    p = e.add_parser("land")
    p.add_argument("id")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p = sub.add_parser("land", help="merge the one dev PR, wait for Argo CD, smoke dev, promote staging (spec 144)")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p.add_argument("--wait-timeout", type=float, default=540.0, help="the Argo CD wait (exit 2 when it runs out)")
    p.add_argument("--interval", type=float, default=INTERVAL, help=argparse.SUPPRESS)
    p.add_argument("--budget", type=float, default=480.0, help="seconds one call waits; then exit 3 (`WAIT:`): run it again (#924)")
    p = sub.add_parser("complete")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p = sub.add_parser("escalate")
    p.add_argument("reason", nargs="+")
    p.add_argument("--cause", default=None)
    sub.add_parser("finish")
    p = sub.add_parser("drive")
    p.add_argument("--loop", action="store_true", help=argparse.SUPPRESS)
    p = sub.add_parser("wait")
    p.add_argument("--timeout", type=float, default=540.0)
    p.add_argument("--interval", type=float, default=5.0, help=argparse.SUPPRESS)
    p = sub.add_parser("gate")
    ns = ap.parse_args(argv)
    repo = Path(ns.repo).resolve()

    if ns.cmd == "gate":
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        try:
            hook = json.loads(raw) if raw.strip() else {}
        except ValueError:
            hook = {}
        answer = state.gate(Path(hook.get("cwd") or repo), hook)
        if answer:
            print(json.dumps(answer))
        return 0
    if ns.cmd == "drive":
        import appship_driver
        return appship_driver.loop(repo) if ns.loop else appship_driver.drive(repo)
    if ns.cmd == "wait":
        import appship_wait
        import waits
        with waits.running("cplat system ship wait", repo):
            code, lines = appship_wait.wait(repo, ns.timeout, ns.interval)
        say(lines)
        return code
    if ns.cmd == "start":
        st = state.start(repo, ns.spec, ns.max, ns.context, ns.budget, ns.until, preflight=not ns.no_preflight)
        show(st)
        if st.get("joint") is False:
            import appship_joint
            print(appship_joint.LEGACY_LINE)
        if line := budget.limits_line(st.get("run_id")):
            print(line)
        return 0
    if ns.cmd == "status":
        st = state.require_state(repo)
        if ns.json:
            import appship_driver
            print(json.dumps({**st, "next": state.next_step(st), "scheduler": appship_sched.next_action(repo, st),
                              "driver_progress": appship_driver.progress(repo, st)}, indent=2))
        else:
            show(st)
        return 0
    if ns.cmd == "phase":
        show(state.set_phase(repo, ns.phase))
        return 0
    if ns.cmd == "publish":
        ok, lines = publish(repo, ns.timeout)
        say(lines)
        return 0 if ok else 1
    if ns.cmd == "next" and ns.wait:
        return _next_wait(repo, ns)
    if ns.cmd == "next":
        show_next(appship_sched.next_action(repo, state.require_state(repo)), ns.json)
        return 0
    if ns.cmd == "repo":
        if ns.rcmd == "start":
            before = set((state.require_state(repo)["repos"].get(ns.id) or {}).get("gitops_prs") or [])
            print(appship_sched.start_repo(repo, ns.id, ns.gitops_pr))
            for url in dict.fromkeys(ns.gitops_pr):
                if url not in before:
                    print(f"{ns.id}: gitops PR passed on: {url}")
            proc = state.require_state(repo)["repos"].get(ns.id, {}).get("proc")
            if proc:                                  # spec 155: the repo ships in its own session
                print(f"{ns.id}: ship session started (pid {proc['pid']}, log {proc['log']}); next: cplat system ship next --wait")
            return 0
        if ns.rcmd == "escalate":
            appship_sched.escalate_repo(repo, ns.id, ns.reason, ns.cause, ns.question)
            print(f"{ns.id}: escalated ({ns.reason})")
            return 0
        if ns.rcmd == "hold":
            print(appship_sched.hold_repo(repo, ns.id))
            return 0
        if ns.rcmd == "resume":
            before = set((state.require_state(repo)["repos"].get(ns.id) or {}).get("gitops_prs") or [])
            proc = appship_sched.resume_repo(repo, ns.id, ns.answer, ns.gitops_pr)
            for url in dict.fromkeys(ns.gitops_pr):
                if url not in before:
                    print(f"{ns.id}: gitops PR passed on: {url}")
            import appship_driver
            drv = state.require_state(repo).get("driver")
            if drv and os.environ.get(appship_driver.SWITCH) != "0" and not appship_driver.alive(drv.get("pid")):
                print(f"{ns.id}: resumed with your answer (pid {proc['pid']}, log {proc['log']})")
                return appship_driver.drive(repo)       # #1372: the driver ended while every repo left was held
            print(f"{ns.id}: resumed with your answer (pid {proc['pid']}, log {proc['log']}); next: cplat system ship next --wait")
            return 0
        st = state.require_state(repo)
        ok, lines = appship_sched.result(repo, ns.id, st.get("context"))
        say(lines)
        return 0 if ok else 1
    if ns.cmd == "entry":
        if ns.ecmd == "apply":
            say(entry_apply(repo, ns.id))
            return 0
        if ns.ecmd == "pr":
            print(f"PR: {entry_pr(repo, ns.id, ns.title, Path(ns.body_file) if ns.body_file else None)}")
            return 0
        ok, lines = entry_land(repo, ns.id, ns.timeout)
        say(lines)
        return 0 if ok else 1
    if ns.cmd == "land":
        import appship_joint
        import waits
        def body() -> tuple[int, str]:          # #924: a running land is a cplat wait the Stop hook sees (ADR-093)
            code, lines = appship_joint.land(repo, ns.timeout, ns.wait_timeout, ns.interval, min(ns.interval, 10.0), ns.budget)
            say(lines)
            return code, "progress" if code == appship_joint.WAIT else waits.RESULTS[code]
        return waits.record(repo, "system ship land", body)
    if ns.cmd == "complete":
        ok, lines = complete(repo, ns.timeout)
        say(lines)
        return 0 if ok else 1
    if ns.cmd == "escalate":
        import appship_done
        st = state.escalate(repo, " ".join(ns.reason), ns.cause)
        say([f"product ship {st['spec']}: escalated ({st['escalated']}); the session may stop. Resume with /system:ship {st['spec']}",
             *appship_done.close(repo, " ".join(ns.reason)),
             *appship_report.state_table(st)])
        return 0
    if ns.cmd == "finish":
        import appship_done
        if (state.load_state(repo) or {}).get("phase") != "done":
            say(appship_done.close(repo, "the run ended before complete"))
        print(f"product ship ended; state archived to {state.finish(repo)}")
        return 0
    return 2
