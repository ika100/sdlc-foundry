"""The post-merge part of `cplat platform release` (spec 129): the upgrade e2e on the merge commit (or on the release PR's head
when it has the merge commit's tree, #400), the gate, the tag stop, the tag, the GitHub release and the release guard. Every step is entered from the state detected by platrelease_state.
The release hold on `main` (spec 198, release_hold) is kept 2 hours at the tag stop and cleared right after the tag push."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable

import core
import dispatch_state
import events
import platrelease_changelog as changelog
import platrelease_state as st
import milestones_release
import release_hold
import ship

APPEAR_WINDOW = 600     # seconds a workflow run may take to show up after its push
STOP_EXIT = 3


class StillRunning(core.PlatformError):
    """A wait that ended by its time limit while the run still goes: the release is not over, so no event is written."""


def wait_for_run(repo: Path, slug: str, list_args: list[str], select: Callable[[list[dict]], list[dict]],
                 timeout: float, interval: float) -> tuple[str, str]:
    """Poll the run list until a selected run appears (at most APPEAR_WINDOW), then follow the newest one (highest
    databaseId). (status, url) with status green | red | cancelled | absent | timeout."""
    begin = ship.now()
    while True:
        runs = select(json.loads(ship.gh(list_args, cwd=repo) or "[]"))
        if runs:
            break
        if ship.now() - begin >= APPEAR_WINDOW:
            return "absent", ""
        ship.sleep(interval)
    newest = max(runs, key=lambda r: int(r["databaseId"]))
    url = newest.get("url", "")
    watch = ship.RunWatch(repo, slug, str(newest["databaseId"]), ship.QUEUE_TIMEOUT)
    begin = ship.now()
    while True:
        status = watch.poll()
        if status == "red" and _conclusion(repo, slug, str(newest["databaseId"])) == "cancelled":
            return "cancelled", url
        if status != "pending":
            return status, url
        if ship.now() - begin > timeout:
            return "timeout", url
        ship.sleep(interval)


def _conclusion(repo: Path, slug: str, rid: str) -> str | None:
    try:
        return json.loads(ship.gh(["run", "view", rid, "-R", slug, "--json", "status,conclusion"], cwd=repo, check=False)
                          or "{}").get("conclusion")
    except ValueError:
        return None


def _green_same_tree_head(repo: Path, slug: str, sha: str) -> str | None:
    """The head of the merge commit's pull request when it has the merge commit's tree and a green upgrade e2e (#400): a squash
    merge of an up-to-date branch, so the run on the merge commit would test the same files again. None when unsure."""
    def api(path: str, jq: str) -> list[str]:
        return ship.gh(["api", f"repos/{slug}/{path}", "--jq", jq], cwd=repo, check=False).split()
    tree = core.run(["git", "rev-parse", f"{sha}^{{tree}}"], cwd=repo, check=False).stdout.strip()
    for head in api(f"commits/{sha}/pulls", ".[].head.sha"):
        if tree and api(f"commits/{head}", ".commit.tree.sha") == [tree] and "success" in api(
                f"commits/{head}/check-runs?per_page=100", f'.check_runs[] | select(.name == "{st.E2E_NAME}") | .conclusion'):
            return head
    return None


def _upgrade_e2e(repo: Path, slug: str, sha: str, o) -> None:
    head = _green_same_tree_head(repo, slug, sha)
    if head:
        ship.say(f"upgrade e2e green on {head[:7]}, the release PR's head with the same tree as {sha[:7]}: not waiting for its rerun")
        return
    args = ["run", "list", "-R", slug, "--workflow", "e2e-upgrade.yml", "--commit", sha, "--event", "push",
            "--json", "databaseId,status,conclusion,url"]
    ship.say(f"waiting for the upgrade e2e on {sha[:7]}")
    status, url = wait_for_run(repo, slug, args, lambda rs: rs, o.timeout, o.interval)
    if status == "cancelled":   # a later push to main took its place in the concurrency group (#380): rerun it once
        rid = url.rstrip("/").rsplit("/", 1)[-1]
        ship.say(f"  rerun    upgrade e2e run {rid}: cancelled before it ran (a newer push to main took its place)")
        ship.gh(["run", "rerun", rid, "-R", slug], cwd=repo, check=False)
        ship.sleep(o.interval)                               # the run list may still show the cancelled attempt
        status, url = wait_for_run(repo, slug, args, lambda rs: rs, o.timeout, o.interval)
    why = {"absent": f"did not start within {APPEAR_WINDOW // 60} minutes", "red": f"red: {url}",
           "cancelled": f"cancelled again after a rerun: {url}; rerun it when main is quiet "
                        f"(gh run rerun {url.rstrip('/').rsplit('/', 1)[-1]} -R {slug}) and run the release again",
           "timeout": f"still running after {int(o.timeout)}s"}.get(status)
    if why:
        raise (StillRunning if status in ("timeout", "absent") else core.PlatformError)(f"upgrade e2e on {sha}: {why}")


def _gate(repo: Path, sha: str) -> None:
    rc, out = st.run_check(repo, [sys.executable, "scripts/release-check.py", "gate", sha])
    if out.strip():
        print(out.rstrip())
    if rc != 0:
        raise core.PlatformError("release-check gate failed")


def _notes(repo: Path, sha: str, version: str, slug: str) -> str:
    text = core.run(["git", "show", f"{sha}:docs/CHANGELOG.md"], cwd=repo).stdout
    body = changelog.section_body(text, version)
    if not body:
        raise core.PlatformError(f"docs/CHANGELOG.md at {sha[:7]} has no ## [{version}] section to publish")
    return changelog.absolute_links(body, slug, f"v{version}")


def stop_line(slug: str, kept: release_hold.Hold | None) -> str:
    """The `release hold:` line of a stop block (spec 198), empty when this run holds nothing."""
    if kept is None:
        return ""
    return (f"  release hold: merges into {slug} wait until {release_hold.hhmm(kept.expires)} "
            "(lift it now: cplat platform hold --clear)\n")


def _tag_stop(tag: str, sha: str, notes: str, hold_slug: str) -> int:
    kept = release_hold.stop(hold_slug, "tag")
    print(f"CONFIRM: tag\n  tag: {tag}\n  merge commit: {sha}\n  release notes:\n--- release notes ---\n{notes}\n--- end ---\n"
          + stop_line(hold_slug, kept) + "  continue: cplat platform release --confirm tag")
    return STOP_EXIT


def _tag_check(repo: Path, tag: str, sha: str) -> bool:
    """AC-129.19: origin and local tag. True when the tag is already on origin at `sha`; raises when it is elsewhere."""
    on_origin = st._origin_tags(repo).get(tag)
    local = core.run(["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}"], cwd=repo, check=False).stdout.strip()
    for found in (on_origin, local):
        if found and found != sha:
            raise core.PlatformError(f"tag {tag} is on {found}, not on the release's merge commit {sha}")
    if on_origin:
        return True
    if not local:
        core.run(["git", "tag", "-a", tag, "-m", tag, sha], cwd=repo)
    return False


def _tag(repo: Path, tag: str, sha: str) -> None:
    if not _tag_check(repo, tag, sha):
        core.run(["git", "push", "origin", f"refs/tags/{tag}"], cwd=repo)
    print(f"tagged {tag} on {sha[:7]}")


def _release(repo: Path, slug: str, tag: str, version: str, sha: str) -> str:
    url = ship.gh(["release", "view", tag, "-R", slug, "--json", "url", "-q", ".url"], cwd=repo, check=False).strip()
    if url:
        return url
    gitdir = Path(core.run(["git", "rev-parse", "--absolute-git-dir"], cwd=repo).stdout.strip())
    path = gitdir / "RELEASE_NOTES.md"
    path.write_text(_notes(repo, sha, version, slug) + "\n")
    out = ship.gh(["release", "create", tag, "-R", slug, "--title", tag, "--notes-file", str(path), "--verify-tag"], cwd=repo)
    return [ln for ln in out.splitlines() if ln.strip()][-1].strip()


def _guard(repo: Path, slug: str, tag: str, o) -> None:
    args = ["run", "list", "-R", slug, "--workflow", "release-guard.yml", "--event", "push", "--limit", "50",
            "--json", "databaseId,headBranch,status,conclusion,url"]
    ship.say(f"waiting for the release-guard run on {tag}")
    status, url = wait_for_run(repo, slug, args, lambda rs: [r for r in rs if r.get("headBranch") == tag],
                               o.timeout, o.interval)
    if status in ("red", "cancelled"):
        raise core.PlatformError(f"release-guard on {tag} is {status}: {url}; the tag and the release stay")
    if status == "absent":
        raise core.PlatformError(f"release-guard on {tag}: no run started within {APPEAR_WINDOW // 60} minutes")
    if status == "timeout":
        raise StillRunning(f"release-guard on {tag}: still running after {int(o.timeout)}s: {url}")


def _release_issues(repo: Path, tag: str) -> None:
    """Spec 158: the issues the release fixes hear about it; never changes the release's result (AC-158.7)."""
    try:
        res = milestones_release.released(repo, tag)
        lines = [*res.lines, "release issues — " + res.summary.removeprefix("## Phase 7 complete — ")]
        if res.notes:
            lines.append(f"  post the missing ones: cplat component release issues --version {tag}")
    except Exception as e:  # noqa: BLE001
        lines = [f"note: issue comment skipped: release {tag}: {e}"]
    print("\n".join(lines))


def continue_from(repo: Path, state: st.State, version: str, sha: str | None, o) -> int:
    """merged → tagged → guarding, from the phase the run starts in (or the merge just made). Writes `release-finished` (spec 282):
    `failed` when it raises a PlatformError other than StillRunning, `done` before RELEASED:; none at the tag stop."""
    tag, slug = f"v{version}", ship.service_slug(repo)
    try:
        return _continue(repo, state, version, sha, o, tag, slug)
    except StillRunning:
        raise
    except core.PlatformError:
        events.emit("release-finished", repo=slug, ref=tag, outcome="failed")
        raise


def _continue(repo: Path, state: st.State, version: str, sha: str | None, o, tag: str, slug: str) -> int:
    phase = state.phase
    release_url = state.release_url
    if phase == st.GUARD_RED:
        raise core.PlatformError(f"release-guard on {tag} is red: {(state.guard or {}).get('url')}; "
                                 "the tag and the release stay")
    if phase == st.MERGED:
        assert sha
        _upgrade_e2e(repo, slug, sha, o)
        _gate(repo, sha)
        if o.confirm != "tag":
            return _tag_stop(tag, sha, _notes(repo, sha, version, slug), dispatch_state.slug_of(repo))
        _tag(repo, tag, sha)
        if release_hold.release(dispatch_state.slug_of(repo)):    # spec 198: main may move once the tag is pushed
            print("release hold cleared")
    if phase in (st.MERGED, st.TAGGED):
        assert sha
        release_url = _release(repo, slug, tag, version, sha)
        print(f"release: {release_url}")
    _release_issues(repo, tag)
    _guard(repo, slug, tag, o)
    events.emit("release-finished", repo=slug, ref=tag, outcome="done")
    print(f"RELEASED: {tag}\n  tag: https://github.com/{slug}/tree/{tag}\n  release: {release_url}")
    return 0
