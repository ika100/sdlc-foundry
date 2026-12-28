"""Helpers for commands that edit a system repo: system.yaml (comment-preserving), render, branch/commit/PR."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from ruamel.yaml import YAML

import core
import model
import pr_rules
from core import PlatformError, run
from uvscript import script_cmd

ENVS = list(model.ENVIRONMENTS)


def _yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 120
    return y


SEVERAL_SYSTEMS = ("this repo holds {n} systems ({names}): from 6.0 a repo holds one system; split it as the cluster guide "
                   "describes: https://github.com/ika100/sdlc-foundry/blob/main/docs/CLUSTERS.md#splitting-a-repo-with-several-systems")


def find_app(repo: Path, app: str | None = None) -> Path:
    base = repo / "applications"
    apps = sorted(p.parent for p in base.glob("*/system.yaml"))
    old = sorted({p.parent for f in ("app.yaml", "services.yaml") for p in base.glob(f"*/{f}")})
    if old and (not app or any(o.name == app for o in old) or not apps):
        raise model.NotMigrated()
    if len(apps) > 1:
        raise PlatformError(SEVERAL_SYSTEMS.format(n=len(apps), names=", ".join(a.name for a in apps)))
    if not apps:
        raise PlatformError("no applications/*/system.yaml here", hint="run this inside a system repo (/system:new <manifest>)")
    if app:
        match = [a for a in apps if a.name == app]
        if not match:
            raise PlatformError(f"no application '{app}'", hint="available: " + ", ".join(a.name for a in apps))
        return match[0]
    return apps[0]


def answers(repo: Path) -> dict:
    import yaml
    f = repo / ".copier-answers.yml"
    return yaml.safe_load(f.read_text()) if f.is_file() else {}


def load(app_dir: Path):
    y = _yaml()
    data = y.load((app_dir / "system.yaml").read_text())
    if data is None:
        from ruamel.yaml.comments import CommentedMap
        data = CommentedMap()
    return y, data


def components_of(data):
    """The `components` mapping of a loaded system.yaml (created when missing)."""
    if data.get("components") is None:
        from ruamel.yaml.comments import CommentedMap
        data["components"] = CommentedMap()
    return data["components"]


def save(app_dir: Path, y: YAML, data) -> None:
    import io
    buf = io.StringIO()
    y.dump(data, buf)
    (app_dir / "system.yaml").write_text(buf.getvalue())


def render(repo: Path) -> None:
    """Regenerate ApplicationSets/overlays with the repo's own scripts/render.py."""
    run(script_cmd("scripts/render.py"), cwd=repo)
    import system_readme
    system_readme.write(repo)


def rendered_changes(repo: Path) -> list[str]:
    out = run(["git", "status", "--porcelain"], cwd=repo).stdout.splitlines()
    return [ln[3:] for ln in out]


def require_clean(repo: Path) -> None:
    if run(["git", "status", "--porcelain"], cwd=repo).stdout.strip():
        raise PlatformError("the working tree has uncommitted changes", hint="commit or stash first; each operation is one reviewable PR")


def sync_main(repo: Path, pr: bool = False) -> str | None:
    """Bring the local `main` up to date before a command reads system.yaml, so no `git pull` is run first (journey 35).

    On `main` with a clean tree: fetch origin's main and fast-forward. On a clean branch whose every commit was pushed and
    whose remote branch is gone (its PR was merged): switch to `main` first, keeping the branch. Never discards a change.
    With `pr` (the command opens a pull request, #1241) a clean clone on any other branch switches to `main` too, keeping
    that branch, so the new PR branch starts at origin/main and not at the branch an earlier PR left; uncommitted changes,
    or commits on `main` that origin/main lacks, refuse instead of being carried into the PR.
    Returns one line saying what happened, or None when there is nothing to say (no origin, detached, another branch)."""
    def git(*args: str) -> subprocess.CompletedProcess[str]:   # best effort: no network retry, so a dropped network costs no wait
        return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True, check=False, timeout=60,
                              stdin=subprocess.DEVNULL)

    try:
        branch = git("branch", "--show-current").stdout.strip()
        if not branch or git("remote", "get-url", "origin").returncode != 0:
            return None
        clean = not git("status", "--porcelain").stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if pr and not clean:
        raise PlatformError(f"the working tree has uncommitted changes (on {branch}); a --pr command cuts its branch from "
                            "origin/main and leaves them alone", hint="commit or stash them first; each operation is one reviewable PR")
    try:
        left = ""
        if branch != "main":
            tracking = f"refs/remotes/origin/{branch}"
            if pr:
                if git("switch", "-q", "main").returncode != 0:
                    raise PlatformError(f"cannot switch from {branch} to main; a --pr command cuts its branch from origin/main",
                                        hint="git switch main, then run the command again")
                left = f" (left {branch}: a --pr command starts from origin/main)"
            elif not clean or git("rev-parse", "--verify", "-q", tracking).returncode != 0 \
                    or git("rev-list", "--count", f"{tracking}..{branch}").stdout.strip() != "0" \
                    or git("ls-remote", "--exit-code", "--heads", "origin", branch).returncode != 2 \
                    or git("switch", "-q", "main").returncode != 0:
                return None
            else:
                left = f" (left {branch}: its remote branch is gone)"
        if not clean:
            return "local main not updated: the working tree has uncommitted changes"
        if git("fetch", "-q", "origin", "main").returncode != 0:
            return f"local main not updated: fetching origin failed{left}"
        here, there = (git("rev-parse", "--short", ref).stdout.strip() for ref in ("main", "origin/main"))
        if here == there:
            return f"local main: up to date at {here}{left}"
        if git("merge-base", "--is-ancestor", "main", "origin/main").returncode != 0 \
                or git("merge", "-q", "--ff-only", "origin/main").returncode != 0:   # ahead of origin: merge says "up to date"
            if pr:
                raise PlatformError(f"local main has commits origin/main lacks{left}; a --pr command would carry them into its PR",
                                    hint="push them in their own PR, or reset main to origin/main, then run the command again")
            return f"local main not updated: it has commits origin/main lacks{left}"
        return f"local main: fast-forwarded {here}..{there}{left}"
    except (OSError, subprocess.SubprocessError):
        return None


