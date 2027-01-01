"""cplat platform release [--version X.Y.Z] [--dry-run] [--confirm merge|tag] [--timeout S] [--interval S] [--repo DIR]

Prepare, merge, tag and publish a platform release (spec 129). The progress is derived from git and GitHub on every run
(platrelease_state), never stored: a run that stopped continues at the first step not done. Two stops (exit 3) wait for
`--confirm merge` and `--confirm tag`. From its first check until the tag (spec 198) the release holds `main` against every cplat
merge on this machine (release_hold): cleared on an error, on Ctrl-C and after the tag push, kept 2 hours at a stop. This module: preflight, dry run, prepare/commit/push/PR, the CI wait and the merge;
platrelease_publish: the upgrade e2e, the gate, the tag, the GitHub release and the release guard."""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import core
import dispatch_state
import land_merge
import merge_lock
import platrelease_changelog as changelog
import platrelease_publish as pub
import platrelease_state as st
import pr as prmod
import release_hold
import ship

E2E_NAME = st.E2E_NAME
CHANGELOG = "docs/CHANGELOG.md"
STOP_EXIT = 3


@dataclass
class Opts:
    version: str | None = None
    dry_run: bool = False
    confirm: str | None = None
    timeout: float = 5400
    interval: float = 20
    skip_eval: str | None = None   # spec 151: release without the eval gate, for this reason


def _git(repo: Path, *args: str, check: bool = True) -> str:
    return core.run(["git", *args], cwd=repo, check=check).stdout


# ---------------- preflight ----------------

def _preflight(repo: Path, skip_eval: str | None = None) -> None:
    for key in ("user.name", "user.email"):
        if not _git(repo, "config", key, check=False).strip():
            raise core.PlatformError("no git user for the DCO sign-off",
                                     hint=f"git config {key} <value>")
    dirty = [ln[3:] for ln in _git(repo, "status", "--porcelain").splitlines() if ln.strip()]
    if dirty:
        raise core.PlatformError("uncommitted changes: " + ", ".join(dirty))
    local = _git(repo, "rev-parse", "--verify", "-q", "refs/heads/main", check=False).strip()
    remote = _git(repo, "rev-parse", "origin/main").strip()
    # the release branches from origin/main (#789): a local main that is only behind does not matter, unpushed commits do
    if local and local != remote and core.run(["git", "merge-base", "--is-ancestor", local, remote], cwd=repo, check=False).returncode:
        raise core.PlatformError(f"local main {local[:7]} differs from origin/main {remote[:7]}: it has commits that are not on origin/main",
                                 hint="push them in a pull request first, or drop them: git branch -f main origin/main")
    text = _git(repo, "show", f"origin/main:{CHANGELOG}", check=False)
    fragments = _fragments_at(repo, "origin/main")
    if not changelog.unreleased_body(text).strip() and not fragments:
        raise core.PlatformError(f"## [Unreleased] in {CHANGELOG} has no content")
    if skip_eval is None:   # spec 151: changed prompts ship only after the benchmark ran on them
        import evalgate
        changed, fails = evalgate.check(repo, trials=evalgate.RELEASE_TRIALS)   # spec 286: three graded runs
        if fails:
            if changed:
                what = f"{len(changed)} prompt file(s) changed since the last release and "
            elif fails[0].startswith("model "):
                what = "the models changed since the last release; "
            else:
                what = "the fence or the models changed since the last release; "
            raise core.PlatformError("eval gate: " + what + "; ".join(fails),
                                     hint="run the benchmarks it names, or release with --skip-eval \"<why>\" (named in the PR)")


def _fragments_at(repo: Path, ref: str) -> list[tuple[str, str]]:
    """The changelog fragments at REF (spec 132), validated: an invalid one stops the release before anything is created."""
    out = []
    for path in _git(repo, "ls-tree", "--name-only", f"{ref}:{changelog.FRAGMENTS}", check=False).split():
        if path != "README.md":
            text = _git(repo, "show", f"{ref}:{changelog.FRAGMENTS}/{path}")
            try:
                changelog.parse_fragment(path, text)
            except changelog.FragmentError as e:
                raise core.PlatformError(str(e)) from None
            out.append((path, text))
    return out


