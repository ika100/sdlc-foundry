"""Spec 266 acceptance tests: fixtures shared by the `test_266_*` files (not a test file).

The world is the land world of spec 171 (a bare `origin.git` for GitHub, a `gh` stub that answers from real git state). On top of it,
the feature branch carries a plan whose tasks t1 (file `f.txt`) and t2 (file `work.txt`) are done, and `main` moves under it.
Nothing here reaches GitHub or the network. Names the contract adds (`replan-land`, `land_replan` in the ship state) are only
reached through `cplat.main` and the ship state file, so a missing behaviour fails the test that asks for it.
"""
from __future__ import annotations

import re
import subprocess

import yaml

import cplat
import ship
import spec
from land171_world import BRANCH, PR_URL, git

SPEC_ID = "007-price-alerts"
SPEC_DIR = f"docs/specs/{SPEC_ID}"
MAIN_F = "one\nmain line\nthree\n"
FEATURE_F = "one\nfeature line\nthree\n"

PLAN = """---
spec_id: 007-price-alerts
shape: service-python
spec_hash: {hash}
tasks:
  - {{id: t1, title: model, files: [f.txt], covers: [AC-007.1], parallel_safe: true, depends_on: [], done: true}}
  - {{id: t2, title: hook, files: [work.txt], covers: [AC-007.2], parallel_safe: true, depends_on: [], done: true}}
---

## t1 — model
"""

MARKERS = r"^(<<<<<<<|=======|>>>>>>>)"


def commit_all(repo, msg: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", msg)


def feature_commit(world, files: dict[str, str], msg: str) -> None:
    """A commit on the PR branch, pushed (the PR head moves with it)."""
    for name, text in files.items():
        p = world.repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    commit_all(world.repo, msg)
    git(world.repo, "push", "-q", "origin", BRANCH)


def planned(world) -> None:
    """The feature branch holds a plan with t1 (f.txt) and t2 (work.txt) done."""
    d = world.repo / SPEC_DIR
    (d / "plan.md").write_text(PLAN.format(hash=spec.read(d).ac_hash()))
    commit_all(world.repo, "chore(plan): tasks done")
    git(world.repo, "push", "-q", "origin", BRANCH)


def conflict_in_f(world) -> None:
    """t1 changed f.txt on the branch (`merge(t1)`), and main changed the same line: a conflict no resolution settles."""
    planned(world)
    feature_commit(world, {"f.txt": FEATURE_F}, "merge(t1): the f edit")
    world.other_commit({"f.txt": MAIN_F})


def conflict_in_unowned(world) -> None:
    """A conflict in extra.txt, which no task lists and no commit subject names."""
    world.other_commit({"extra.txt": "base\n"}, "main adds extra")
    planned(world)
    git(world.repo, "fetch", "-q", "origin")
    git(world.repo, "merge", "-q", "--no-edit", "origin/main")
    git(world.repo, "push", "-q", "origin", BRANCH)
    feature_commit(world, {"extra.txt": "feature\n"}, "feat: an extra edit")
    world.other_commit({"extra.txt": "main\n"}, "main edits extra")


def is_ancestor(repo, a: str, b: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", a, b], cwd=repo, capture_output=True).returncode == 0


def clean_checkout(world) -> None:
    assert git(world.repo, "status", "--porcelain", "--untracked-files=no") == ""
    assert subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=world.repo, capture_output=True).returncode != 0


def land(world, capsys):
    capsys.readouterr()
    rc = world.land("ship")
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def build(world, capsys, sub: str, *args: str):
    capsys.readouterr()
    rc = cplat.main(["component", "build", sub, SPEC_ID, *args, "--repo", str(world.repo)])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def tasks(repo) -> dict[str, dict]:
    text = (repo / SPEC_DIR / "plan.md").read_text()
    return {t["id"]: t for t in yaml.safe_load(text.split("---\n", 2)[1])["tasks"]}


def state(world) -> dict:
    return ship.load_state(world.repo)


def back_line(paths: str) -> str:
    return f"back to build: {PR_URL} conflicts with main in {paths}; re-plan of the tasks that touch them"


def go_back(world, capsys) -> None:
    rc, out, err = land(world, capsys)
    assert rc == 3, out + err


def start_replan(world, capsys):
    go_back(world, capsys)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    return out


def architect(world, new_files: str = "files: [f.txt, notes.txt]") -> None:
    """The architect's re-plan: t1 now also lists notes.txt."""
    p = world.repo / SPEC_DIR / "plan.md"
    text = p.read_text()
    assert "files: [f.txt]" in text
    p.write_text(text.replace("files: [f.txt]", new_files, 1))


def replanned(world, capsys):
    start_replan(world, capsys)
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    return out


def lines_of(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.strip()]


def has_markers(world, rev: str) -> bool:
    res = subprocess.run(["git", "--git-dir", str(world.bare), "grep", "-lE", MARKERS, rev], capture_output=True, text=True)
    return res.returncode == 0


def task_ids(text: str) -> list[str]:
    return re.findall(r"^REOPENED (\S+):", text, re.M)
