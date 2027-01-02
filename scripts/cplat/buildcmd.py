"""cplat component build — /component:build Phase 2: the schedule, the conflict-safe merge and the re-plan after a conflict (spec 094).

  cplat.py build schedule <spec> [--json]
  cplat.py build merge <spec> <task> <branch> [--helper PATH]...     exit 0 merged, 3 set aside, 4 escalate
  cplat.py build state <spec> [--json]
  cplat.py build replan-land <spec>     spec 266: start the re-plan of a PR that conflicts with main (exit 0, 1, 4)
  cplat.py build replan-commit <spec>
  cplat.py build replan-abort <spec> --reason TEXT
  cplat.py build resolved <spec> <task>     exit 0, 4 (spec 266: the gate samples restamp after a land re-plan was refused)
  cplat.py build reset <sha>     a coder moves its fresh agent worktree to the feature head
  cplat.py build tests ...       the build's test-running steps (buildtests.main)
  cplat.py build reviewed ...    the reviewed marker commit that freezes the acceptance tests (testreview.main)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

import build_gate
import core
import land_replan
import replan
import runs
import runs_agents
import signoff
import spec as specmod
from core import PlatformError


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return core.run(["git", "-C", str(repo), *args], check=False)


def _out(repo: Path, *args: str) -> str:
    return _git(repo, *args).stdout.strip()


def _load(repo: Path, ref: str) -> tuple[specmod.Spec, list[dict]]:
    sp = specmod.find(repo, ref)
    if not sp.plan:
        raise PlatformError(f"{sp.id} has no plan.md", hint=f"run `/component:plan {sp.number}`")
    return sp, [t for t in (sp.plan[0].get("tasks") or []) if isinstance(t, dict)]


# ---------------- schedule ----------------

def schedule(repo: Path, ref: str) -> dict:
    sp, tasks = _load(repo, ref)
    done = [t["id"] for t in tasks if t.get("done") and not t.get("repo")]
    gitops = [t["id"] for t in tasks if t.get("repo")]
    remaining = [t for t in tasks if not t.get("done") and not t.get("repo")]
    ids = {t["id"] for t in remaining}
    trimmed = [{**t, "depends_on": [d for d in (t.get("depends_on") or []) if d in ids]} for t in remaining]
    by_id = {t["id"]: t for t in remaining}
    order = [t["id"] for t in remaining]
    levels = []
    for level in specmod.topo_levels(trimmed) if trimmed else []:
        batches: list[dict] = []
        for tid in sorted(level, key=order.index):
            t = by_id[tid]
            files = set(t.get("files") or [])
            if t.get("parallel_safe"):
                target = next((b for b in batches if b["safe"] and not (b["files"] & files)), None)
                if target:
                    target["tasks"].append(tid)
                    target["files"] |= files
                    continue
            batches.append({"tasks": [tid], "files": files, "safe": bool(t.get("parallel_safe"))})
        levels.append([{"tasks": b["tasks"], "parallel": len(b["tasks"]) >= 2} for b in batches])
    hist = replan.history(repo, sp.id)
    open_ids = set(order)
    return {"spec": sp.id, "done": done, "gitops": gitops, "before_tests": [t["id"] for t in remaining if specmod.before_tests(t)],
            "replanned": [t for t in replan.replanned_tasks(hist) if t in open_ids],
            "replans": len([h for h in hist if h["kind"] == "build"]), "cap": replan.CAP, "levels": levels,
            "land": land_replan.current(repo)}


def schedule_text(data: dict) -> str:
    rows = ["| Level | Batch | Tasks | Mode |", "|---|---|---|---|"]
    for i, level in enumerate(data["levels"], 1):
        for j, b in enumerate(level, 1):
            names = ", ".join(f"{t} (re-planned)" if t in data["replanned"] else t for t in b["tasks"])
            rows.append(f"| {i} | {j} | {names} | {'parallel' if b['parallel'] else 'sequential'} |")
    parts = []
    if data.get("before_tests"):   # #1218: dependency tasks, run at the start of Phase 1
        parts.append("before tests: " + ", ".join(data["before_tests"]))
    if data["done"]:
        parts.append("done: " + ", ".join(data["done"]))
    if data["gitops"]:
        parts.append("gitops: " + ", ".join(data["gitops"]))
    parts.append(f"re-plans: {data['replans']} of {data['cap']}")
    lines = [*rows, " · ".join(parts)]
    land = data.get("land") or {}
    if land.get("state") == "pending":
        lines.append(f"land re-plan: pending ({', '.join(land.get('paths') or [])})")
    return "\n".join(lines)


# ---------------- merge ----------------

def _partner(repo: Path, tasks: list[dict], task: str, pre: str, branch: str, paths: list[str]) -> str | None:
    mb = _out(repo, "merge-base", pre, branch)
    wanted = set(paths)
    if mb:
        log = _out(repo, "log", "--first-parent", "--format=%H%x1f%s", f"{mb}..{pre}")
        for ln in log.splitlines():                                              # (a) latest first
            sha, _, subject = ln.partition("\x1f")
            m = re.match(r"merge\((\S+?)\): ", subject)
            if m and m.group(1) != task and wanted & set(_out(repo, "diff", "--name-only", f"{sha}^1", sha).splitlines()):
                return m.group(1)
    best = runs_agents._partner(tasks, task, paths)                                # (b)
    if best:
        return best
    if mb:                                                                         # (c)
        ids = [t["id"] for t in tasks if t["id"] != task]
        log = _out(repo, "log", "--no-merges", "--format=%x1e%B", f"{mb}..{pre}", "--", *paths)
        for msg in log.split("\x1e"):
            for tid in ids:
                if re.search(rf"(?<![\w-]){re.escape(tid)}(?![\w-])", msg):
                    return tid
    return None


def merge(repo: Path, ref: str, task: str, branch: str, helpers: list[str]) -> int:
    sp, tasks = _load(repo, ref)
    entry = next((t for t in tasks if t.get("id") == task), None)
    if entry is None:
        raise PlatformError(f"{sp.id}: unknown task '{task}'")
    if entry.get("done"):
        raise PlatformError(f"{task} is done already")
    if entry.get("repo"):
        raise PlatformError(f"{task} is a gitops task; it is never merged here")
    if branch.startswith("-") or _git(repo, "rev-parse", "--verify", "-q", f"{branch}^{{commit}}").returncode != 0:
        raise PlatformError(f"branch '{branch}' does not exist")
    if _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0:
        raise PlatformError("a merge is in progress", hint="run `git merge --abort`")
    if _out(repo, "status", "--porcelain", "--untracked-files=no"):
        raise PlatformError("the working tree has uncommitted changes", hint="commit the previous task first")
    red = _out(repo, "log", "-1", "--format=%H", "--grep", "acceptance tests for", "HEAD")
    if red and _git(repo, "merge-base", "--is-ancestor", red, branch).returncode != 0:     # #501
        raise PlatformError(f"branch '{branch}' does not contain the acceptance tests ({red[:7]}): its worktree did not start "
                            "at the feature head", hint="run the task again, its coder first doing `cplat component build reset <FEATURE_HEAD>`")
    if specmod.repo_shape(repo) == "platform":                                              # spec 172
        bad = signoff.unsigned(repo, f"HEAD..{branch}")
        if bad:
            mb = _out(repo, "rev-parse", "--short", _out(repo, "merge-base", "HEAD", branch))
            wt = signoff.worktree_of(repo, branch)
            cmd = (f"in the task's worktree: `git -C {wt} rebase --signoff {mb}`" if wt
                   else f"in the worktree of {branch}: `git rebase --signoff {mb}`")
            raise PlatformError(
                f"branch '{branch}' brings in {len(bad)} commit(s) without a Signed-off-by line: "
                + "; ".join(f"{s} {t}" for s, t in bad),
                hint=f"rebase it with sign-off onto its merge base {cmd}, "
                     f"then run `cplat component build merge {sp.number} {task} {branch}` again")
    pre = _out(repo, "rev-parse", "HEAD")
    proc = _git(repo, *core.git_identity(repo), "merge", "--no-ff", "--signoff", "-m", f"merge({task}): {branch}", branch)
    merging = _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0
    if proc.returncode == 0 and not merging:
        try:
            runs_agents.merged(runs.current_run(repo), repo, task, pre, helpers)
        except Exception:  # noqa: BLE001  (recording never changes the result)
            pass
        replan.drop_pending(repo, sp.id, task)
        print(f"MERGED {task} {replan.short(_out(repo, 'rev-parse', 'HEAD'))}")
        return 0
    if not merging:
        last = (proc.stderr or proc.stdout).strip().splitlines()
        raise PlatformError(f"git merge failed: {last[-1] if last else 'exit ' + str(proc.returncode)}")
    paths = _out(repo, "diff", "--name-only", "--diff-filter=U").splitlines()
    _git(repo, "merge", "--abort")
    if (_out(repo, "rev-parse", "HEAD") != pre or _out(repo, "status", "--porcelain", "--untracked-files=no")
            or _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0):
        raise PlatformError("merge --abort did not restore the feature branch (a platform defect)")
    partner = _partner(repo, tasks, task, pre, branch, paths)
    verdict, hist = replan.decide(repo, sp.id, task)
    lines = [replan.conflict_line(task, partner, paths)]
    if verdict == "aside":
        replan.set_pending(repo, sp.id, task, {"with": partner, "paths": paths, "branch": branch, "at": pre})
        lines += replan.set_aside_lines(task, branch, pre, len(hist))
        code = 3
    else:
        lines.append(replan.escalate_again(task, partner, paths, hist) if verdict == "again"
                     else replan.escalate_cap(task, partner, paths, hist))
        code = 4
    try:
        runs_agents.conflict(runs.current_run(repo), repo, task, with_task=partner, paths=paths,
                             outcome="escalated", spec=sp.id)
    except Exception:  # noqa: BLE001
        pass
    print("\n".join(lines))
    return code


# ---------------- state ----------------

def _rebuilds(repo: Path) -> list[dict]:
    """Spec 269: the tasks a rejected correction reopened, from the ship state's `corrections_rebuild`."""
    import ship
    st = ship.load_state(repo) or {}
    items = (st.get("corrections_rebuild") or {}).get("tasks") or []
    return [{k: t.get(k) for k in ("task", "cid", "file", "reason")} for t in items if isinstance(t, dict)]


