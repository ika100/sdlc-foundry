"""#1395: no test changes the checkout the suite runs from.

On CI a test shard once ran a PR's tests against main's files: something moved the real checkout mid-run. The guard records
the checkout's HEAD (commit and branch) when the session starts and fails the test after which it differs, naming it. The
HEAD check reads git's files (no process) and runs after every test. The tree check (`git status --porcelain`) costs
a git process per test, so it runs only on CI (CI or GITHUB_ACTIONS set) or with CPLAT_CHECKOUT_GUARD=full; =off turns
both off. Under xdist a test of another worker may be the one that moved the checkout: the message says so, and it names the files
that differ (#1641), which lead to the test that writes them."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _git_dirs(root: Path) -> tuple[Path, Path] | None:
    """(the worktree's git dir, the common git dir), or None when `root` is no git checkout."""
    dotgit = root / ".git"
    if dotgit.is_dir():
        gitdir = dotgit
    elif dotgit.is_file():
        text = dotgit.read_text().strip()
        if not text.startswith("gitdir:"):
            return None
        gitdir = (root / text.split(":", 1)[1].strip()).resolve()
    else:
        return None
    common = gitdir / "commondir"
    return gitdir, ((gitdir / common.read_text().strip()).resolve() if common.is_file() else gitdir)


def head(root: Path = ROOT) -> tuple[str, str] | None:
    """(branch ref or "" when detached, commit) of `root`, read from git's files; None when it is no checkout."""
    dirs = _git_dirs(root)
    if dirs is None:
        return None
    gitdir, common = dirs
    try:
        value = (gitdir / "HEAD").read_text().strip()
    except OSError:
        return None
    if not value.startswith("ref: "):
        return "", value
    ref = value[5:].strip()
    for base in (gitdir, common):
        try:
            return ref, (base / ref).read_text().strip()
        except OSError:
            continue
    try:
        for line in (common / "packed-refs").read_text().splitlines():
            if line.endswith(" " + ref):
                return ref, line.split(" ", 1)[0]
    except OSError:
        pass
    return ref, ""  # an unborn branch


def tree(root: Path = ROOT) -> str:
    """`git status --porcelain` in `root`: tracked changes and untracked files, one per line."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith("GIT_CONFIG_")}
    return subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root, env=env,
                          capture_output=True, text=True, errors="replace", check=False).stdout


def changed(before: str, after: str, most: int = 10) -> str:
    """The status lines that appeared or went away between two `tree()` results, at most `most` of them."""
    old, new = before.splitlines(), after.splitlines()
    lines = [f"new: {x.strip()}" for x in new if x not in old] + [f"gone: {x.strip()}" for x in old if x not in new]
    return "; ".join(lines[:most]) + (f"; and {len(lines) - most} more" if len(lines) > most else "")


def mode() -> str:
    """"off", "head" (every test: HEAD only) or "full" (every test: HEAD and the tree)."""
    explicit = os.environ.get("CPLAT_CHECKOUT_GUARD", "").strip().lower()
    if explicit in ("off", "head", "full"):
        return explicit
    return "full" if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS") else "head"


def _describe(state: tuple[str, str] | None) -> str:
    if state is None:
        return "no checkout"
    ref, sha = state
    return f"{ref or 'detached HEAD'} at {sha[:12] or '(unborn)'}"


@pytest.fixture(scope="session")
def _checkout_at_start():
    """The checkout's state when the session starts, read before any test runs. After a failure it holds the new state, so
    only the test after which the checkout moved fails, not every later one."""
    how = mode()
    state = head() if how != "off" else None
    return {"mode": how, "head": state, "tree": tree() if how == "full" and state is not None else ""}


@pytest.fixture(autouse=True)
def checkout_unchanged(request, _checkout_at_start):
    """Fails the test after which the real checkout's HEAD (or, on CI, its tree) differs from the session start."""
    yield
    seen = _checkout_at_start
    if seen["mode"] == "off" or seen["head"] is None:
        return
    where = (f"{request.node.nodeid} (or a test running at the same time on another xdist worker) changed the checkout the"
             f" suite runs from ({ROOT})")
    now = head()
    if now != seen["head"]:
        was, seen["head"] = seen["head"], now
        if seen["mode"] == "full":
            seen["tree"] = tree()
        pytest.fail(f"#1395: {where}: HEAD was {_describe(was)}, is now {_describe(now)}. Tests run git in a temporary"
                    " repository, never in the checkout.", pytrace=False)
    if seen["mode"] == "full" and (now_tree := tree()) != seen["tree"]:
        was_tree, seen["tree"] = seen["tree"], now_tree
        pytest.fail(f"#1395: {where}: `git status --porcelain` differs from before the test ({changed(was_tree, now_tree)})."
                    " Tests write and run git in a temporary directory, never in the checkout.", pytrace=False)
