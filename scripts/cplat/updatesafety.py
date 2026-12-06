"""#1173: what a platform update must not lose or publish.

- The template's `.gitignore` replaces the repo's; the repo's own entries are kept below it (like the permission entries of
  `.claude/settings.json`, spec 086). Every entry is kept, also one an older template had: dropping an ignore entry turns local
  data into tracked files.
- #1188: the same for `.dockerignore` (its data and secret excludes keep them out of a local image), minus the entries the
  template had at the repo's previous version: an old template exclude could hide a file the new Dockerfile copies.
- The update commit never adds a file the repo ignored before the update: such files are unstaged and named.
- The printed undo keeps files that were ignored before (a checkout of main would delete them once the branch tracked them).
- A self-hosted `runs-on` the template's `ci.yml` drops is named, with how to keep it (the CI_RUNNER variable).
"""
from __future__ import annotations

import shlex
from pathlib import Path

import yaml

from core import run

GITIGNORE = ".gitignore"
DOCKERIGNORE = ".dockerignore"
CI = ".github/workflows/ci.yml"
KEPT_HEADER = "# Kept from this repo's .gitignore by the platform update (#1173)"
TEMPLATE_RUNNER = "${{ vars.CI_RUNNER || 'ubuntu-latest' }}"


def _entries(text: str) -> list[str]:
    return [s for s in (ln.strip() for ln in text.splitlines()) if s and not s.startswith("#")]


def _header(name: str) -> str:
    return KEPT_HEADER if name == GITIGNORE else f"# Kept from this repo's {name} by the platform update (#1188)"


def merge_gitignore(project: str, template: str, name: str = GITIGNORE, skip: frozenset[str] | set[str] = frozenset()
                    ) -> tuple[str, list[str]]:
    """-> (the template's text plus the repo's entries it lacks, those entries in the repo's order). `skip`: entries not kept."""
    theirs = set(_entries(template)) | set(skip)
    kept: list[str] = []
    for entry in _entries(project):
        if entry not in theirs and entry not in kept:
            kept.append(entry)
    if not kept:
        return template, []
    body = template if not template or template.endswith("\n") else template + "\n"
    return body + ("\n" if body else "") + _header(name) + "\n" + "\n".join(kept) + "\n", kept


def merge_gitignore_file(repo: Path, before: str | None, name: str = GITIGNORE, baseline: str | None = None) -> list[str]:
    """Merge the repo's previous ignore file `name` into the one the template wrote; -> the kept entries. `baseline`: the file
    the template rendered at the repo's previous version, whose entries are the template's, not the repo's."""
    path = repo / name
    if before is None or not path.is_file():
        return []
    now = path.read_text()
    if now == before:   # the template has no such file: copier left the repo's alone
        return []
    merged, kept = merge_gitignore(before, now, name, set(_entries(baseline or "")))
    if merged != now:
        path.write_text(merged)
    return kept


def ignored_paths(repo: Path) -> set[str]:
    """What git ignores now: files, and directories (trailing `/`) that hold only ignored files."""
    out = run(["git", "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory"], cwd=repo, check=False).stdout
    return {p for p in out.split("\0") if p}


def _was_ignored(path: str, ignored: set[str]) -> bool:
    if path in ignored:
        return True
    parts = path.split("/")
    return any("/".join(parts[:i]) + "/" in ignored for i in range(1, len(parts)))


def unstage_ignored(repo: Path, ignored_before: set[str]) -> list[str]:
    """After `git add -A`: unstage every newly added file the repo ignored before the update; the files stay on disk."""
    added = run(["git", "diff", "--cached", "-z", "--name-only", "--diff-filter=A"], cwd=repo).stdout.split("\0")
    left = sorted(p for p in added if p and _was_ignored(p, ignored_before))
    for i in range(0, len(left), 500):
        run(["git", "--literal-pathspecs", "rm", "-q", "--cached", "--", *left[i:i + 500]], cwd=repo)
    return left


def left_out_note(left: list[str]) -> str:
    shown = ", ".join(left[:5]) + (f" and {len(left) - 5} more" if len(left) > 5 else "")
    return (f"left {len(left)} file(s) out of the commit that the repo's .gitignore ignored before the update: {shown}. "
            f"They stay untracked on disk; add an ignore entry for them to .gitignore so they are not committed later")


def safe_undo(repo: Path, cur: str, branch: str, created: bool) -> str:
    """Undo the update commit without deleting local data (#1173). `git checkout <cur>` would delete every file the branch tracks
    and `cur` does not, ignored local data included; `git reset --hard HEAD~1` too. Instead: drop the commit but keep the files
    (`reset --mixed`), put the changed and deleted files back (`restore`, which also restores the old .gitignore), then remove
    the files the commit added that the old .gitignore does not ignore: the template's new files. A file the old .gitignore
    ignored stays, even when a commit made before this fix tracked it. `xargs -r` runs nothing on an empty list (without a
    path, `git ls-files --others` would list every untracked file). When the update created the branch: back to `cur`, delete it."""
    steps = [f"cd {shlex.quote(str(repo))}",
             "git reset -q HEAD~1",
             "git restore .",
             ("git diff -z --name-only --diff-filter=A HEAD ORIG_HEAD | xargs -0 -r git ls-files -z --others --exclude-standard -- "
              "| xargs -0 -r rm -f --")]
    if created:
        steps += [f"git checkout -q {shlex.quote(cur)}", f"git branch -D {shlex.quote(branch)}"]
    return " && ".join(steps)


def _runs_on(text: str | None) -> list:
    try:
        jobs = (yaml.safe_load(text or "") or {}).get("jobs") or {}
    except (yaml.YAMLError, AttributeError):
        return []
    if not isinstance(jobs, dict):
        return []
    return [job.get("runs-on") for job in jobs.values() if isinstance(job, dict) and job.get("runs-on") is not None]


def dropped_runs_on(before: str | None, after: str | None) -> list:
    """The repo's own `runs-on` values (not an expression, not ubuntu-latest) that the template's ci.yml no longer has."""
    now = _runs_on(after)
    if not now or before == after:
        return []
    dropped: list = []
    for value in _runs_on(before):
        if isinstance(value, str) and ("${{" in value or value == "ubuntu-latest"):
            continue
        if value not in now and value not in dropped:
            dropped.append(value)
    return dropped


def _label(value) -> str:
    if isinstance(value, list):
        named = [str(v) for v in value if str(v) != "self-hosted"]
        return named[-1] if named else "self-hosted"
    return str(value)


def runs_on_note(dropped: list, after: str | None) -> str:
    shown = ", ".join(f"runs-on: {v if isinstance(v, str) else '[' + ', '.join(map(str, v)) + ']'}" for v in dropped)
    hook = "vars.CI_RUNNER" in (after or "")
    how = (f"its jobs now run on {TEMPLATE_RUNNER}; keep your runner with "
           f"gh variable set CI_RUNNER --body {shlex.quote(_label(dropped[0]))} (docs/self-hosted-runners.md)") if hook else \
          "re-add your runner in a workflow file of your own in .github/workflows/"
    return f"the template's ci.yml dropped your {shown}: {how}"