UNASSIGNED_LINES = 80


def _unassigned_diffs(repo: Path, land: dict | None) -> list[dict]:
    """AC-266.10: the paths no task lists, each with the branch's change to it (the architect has no shell)."""
    land = land or {}
    paths = [str(p) for p in land.get("unassigned") or []]
    pre, base = str(land.get("pre") or ""), str(land.get("base") or "")
    if not paths or land.get("state") != "pending" or not pre or not base:
        return []
    mb = _out(repo, "merge-base", pre, base) or base
    return [{"path": p, "diff": _git(repo, "diff", mb, pre, "--", p).stdout.rstrip("\n")} for p in paths]


def state(repo: Path, ref: str, as_json: bool) -> int:
    sp, tasks = _load(repo, ref)
    done = {t.get("id") for t in tasks if t.get("done")}
    hist = replan.history(repo, sp.id)
    pend = replan.pending(repo, sp.id)
    replans = [{"sha": h["sha"], "subject": h["subject"], "kind": h["kind"],
                "tasks": [{**t, "merged": t["task"] in done} for t in h["tasks"]]} for h in hist]
    pending: list[dict] = [{"task": t, "with": e.get("with"), "paths": e.get("paths") or [], "branch": e.get("branch"),
                            **({"kind": "land"} if e.get("kind") == "land" else {})} for t, e in pend.items()]   # build: as before
    builds = len([h for h in hist if h["kind"] == "build"])
    land = land_replan.current(repo)
    rebuilds = _rebuilds(repo)
    unassigned = _unassigned_diffs(repo, land)
    if as_json:
        print(json.dumps({"spec": sp.id, "cap": replan.CAP, "count": builds, "replans": replans, "pending": pending,
                          "land": land, "rebuilds": rebuilds, "unassigned": unassigned}, indent=2))
        return 0
    lines = [f"re-plans: {builds} of {replan.CAP}"]
    for r in replans:
        for t in r["tasks"]:
            lines.append(f"  {replan.short(r['sha'])} {t['task']}: {', '.join(t['paths'])} (collided with "
                         f"{replan._who(t['with'])}) — re-run {'merged cleanly' if t['merged'] else 'pending'}")
    for p in pending:
        branch = replan.short(p["branch"]) if p.get("kind") == "land" else p["branch"]
        lines.append(f"pending: {p['task']} with {replan._who(p['with'])}: {', '.join(p['paths'])} (branch {branch})")
    if land and land.get("state"):
        lines.append(f"land re-plan: {land['state']} ({', '.join(land.get('paths') or [])})")
    for u in unassigned:
        lines.append(f"unassigned: {u['path']} (no task lists it; add it to the files of exactly one task)")
        diff = u["diff"].splitlines()
        lines += [f"    {ln}" for ln in diff[:UNASSIGNED_LINES]] or ["    (no change of the branch)"]
        if len(diff) > UNASSIGNED_LINES:
            lines.append(f"    … {len(diff) - UNASSIGNED_LINES} more lines")
    lines += [f"rebuild: {r['task']} ({r['cid']} rejected: {r['reason']})" for r in rebuilds]     # spec 269
    print("\n".join(lines))
    return 0