# ---------------- prepare ----------------

def _check(repo: Path, cmd: list[str], name: str) -> None:
    rc, out = st.run_check(repo, cmd)
    if rc != 0:
        print(out.rstrip())
        raise core.PlatformError(f"{name} failed")


def _stale_local(repo: Path, branch: str) -> bool:
    """A release branch of an earlier start that was never pushed and is behind origin/main (#789): its checks ran on an old main."""
    if _git(repo, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}", check=False).strip():
        return False
    return core.run(["git", "merge-base", "--is-ancestor", "origin/main", branch], cwd=repo, check=False).returncode != 0


def _rebuild(repo: Path, branch: str) -> None:
    """Start the never-pushed release branch again from origin/main; only its changelog edits are dropped (made again below)."""
    current = _git(repo, "branch", "--show-current").strip()
    dirty = [ln[3:] for ln in _git(repo, "status", "--porcelain").splitlines() if ln.strip()]
    other = [p for p in dirty if p != CHANGELOG and not p.startswith(changelog.FRAGMENTS + "/")]
    if other or (dirty and current != branch):
        raise core.PlatformError("uncommitted changes: " + ", ".join(other or dirty))
    if current == branch:
        _git(repo, "reset", "-q", "--hard", "origin/main")
    else:
        _git(repo, "switch", "--no-track", "-C", branch, "origin/main")
    print(f"{branch} was never pushed and is behind origin/main: started it again from origin/main")

def _prepare(repo: Path, state: st.State, version: str, skip_eval: str | None = None) -> str:
    """idle/branch → the PR is open; returns the PR URL."""
    branch = f"release/{version}"
    if state.phase == st.IDLE:
        _git(repo, "switch", "--no-track", "-c", branch, "origin/main")
    elif _stale_local(repo, branch):
        _rebuild(repo, branch)
    else:
        current = _git(repo, "branch", "--show-current").strip()
        dirty = [ln[3:] for ln in _git(repo, "status", "--porcelain").splitlines() if ln.strip()]
        if current != branch:
            if dirty:
                raise core.PlatformError("uncommitted changes: " + ", ".join(dirty))
            _git(repo, "switch", branch)
        else:
            other = [p for p in dirty if p != CHANGELOG and not p.startswith(changelog.FRAGMENTS + "/")]
            if other:
                raise core.PlatformError(f"{branch} has changes outside {CHANGELOG}: " + ", ".join(other))
    path = repo / CHANGELOG
    try:
        fragments = changelog.read_fragments(repo)
    except changelog.FragmentError as e:
        raise core.PlatformError(str(e)) from None
    text = path.read_text()
    moved = changelog.move_unreleased(text, version, st.today().isoformat(), fragments)
    path.write_text(moved)
    if fragments:     # spec 132: the release commit deletes what it assembled (a resumed run assembled them already)
        _git(repo, "rm", "-q", "--", *[f"{changelog.FRAGMENTS}/{name}" for name, _ in fragments])
    _check(repo, [sys.executable, "scripts/release-check.py", "rows", "--base", state.tag], "release-check rows")
    _check(repo, ["devbox", "run", "validate"], "devbox run validate")
    _check(repo, ["devbox", "run", "test-fast"], "devbox run test-fast")   # tests that read the moved changelog (#334)
    if int(_git(repo, "rev-list", "--count", "origin/main..HEAD").strip()) == 0:
        _git(repo, "add", CHANGELOG)
        _git(repo, "commit", "-s", "-m", f"chore: release {version}")
    _git(repo, "push", "-u", "origin", branch)
    gone = _git(repo, "diff", "--name-only", "--diff-filter=D", "origin/main...HEAD", "--", changelog.FRAGMENTS).split()
    source = f"[Unreleased] of {CHANGELOG}" + (f" and {len(gone)} fragment(s) of {changelog.FRAGMENTS}" if gone else "")
    body = (f"Release {version}: {source} moved under ## [{version}].\n"
            "Opened by cplat platform release.")
    import evalgate
    lines = evalgate.release_models(repo, rev="origin/main", skipped=bool(skip_eval))
    if lines:
        body += "\n\n" + "\n".join(lines)
    if not skip_eval:   # spec 286: the graded runs the gate judged
        bench = evalgate.release_benchmarks(repo, rev="origin/main")
        if bench:
            body += "\n" + "\n".join(bench)
    if skip_eval:
        body += f"\n\nEval gate skipped (spec 151): {skip_eval}"
        fired = evalgate.release_injection(repo, rev="origin/main")
        if fired:
            body += "\n" + "\n".join(fired)
    out = ship.gh(["pr", "create", "--base", "main", "--head", branch, "--title", f"chore: release {version}",
                   "--body", body], cwd=repo)
    url = [ln for ln in out.splitlines() if ln.strip()][-1].strip()
    print(f"PR: {url}")
    return url


