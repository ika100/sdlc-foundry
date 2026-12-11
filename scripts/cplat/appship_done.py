"""The completion PR of a system ship (spec 244): `docs(spec): <id> done`, opened during `land`'s dev wait, merged by `complete`.

The change (spec `done`, plan completed, index) is built in its own worktree on `docs/done-<spec>`, cut from `origin/main`, so the
main checkout stays on `main` while `land` waits for Argo CD. `ensure` opens, reuses or rebuilds the PR; `close` ends it
unmerged on a red end; `merge` lands it through the merge slot. `appship` imports this module, so it imports `appship`,
`appship_merge` and `ship` lazily.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import appship_state as state
import core
import pr_rules
import spec as specmod
from core import PlatformError, run
from uvscript import script_cmd

BRANCH = "docs/done-{spec}"
UNKNOWN_POLLS = 3


def worktree(gitops: Path, spec_id: str) -> Path:
    return state.git_dir(gitops) / "cplat-app-ship" / f"{spec_id}-done"


def _gh(gitops: Path, args: list[str]) -> str:
    import ship
    return ship.gh(args, cwd=gitops)


def _view(gitops: Path, url: str) -> dict | None:
    try:
        return json.loads(_gh(gitops, ["pr", "view", url, "--json", "state,mergeable"]) or "{}")
    except PlatformError:
        return None


def _drop_worktree(gitops: Path, wt: Path, branch: str) -> None:
    if wt.is_dir():
        run(["git", "worktree", "remove", "--force", str(wt)], cwd=gitops, check=False)
    run(["git", "worktree", "prune"], cwd=gitops, check=False)
    run(["git", "branch", "-D", branch], cwd=gitops, check=False)


def _build(gitops: Path, st: dict) -> str:
    """Today's completion change in the worktree, committed on docs/done-<spec>; returns the short sha of origin/main."""
    sid = st["spec"]
    branch = BRANCH.format(spec=sid)
    wt = worktree(gitops, sid)
    run(["git", "fetch", "-q", "origin"], cwd=gitops, check=False)
    _drop_worktree(gitops, wt, branch)
    wt.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "worktree", "add", "-q", "-B", branch, str(wt), "origin/main"], cwd=gitops)
    base = run(["git", "rev-parse", "--short=7", "origin/main"], cwd=gitops).stdout.strip()
    sp = specmod.find(wt, sid)
    if sp.status == "approved":
        specmod.set_status(sp, "building", None)
        sp = specmod.find(wt, sid)
    if sp.status == "building":
        specmod.set_status(sp, "done", None if sp.meta.get("shape") == "gitops-app" else "product shipped by /system:ship",
                           unverified=sp.meta.get("shape") != "gitops-app")
    plan = {r["id"]: r for r in state.plan_repos(wt, sid)}
    for rid in st["repos"]:
        if rid in plan and not plan[rid].get("done"):
            run(["devbox", "run", "--", *script_cmd("scripts/plan.py", "done", sid, rid)], cwd=wt)
    specmod.write_index(wt)
    run(["git", "add", "-A"], cwd=wt)
    if run(["git", "diff", "--cached", "--quiet"], cwd=wt, check=False).returncode != 0:
        run(["git", *core.git_identity(wt), "commit", "-q", "-s", "-m", pr_rules.fit(f"docs(spec): {sid} done")], cwd=wt)
    run(["git", "push", "-q", "--force-with-lease", "-u", "origin", branch], cwd=wt)
    return base


def _record(gitops: Path, url: str) -> None:
    def change(s: dict) -> None:
        s["completion_pr"] = url
        s.pop("completion_closed", None)
    state.update(gitops, change)