def reset(repo: Path, sha: str) -> int:
    """Move a coder's agent worktree to the feature head: `git reset --hard` without an allowlist rule for it (spec 159).
    Only a clean linked worktree is moved, never the main checkout or a tree with uncommitted work."""
    top = _git(repo, "rev-parse", "--show-toplevel", "--git-dir", "--git-common-dir")
    if top.returncode != 0:
        raise PlatformError(f"{repo} is not in a git repository")
    root, gdir, common = top.stdout.split()
    root = Path(root)
    if (root / gdir).resolve() == (root / common).resolve():
        raise PlatformError(f"{root} is the main checkout, not an agent worktree", hint="run this only in a coder's worktree")
    if sha.startswith("-") or _git(root, "rev-parse", "--verify", "-q", f"{sha}^{{commit}}").returncode != 0:
        raise PlatformError(f"'{sha}' is not a commit")
    if _out(root, "status", "--porcelain"):
        raise PlatformError(f"{root} has uncommitted changes", hint="reset only a fresh worktree, before any edit")
    proc = _git(root, "reset", "-q", "--hard", sha)
    if proc.returncode != 0:
        raise PlatformError(f"git reset failed: {proc.stderr.strip()}")
    print(f"RESET {root.name} to {_out(root, 'rev-parse', '--short', 'HEAD')}")
    return 0