def say_sync(repo: Path, pr: bool = False) -> None:
    """sync_main, its line on stderr (stdout may be JSON)."""
    if line := sync_main(repo, pr):
        print(line, file=sys.stderr, flush=True)


def require_at_origin_main(repo: Path) -> None:
    """Refuse a PR branch that would not start at origin/main (#1241): it would carry another branch's commits."""
    there = run(["git", "rev-parse", "--verify", "-q", "refs/remotes/origin/main"], cwd=repo, check=False).stdout.strip()
    here = run(["git", "rev-parse", "HEAD"], cwd=repo, check=False).stdout.strip()
    if there and here != there:
        on = run(["git", "branch", "--show-current"], cwd=repo, check=False).stdout.strip() or "a detached HEAD"
        raise PlatformError(f"the PR branch would start at {on} ({here[:7]}), not at origin/main ({there[:7]}): "
                            "run `git switch main && git pull --ff-only` first")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


GENERATED = ("applications", "bootstrap", "operators")   # what a command and scripts/render.py write (operators/: #504)


def discard_changes(repo: Path) -> None:
    """Undo the working-tree changes of a command under the GENERATED folders (every caller started clean)."""
    for d in GENERATED:              # one call per folder: a folder git does not know would make the whole call do nothing
        run(["git", "checkout", "-q", "--", d], cwd=repo, check=False)
        run(["git", "clean", "-fdq", "--", d], cwd=repo, check=False)
    run(["git", "checkout", "-q", "--", "README.md"], cwd=repo, check=False)   # the system:overview block (spec 261)


def _create_pr(repo: Path, title: str, body: str) -> str:
    """`gh pr create`; `core.run` tries it again after a 5xx or a network error and uses a PR the refused try made."""
    return run(["gh", "pr", "create", "--base", "main", "--title", title, "--body", body], cwd=repo).stdout.strip().splitlines()[-1]


def _open_pr_of(repo: Path, branch: str) -> str:
    """The URL of the open PR whose head is `branch`, else an empty string."""
    out = run(["gh", "pr", "list", "--head", branch, "--state", "open", "--json", "url", "--jq", ".[0].url // empty"],
              cwd=repo, check=False).stdout.strip()
    return out.splitlines()[-1] if out else ""


def open_pr(repo: Path, branch: str, title: str, body: str) -> str:
    """Create the branch, commit everything under the GENERATED folders, push, and open a PR. Returns the URL. A change left
    outside the commit refuses the PR before the push (#504: CI's render-check would fail on it, the next command on it).

    The branch starts at origin/main (#1241; the command ran sync_main with pr=True first), else the PR is refused.
    A local branch of that name is replaced. A remote branch with an open PR (a run whose check was red) is rebuilt and
    force-pushed and its PR is returned, so a rerun resumes it (#1784); without an open PR the error names the delete command. When a step fails, the clone
    is restored before the error is raised: back on the starting branch, the change discarded, the new local branch deleted
    (spec 142, AC-142.5), so the next run starts clean; a pushed branch is named in the error."""
    title = pr_rules.fit(title)
    start = run(["git", "branch", "--show-current"], cwd=repo, check=False).stdout.strip() or "main"
    existing = ""
    if run(["git", "ls-remote", "--exit-code", "--heads", "origin", branch], cwd=repo, check=False).returncode == 0:
        existing = _open_pr_of(repo, branch)          # a red run left its branch and PR: the rerun goes on with them
        if not existing:
            raise PlatformError(f"the branch {branch} is on origin and no open PR uses it",
                                hint=f"delete it with `git push origin --delete {branch}`, then run the command again")
    if run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=repo, check=False).returncode == 0:
        run(["git", "branch", "-q", "-D", branch], cwd=repo)      # stale: merged and deleted remotely, or left by the earlier run
    created = pushed = False
    try:
        require_at_origin_main(repo)
        run(["git", "checkout", "-q", "-b", branch], cwd=repo)
        created = True
        for d in GENERATED:
            run(["git", "add", "-A", "--", d], cwd=repo, check=False)
        run(["git", "add", "--", "README.md"], cwd=repo, check=False)
        run(["git", *core.git_identity(repo), "commit", "-q", "-m", title], cwd=repo)
        if left := rendered_changes(repo):
            raise PlatformError("files changed outside the commit: " + ", ".join(left[:10]) + (" …" if len(left) > 10 else ""))
        run(["git", "push", "-q", "-u", *(["--force"] if existing else []), "origin", branch], cwd=repo)
        pushed = True
        return existing or _create_pr(repo, title, body)
    except PlatformError as e:
        if created:
            run(["git", "checkout", "-q", "-f", start], cwd=repo, check=False)
            run(["git", "branch", "-q", "-D", branch], cwd=repo, check=False)
        discard_changes(repo)
        where = f"; the branch {branch} was pushed to origin: delete it there or open its PR by hand" if pushed else ""
        raise PlatformError(f"{e}{where}", hint="the clone is back on " + start + " with nothing changed; run the command again") from e