def _ensure(gitops: Path) -> tuple[str, str, list[str]]:
    import appship
    import appship_merge
    st = state.require_state(gitops)
    sid = st["spec"]
    branch = BRANCH.format(spec=sid)
    rebuild = False
    url = st.get("completion_pr")
    if url:
        view = None
        for attempt in range(UNKNOWN_POLLS):
            view = _view(gitops, url)
            if not view or view.get("mergeable") != "UNKNOWN" or view.get("state") != "OPEN":
                break
            if attempt < UNKNOWN_POLLS - 1:
                appship_merge.sleep(2)
        if view and view.get("state") == "MERGED":
            return url, "merged", []
        if view and view.get("state") == "OPEN":
            if view.get("mergeable") != "CONFLICTING":
                return url, "reused", []
            rebuild = True
        else:
            state.update(gitops, lambda s: s.pop("completion_pr", None))
            url = None
    if not url:
        found = json.loads(_gh(gitops, ["pr", "list", "--head", branch, "--state", "open", "--json", "number,url"]) or "[]")
        if found:
            _record(gitops, found[0]["url"])
            return found[0]["url"], "reused", []
    base = _build(gitops, st)
    if rebuild:
        return url, "rebuilt", [f"completion PR {url} rebuilt on main {base}: it conflicted with main; its checks run again"]
    wt = worktree(gitops, sid)
    pr = appship.open_pr(wt, branch, f"docs(spec): {sid} done",
                         f"## Summary\n\nEvery repo of {sid} passed its gate; the spec is `done` and the plan completed (`/system:ship`).\n",
                         spec=sid)
    _record(gitops, pr)
    return pr, "opened", []


def ensure(gitops: Path) -> tuple[str, list[str]]:
    """Open, reuse or rebuild the completion PR; record `completion_pr`; return (url, lines). Raises PlatformError."""
    url, _kind, lines = _ensure(gitops)
    return url, lines


def open_early(gitops: Path) -> list[str]:
    """`land`'s call: ensure(), with every exception turned into one line. Never raises."""
    try:
        url, kind, lines = _ensure(gitops)
    except Exception as e:  # noqa: BLE001 — never fails land (the design's decision)
        first = (str(e).splitlines() or [type(e).__name__])[0]
        return [f"completion PR not opened during land ({first}): complete opens it"]
    if kind in ("opened", "reused", "merged"):
        verb = "opened" if kind == "opened" else "reused"
        return [f"completion PR {url} {verb}; its checks run during the dev wait"]
    return lines


def _status_on_main(gitops: Path, sid: str) -> str:
    run(["git", "fetch", "-q", "origin", "main"], cwd=gitops, check=False)
    out = run(["git", "show", f"origin/main:docs/specs/{sid}/spec.md"], cwd=gitops, check=False).stdout
    m = re.search(r"^status: (\w+)", out, re.M)
    return m.group(1) if m else "unknown"


def close(gitops: Path, reason: str) -> list[str]:
    """Close the recorded open completion PR unmerged. No-op ([]) without one. Never raises."""
    try:
        st = state.load_state(gitops) or {}
        url = st.get("completion_pr")
        if not url:
            return []
        sid = st["spec"]
        branch = BRANCH.format(spec=sid)
        view = _view(gitops, url)
        if view is not None and view.get("state") != "OPEN":
            state.update(gitops, lambda s: s.pop("completion_pr", None))
            return []
        comment = (f"Closed unmerged by /system:ship: {reason}. The spec stays '{_status_on_main(gitops, sid)}' on main; "
                   "a resumed run opens a new completion PR (spec 244).")
        res = run(["gh", "pr", "close", url, "--delete-branch", "--comment", comment], cwd=gitops, check=False)
        if res.returncode != 0:
            err = ((res.stderr or res.stdout or "").strip().splitlines() or ["gh failed"])[0]
            return [f"completion PR {url} not closed ({err}): close it by hand"]
        _drop_worktree(gitops, worktree(gitops, sid), branch)

        def change(s: dict) -> None:
            s.pop("completion_pr", None)
            s["completion_closed"] = {"pr": url, "reason": reason}
        state.update(gitops, change)
        return [f"completion PR {url} closed unmerged: {reason}"]
    except Exception as e:  # noqa: BLE001 — closing never raises
        return [f"completion PR not closed ({(str(e).splitlines() or [type(e).__name__])[0]}): close it by hand"]


def merge(gitops: Path, timeout: float) -> tuple[bool, list[str]]:
    """ensure(), then appship_merge.land(gitops, url, "complete", timeout, INTERVAL). On red: escalate as today."""
    import appship
    import appship_merge
    url, _lines = ensure(gitops)
    ok, lines = appship_merge.land(gitops, url, "complete", timeout, appship.INTERVAL)
    if not ok:
        reason = appship.red_reason("completion PR", url, lines)
        state.escalate(gitops, reason, "code")
        return False, [reason, *lines]
    sid = state.require_state(gitops)["spec"]
    _drop_worktree(gitops, worktree(gitops, sid), BRANCH.format(spec=sid))
    return True, lines