# ---------------- CI and merge ----------------

def _wait_pr(repo: Path, url: str, o: Opts, merge: bool, slug: str) -> None:
    try:
        ok, lines = prmod.wait(repo, url, merge, o.timeout, o.interval, ship.QUEUE_TIMEOUT, slug, mode=land_merge.RELEASE)
    except ship.Conflicting as e:
        raise land_merge._base_moved(repo, url) from e
    if not ok:
        print("\n".join(lines))
        # #855: red CI is a stop the release resumes from (rerun the job, run it again): main stays held, with the stop's expiry
        kept = release_hold.stop(dispatch_state.slug_of(repo), "ci")
        raise core.PlatformError(f"CI is red on {url}: not merged" + (f"\n{pub.stop_line(dispatch_state.slug_of(repo), kept).rstrip()}"
                                                                         if kept else ""),
                                 hint="rerun the red job (or fix it on the release branch), then run cplat platform release again")


def _wait_e2e(repo: Path, url: str, o: Opts) -> None:
    """The upgrade e2e is the long check: poll it on the interval (bounded by --timeout) while it runs and nothing is red;
    pr.wait then judges every check."""
    begin = ship.now()
    while True:
        try:
            cs = ship.checks(repo, url)
        except ship.GhError as e:          # #356: an API hiccup is no verdict; ask again on the next poll
            print(f"  gh error {e}; retrying", flush=True)
            cs = [{"name": E2E_NAME, "bucket": "pending"}]
        if any(c.get("bucket") == "fail" for c in cs):
            return
        if not any(c.get("name") == E2E_NAME and c.get("bucket") == "pending" for c in cs):
            return
        if ship.now() - begin > o.timeout:
            raise core.PlatformError(f"the upgrade e2e on {url} is still running after {int(o.timeout)}s")
        ship.sleep(o.interval)


def _ci_and_merge(repo: Path, url: str, version: str, o: Opts) -> tuple[bool, str | None]:
    """Wait for CI on the PR. (False, None) at the merge stop; (True, sha) once merged."""
    slug, hold_slug = ship.service_slug(repo), dispatch_state.slug_of(repo)
    land_merge.ensure_current(repo, url)
    _wait_e2e(repo, url, o)
    _wait_pr(repo, url, o, False, slug)
    cs = ship.checks(repo, url)
    if not any(c.get("name") == E2E_NAME and c.get("bucket") == "pass" for c in cs):
        raise core.PlatformError(f"the upgrade e2e did not run on {url}")
    if o.confirm != "merge":
        passed = sum(1 for c in cs if c.get("bucket") == "pass")
        kept = release_hold.stop(hold_slug, "merge")
        print(f"CONFIRM: merge\n  version: {version}\n  PR: {url}\n"
              f"  checks: {passed} passed (newest run of each workflow), {E2E_NAME}: pass\n"
              + pub.stop_line(hold_slug, kept)
              + "  continue: cplat platform release --confirm merge")
        return False, None
    _wait_pr(repo, url, o, True, slug)
    sha = ship.gh(["pr", "view", url, "--json", "mergeCommit", "-q", ".mergeCommit.oid"], cwd=repo).strip()
    _git(repo, "fetch", "origin", "main")
    return True, sha


# ---------------- publish hand-over ----------------

def _publish(repo: Path, state: st.State, version: str, sha: str | None, o: Opts) -> int:
    """merged, tagged, guarding, guard-red: the post-merge part (platrelease_publish)."""
    return pub.continue_from(repo, state, version, sha, o)