# ---------------- CLI ----------------

def main(argv: list[str]) -> int:
    if argv and argv[0] == "one-session":
        import onesession
        return onesession.main(argv[1:])
    if argv and argv[0] == "tests":
        import buildtests
        return buildtests.main(argv[1:])
    if argv and argv[0] == "deps":
        import builddeps
        return builddeps.main(argv[1:])
    if argv and argv[0] == "docs":
        import builddocs
        return builddocs.main(argv[1:])
    if argv and argv[0] == "reviewed":
        import testreview
        return testreview.main(argv[1:])
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=".")
    common.add_argument("spec")
    ap = argparse.ArgumentParser(prog="cplat component build", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("schedule", "state"):
        sub.add_parser(name, parents=[common]).add_argument("--json", action="store_true")
    p = sub.add_parser("merge", parents=[common])
    p.add_argument("task")
    p.add_argument("branch")
    p.add_argument("--helper", action="append", default=[])
    sub.add_parser("replan-land", parents=[common])
    sub.add_parser("replan-commit", parents=[common])
    sub.add_parser("replan-abort", parents=[common]).add_argument("--reason", required=True)
    sub.add_parser("resolved", parents=[common]).add_argument("task")
    r = sub.add_parser("reset")
    r.add_argument("--repo", default=".")
    r.add_argument("sha")
    ns = ap.parse_args(argv)
    repo = Path(ns.repo).resolve()

    if ns.cmd == "reset":
        return reset(repo, ns.sha)

    if ns.cmd == "schedule":
        data = schedule(repo, ns.spec)
        runs.mark(repo, "build:implement")
        gate = build_gate.at_schedule(repo, specmod.find(repo, ns.spec))
        if ns.json:
            print(json.dumps({**data, **({"gate_capture": gate} if gate else {})}, indent=2))
        else:
            print("\n".join([schedule_text(data), *gate]))
        return 0
    if ns.cmd == "merge":
        return merge(repo, ns.spec, ns.task, ns.branch, ns.helper)
    if ns.cmd == "state":
        return state(repo, ns.spec, ns.json)
    if ns.cmd == "replan-land":
        code, lines = land_replan.begin(repo, ns.spec)
        print("\n".join(lines))
        return code
    if ns.cmd == "replan-commit":
        errs = replan.check_amended(repo, ns.spec)
        if errs:
            sid = specmod.find(repo, ns.spec).id
            for e in errs:
                print(f"ERROR: {sid}: {e}")
            print(f"{len(errs)} error(s)")
            return 1
        sp = specmod.find(repo, ns.spec)
        if replan.land_pending(repo, sp.id):
            code, lines = land_replan.commit_land(repo, sp, replan.pending(repo, sp.id))
            print("\n".join(lines))
            if code == 0:
                print(schedule_text(schedule(repo, ns.spec)))
            return code
        sha = replan.commit(repo, ns.spec)
        sid = specmod.find(repo, ns.spec).id
        last = replan.history(repo, sid)
        names = ", ".join(t["task"] for t in last[-1]["tasks"]) if last else ""
        print(f"RE-PLANNED {names} in {replan.short(sha)} (re-plans: {len(last)} of {replan.CAP})")
        print(schedule_text(schedule(repo, ns.spec)))
        return 0
    if ns.cmd == "replan-abort":
        print(replan.abort(repo, ns.spec, ns.reason))
        return 0
    print(replan.resolve(repo, ns.spec, ns.task))
    sp = specmod.find(repo, ns.spec)
    code, lines = land_replan.after_task(repo, sp)
    if code == 0:
        code, more = build_gate.after_task(repo, sp, ns.task)
        lines = [*lines, *more]
    if lines:
        print("\n".join(lines))
    return code
