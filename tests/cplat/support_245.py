"""Spec 245 builders (not a test module): git repos with a roadmap and specs, and a runner for `cplat`.

The new module `cplat.roadmap` is reached lazily by the tests, so that a missing module fails the test that needs it and nothing else."""
import json
import os
import re
import stat
import subprocess
from pathlib import Path

import waiting

GITOPS_ANSWERS = "_src_path: https://github.com/ika100/sdlc-foundry/templates/gitops-app\n"

ROADMAP = """# Roadmap of the shop

A paragraph about the shop that the reader ignores.

## Now

- **offline-mode**: tasks can be edited without a connection
  Open: sync on every edit or on reconnect
- **a-second**: a goal that sorts before its predecessor

## Next

- **reminders**: an e-mail the morning a task is due

## Later

- **shared-boards**: several users work on one board

## Done

- **postgres-storage**: tasks survive restarts
"""


def get(obj, key):
    """A field of a parsed item, section or roadmap, whether the module returns a dict or an object."""
    return obj[key] if isinstance(obj, dict) else getattr(obj, key)


def spec_md(sid, title, status="draft", roadmap=None, shape=None, priority="P1", parent=None):
    num = sid.split("-", 1)[0]
    front = [f"spec_id: {sid}", f"title: {title}", f"status: {status}", f"priority: {priority}"]
    if shape:
        front.append(f"shape: {shape}")
    if parent:
        front.append(f"parent: {parent}")
    if roadmap is not None:
        front.append(f"roadmap: {roadmap}")
    return ("---\n" + "\n".join(front) + f"\n---\n\n# {num} - {title}\n\n## Problem\n\nSomething.\n\n## Acceptance criteria\n\n"
            f"- **AC-{num}.1** Given a thing, when it runs, then it works.\n\n## Non-goals\n\n- None\n\n## Open questions\n\nNone.\n\n"
            "## Changelog\n\n- 2026-11-01 created\n")


def git(path, *args):
    p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.t", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false",
                        "-C", str(path), *args], capture_output=True, text=True)
    assert p.returncode == 0, f"git {' '.join(args)}: {p.stderr}"
    return p.stdout.strip()


class Repo:
    """A local git repo on `main` without a remote (the view reads the local default branch and the local tags)."""

    def __init__(self, path: Path, gitops=False):
        self.path = path
        path.mkdir(parents=True)
        git(path, "init", "-q", "-b", "main")
        (path / "README.md").write_text("x\n")
        if gitops:
            (path / ".copier-answers.yml").write_text(GITOPS_ANSWERS)
        self.commit("init")
        self.shape = "gitops-app" if gitops else None

    def write(self, rel, text):
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit(self, msg="c"):
        git(self.path, "add", "-A")
        git(self.path, "commit", "-q", "--allow-empty", "-m", msg)

    def spec(self, sid, title, status="draft", roadmap=None, priority="P1"):
        self.write(f"docs/specs/{sid}/spec.md", spec_md(sid, title, status, roadmap, self.shape, priority))

    def set_status(self, sid, status):
        f = self.path / "docs" / "specs" / sid / "spec.md"
        f.write_text(re.sub(r"^status: .*$", f"status: {status}", f.read_text(), count=1, flags=re.M))

    def plan(self, sid, repos):
        rows = "".join(f"  - {{id: {r}, status: {s}}}\n" for r, s in repos)
        self.write(f"docs/plan/{sid}.md", f"---\nplan_id: {sid}\nspec: {sid}\nstatus: draft\nrepos:\n{rows}---\n\n# Plan\n")

    def tag(self, name):
        git(self.path, "tag", name)

    def switch(self, branch):
        git(self.path, "switch", "-q", "-c", branch)

    def fingerprint(self):
        """The working files, the refs and the index state: what a read-only command must leave as it is."""
        files = {str(p.relative_to(self.path)): p.read_bytes() for p in sorted(self.path.rglob("*")) if p.is_file() and ".git" not in p.parts}
        refs = sorted(str(p.relative_to(self.path)) for p in (self.path / ".git" / "refs").rglob("*") if p.is_file())
        return (files, refs, git(self.path, "for-each-ref"), git(self.path, "rev-parse", "HEAD"), git(self.path, "status", "--porcelain"),
                (self.path / ".git" / "FETCH_HEAD").exists())


def release_repo(tmp_path) -> Repo:
    """A repo with releases. On `feature/x`, with `main` ahead in status:

    offline-mode (Now): 001 draft, 002 approved, 003 building, 004 merged (done on main, in no tag), 007 done on the branch only,
    006 superseded. reminders (Next): 005 released in v1.1.0 (done in v1.1.0 and v1.2.0, not in v1.0.0). shared-boards (Later): no spec.
    postgres-storage (Done): 008 merged, in no tag. 009 names `theming`, which is no item."""
    r = Repo(tmp_path / "shop")
    r.write("docs/roadmap.md", ROADMAP)
    r.spec("001-draft-one", "Draft one", "draft", "offline-mode")
    r.spec("002-approved-one", "Approved one", "approved", "offline-mode")
    r.spec("003-building-one", "Building one", "building", "offline-mode")
    r.spec("004-merged-one", "Merged one", "building", "offline-mode")
    r.spec("005-reminder-schedule", "Reminder schedule", "building", "reminders")
    r.spec("006-gone", "Gone", "superseded", "offline-mode")
    r.spec("007-not-merged", "Not merged", "approved", "offline-mode")
    r.spec("008-pg-index", "Pg index", "building", "postgres-storage")
    r.spec("009-dark-mode", "Dark mode", "draft", "theming")
    r.commit("specs")
    r.tag("v1.0.0")
    r.set_status("005-reminder-schedule", "done")
    r.commit("reminders done")
    r.tag("v1.1.0")
    r.commit("more work")
    r.tag("v1.2.0")
    r.set_status("004-merged-one", "done")
    r.set_status("008-pg-index", "done")
    r.commit("merged, not released")
    r.tag("v1.3.0-rc1")      # not a release tag
    r.tag("nightly")
    r.switch("feature/x")
    r.set_status("007-not-merged", "done")
    r.commit("done on the branch")
    return r


def run_cli(capsys, *argv):
    """`cplat <argv>` through its main; (exit code, stdout, stderr). A missing command or module gives a non-zero code."""
    import cplat
    capsys.readouterr()
    try:
        rc = cplat.main(list(argv))
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    out = capsys.readouterr()
    return rc, out.out, out.err


def roadmap_cli(capsys, repo, *extra):
    return run_cli(capsys, "roadmap", "--repo-dir", str(repo.path if isinstance(repo, Repo) else repo), *extra)


def roadmap_json(capsys, repo):
    rc, out, err = roadmap_cli(capsys, repo, "--json")
    assert rc == 0, (out, err)
    return json.loads(out)


def items(doc):
    """{item id: item} over every section of a `--json` view."""
    return {i["id"]: i for s in doc["sections"] for i in s["items"]}


def spec_states(item):
    return {s["id"]: s["state"] for s in item["specs"]}


def forbid_gh(tmp_path, monkeypatch) -> Path:
    """A `gh` on PATH that records a call in the returned marker file: a read-only, offline command never makes one."""
    bin_dir = tmp_path / "ghbin"
    bin_dir.mkdir(exist_ok=True)
    marker = tmp_path / "gh-was-called"
    script = bin_dir / "gh"
    script.write_text(waiting.with_prelude(f"#!/bin/sh\necho called >> {marker}\nexit 1\n"))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return marker