# ---------------- main ----------------

def _parse(argv: list[str]) -> tuple[Opts, Path]:
    ap = argparse.ArgumentParser(prog="cplat platform release", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--confirm", choices=["merge", "tag"])
    ap.add_argument("--timeout", type=float, default=5400)
    ap.add_argument("--interval", type=float, default=20)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--skip-eval", metavar="WHY", help="release without the eval gate (spec 151); the reason goes into the PR")
    ns = ap.parse_args(argv)
    return Opts(ns.version, ns.dry_run, ns.confirm, ns.timeout, ns.interval, ns.skip_eval), Path(ns.repo)


def main(argv: list[str]) -> int:
    o, repo = _parse(argv)
    if o.version is not None:
        st.check_syntax(o.version)
    st.fetch(repo)
    state = st.detect(repo)
    changes: list[str] = []
    if state.phase == st.IDLE:
        changes = st.needs_major(repo, state.tag)
        if o.version:
            version, reason = o.version, "--version"
        else:
            version, reason = st.proposal(state.tag, changes, st._unreleased(repo))
    else:
        version, reason = state.version or "", "release in flight"
    sha = state.merged_sha if state.phase in (st.MERGED, st.TAGGED, st.GUARDING, st.GUARD_RED) else None
    texts = st.steps(state.phase, version, sha, st.today().isoformat())
    print("\n".join(st.render(state, version, reason, texts)))
    if state.phase == st.IDLE and st.SEMVER.match(version):
        promises = st.removal_promises(repo, state.tag, version)
        if promises:
            print(f"warning: places that promise a removal in {version.split('.')[0]}.0 and are still there:")
            print("\n".join(f"  {p}" for p in promises))

    if o.version is not None:
        st.check_in_flight(o.version, state)
    if o.confirm == "merge" and state.phase != st.PR_OPEN:
        raise core.PlatformError(f"--confirm merge needs phase pr-open, this run starts in phase {state.phase}")
    if o.confirm == "tag" and state.phase != st.MERGED:
        raise core.PlatformError(f"--confirm tag needs phase merged, this run starts in phase {state.phase}")
    slug = dispatch_state.slug_of(repo)
    hold = None
    if not o.dry_run and state.phase in (st.IDLE, st.BRANCH, st.PR_OPEN, st.MERGED):   # spec 198: main stays still until the tag
        hold = merge_lock.set_release_hold(slug, version, o.timeout)
    try:
        return _run(repo, o, state, version, sha, changes, slug)
    finally:
        if hold and release_hold.release(slug):      # an error, Ctrl-C or the end; a hold kept at a stop is not removed
            print("release hold cleared")


def _run(repo: Path, o: Opts, state: st.State, version: str, sha: str | None, changes: list[str], slug: str) -> int:
    """The checks and steps of a release, run under the release hold (spec 198)."""
    mism = changelog.plugin_mismatches(repo)
    if mism:
        raise core.PlatformError("\n".join(mism))
    if state.phase == st.IDLE:
        if o.version is not None:
            st.check_version(o.version, state, changes)
        _preflight(repo, o.skip_eval)
    if state.phase == st.GUARD_RED and not o.dry_run:
        raise core.PlatformError(f"release-guard on {state.tag} is red: {(state.guard or {}).get('url')}; "
                                 "the tag and the release stay")
    if o.dry_run:
        return 0

    if state.phase in (st.IDLE, st.BRANCH):
        url = _prepare(repo, state, version, o.skip_eval)
    elif state.phase == st.PR_OPEN:
        url = state.pr["url"]
    else:
        return _publish(repo, state, version, sha, o)
    try:
        merged, sha = _ci_and_merge(repo, url, version, o)
    except land_merge.BaseMoved:
        print("main moved: start the release again\n"
              f"  fix: close the release PR (gh pr close {url}), delete the release branch "
              f"(git push origin --delete release/{version}; git branch -D release/{version}), "
              "run cplat platform release", file=sys.stderr)
        return 1
    if not merged:
        return STOP_EXIT
    state.phase = st.MERGED
    return _publish(repo, state, version, sha, o)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
