"""The follow-up of one released component (spec 237, design.md "Follow-up"): the CHANGELOG entry and the next development version in a
temporary worktree of the clone, one commit, one PR. The PR is merged by the driver's waiter (`sysrelease_waiter`), not here. Every command goes through the `run(argv, cwd)` the
driver hands in (it records the command and resolves the `cplat` prefix), so nothing here touches the clone's own checkout.

`write(run, entry, accepted) -> (url | None, error | None)`; the worktree stays once the PR is opened (the waiter runs in it) and is removed
in a `finally` only when `write` returns an error. Leftover worktrees of earlier releases are removed before a new one is made.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from pathlib import Path

import core
import nextbuild

WORKTREES = "cplat-system-release"


def _first(step: object) -> str:
    text = f"{getattr(step, 'out', '')}\n{getattr(step, 'err', '')}"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[0] if lines else f"exit {getattr(step, 'code', '?')}"


def changelog_entry(version: str, commit: str, sections: dict[str, list[str]], accepted: str | None, today: dt.date) -> str:
    """The CHANGELOG section of one release; empty sections are left out."""
    out = [f"## [{version.lstrip('v')}] — {today.isoformat()}", "", f"Tagged commit: {commit[:7]}", ""]
    for title in ("Added", "Fixed", "Changed"):
        if sections.get(title):
            out += [f"### {title}", *[f"- {line}" for line in sections[title]], ""]
    if accepted:
        out += ["### Accepted vulnerabilities", f"- {accepted.removeprefix('ACCEPTED:').strip()}", ""]
    return "\n".join(out)


def prepend_changelog(path: Path, entry: str) -> None:
    old = path.read_text() if path.is_file() else ""
    if not old:
        path.write_text("# Changelog\n\n" + entry + "\n")
        return
    i = old.find("\n## ")
    path.write_text(old.rstrip("\n") + "\n\n" + entry + "\n" if i < 0 else old[:i + 1] + entry + "\n" + old[i + 1:])


def set_next_version(worktree: Path, version_file: dict | None) -> list[list[str]]:
    """Edits `pyproject.toml` `[project] version` in place; returns the commands the other shapes (and the lock file) need."""
    if not version_file:
        return []
    name, nxt = Path(version_file["file"]).name, version_file["next"]
    if name == "pyproject.toml":
        f = worktree / version_file["file"]
        lines, in_project, done = f.read_text().splitlines(keepends=True), False, False
        for i, ln in enumerate(lines):
            if ln.strip().startswith("["):
                in_project = ln.strip() == "[project]"
            elif in_project and not done and re.match(r"version\s*=", ln):
                lines[i] = f'version = "{nxt}"\n'
                done = True
        f.write_text("".join(lines))
        return [["devbox", "run", "--", "uv", "lock"]]
    if name == "pom.xml":
        return [["devbox", "run", "--", "mvn", "-B", "versions:set", f"-DnewVersion={nxt}", "-DgenerateBackupPoms=false"]]
    if name == "package.json":
        return [["devbox", "run", "--", "pnpm", "version", nxt, "--no-git-tag-version", "--no-git-checks"]]
    return []


def worktree(entry: dict) -> Path:
    """The worktree `write` uses: `<git dir>/cplat-system-release/<version>`."""
    clone = Path(entry["clone"])
    return (core.git_dir(clone) or clone / ".git") / WORKTREES / entry["version"]


def write(run: Callable, entry: dict, accepted: str | None = None, today: dt.date | None = None) -> tuple[str | None, str | None]:
    """Steps 1-7 of the follow-up. `run(argv, cwd)` returns an object with `code`, `out`, `err`. Returns (PR url, error line)."""
    clone, version, commit = Path(entry["clone"]), entry["version"], entry["commit"]
    gd = core.git_dir(clone) or clone / ".git"
    wt = worktree(entry)
    branch = f"release/{version}"
    url: str | None = None

    def go(argv: list[str], cwd: Path) -> str | None:
        step = run(argv, cwd)
        return None if step.code == 0 else _first(step)

    def do() -> str | None:
        nonlocal url
        root = gd / WORKTREES
        for old in sorted(root.iterdir()) if root.is_dir() else []:
            if old.is_dir():
                run(["git", "worktree", "remove", "--force", str(old)], clone)
        run(["git", "worktree", "prune"], clone)
        for argv in (["git", "fetch", "-q", "origin"],
                     ["git", "worktree", "add", "-B", branch, str(wt), "origin/main"]):
            if err := go(argv, clone):
                return err
        sections = nextbuild.release_sections(clone, entry.get("shape"), list(entry.get("subjects") or []))
        prepend_changelog(wt / "CHANGELOG.md", changelog_entry(version, commit, sections, accepted, today or dt.date.today()))
        for argv in set_next_version(wt, entry.get("version_file")):
            if err := go(argv, wt):
                return err
        subject = f"chore(release): {version} changelog and next development version"
        for argv in (["git", "add", "-A"], ["git", "commit", "-s", "-m", subject], ["git", "push", "-u", "origin", branch]):
            if err := go(argv, wt):
                return err
        nxt = (entry.get("version_file") or {}).get("next")
        body = (f"## Release {version} — follow-up\n\nTagged commit: {commit}\n\nThis adds the CHANGELOG entry"
                + (f" and sets the next development version {nxt}" if nxt else "") + ".")
        step = run(["gh", "pr", "create", "--base", "main", "--head", branch, "--title", subject, "--body", body], wt)
        if step.code != 0:
            return _first(step)
        found = [ln.strip() for ln in step.out.splitlines() if ln.strip().startswith("http")]
        url = found[-1] if found else None
        if not url:
            return "gh pr create printed no URL"
        return None

    err: str | None = "interrupted"
    try:
        err = do()
    finally:
        if err or not url:
            run(["git", "worktree", "remove", "--force", str(wt)], clone)
    return url, err
