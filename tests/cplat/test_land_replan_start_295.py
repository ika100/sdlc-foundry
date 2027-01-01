"""Spec 295 acceptance tests: the start of a land re-plan fixes what it can and stops once for the rest (AC-295.3 to AC-295.5).

The world is the land world of spec 171 with the plan of spec 266 (support_266.py); `replan-land` is called through `cplat.main`.
The answer to the stop is spec 266's (test_266_answer.py): the stop is recorded as phase `land`, land re-plan `stopped`, cause `decision`.
"""
import json
import pathlib
import re

import pytest

import dispatch_world
import land_replan
import ship
from land171_world import BRANCH, git, make_world
from support_266 import (SPEC_DIR, build, clean_checkout, commit_all, conflict_in_f, feature_commit, go_back, is_ancestor, state,
                         stopped_spec, tasks)

PLAN_MD = f"{SPEC_DIR}/plan.md"
COULD_NOT_START = "the land re-plan could not start:"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def local_commit(world, files: dict[str, str], msg: str) -> str:
    """A commit on the PR branch that is not pushed."""
    for name, text in files.items():
        (world.repo / name).write_text(text)
    commit_all(world.repo, msg)
    return git(world.repo, "rev-parse", "HEAD")


def remote_commit(world, files: dict[str, str], msg: str) -> str:
    """Someone else pushes a commit to the PR branch (from another clone)."""
    other = world.other
    git(other, "config", "user.name", "Other")
    git(other, "config", "user.email", "other@example.test")
    git(other, "fetch", "-q", "origin", BRANCH)
    git(other, "checkout", "-q", "-B", BRANCH, f"origin/{BRANCH}")
    for name, text in files.items():
        (other / name).write_text(text)
    commit_all(other, msg)
    git(other, "push", "-q", "origin", BRANCH)
    return world.pr_head()


def pending(world, capsys) -> None:
    conflict_in_f(world)
    go_back(world, capsys)


def stop_lines(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]


# ---------------- AC-295.3: another branch, a diverged branch ----------------

def test_a_clean_checkout_on_another_branch_is_switched_to_the_ships_branch(world, capsys):  # AC-295.3
    pending(world, capsys)
    git(world.repo, "checkout", "-q", "-b", "scratch")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert out.splitlines()[0].startswith("LAND RE-PLAN ") and "REOPENED t1: f.txt" in out
    assert git(world.repo, "branch", "--show-current") == BRANCH
    assert state(world)["land_replan"]["state"] == "pending"


def test_a_diverged_branch_is_joined_by_a_merge_without_force_or_rebase(world, capsys):  # AC-295.3
    pending(world, capsys)
    mine = local_commit(world, {"local.txt": "local\n"}, "wip: local")
    theirs = remote_commit(world, {"remote.txt": "remote\n"}, "chore: remote")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert out.splitlines()[0].startswith("LAND RE-PLAN ") and "STOPPED" not in out
    assert is_ancestor(world.repo, mine, "HEAD") and is_ancestor(world.repo, theirs, "HEAD")     # both kept: no rebase, no reset
    assert (world.repo / "local.txt").exists() and (world.repo / "remote.txt").exists()
    assert world.pr_head() == theirs                                                              # nothing pushed


def test_a_diverged_branch_whose_merge_conflicts_stops_naming_the_paths(world, capsys):  # AC-295.3
    pending(world, capsys)
    mine = local_commit(world, {"shared.txt": "local\n"}, "wip: local")
    theirs = remote_commit(world, {"shared.txt": "remote\n"}, "chore: remote")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 4, out + err
    [stop] = stop_lines(out)
    assert stop.startswith(f"STOPPED: {COULD_NOT_START}") and "shared.txt" in stop
    assert f"{BRANCH} and origin/{BRANCH} have diverged" in stop
    assert git(world.repo, "rev-parse", "HEAD") == mine and world.pr_head() == theirs
    clean_checkout(world)                                                                         # the merge is aborted
    st = state(world)
    assert st["phase"] == "land" and st["cause"] == "decision" and st["land_replan"]["state"] == "stopped"


# ---------------- AC-295.4: uncommitted changes ----------------

def test_uncommitted_changes_are_saved_on_a_local_ref_and_the_re_plan_starts(world, capsys):  # AC-295.4
    pending(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    pr_head = world.pr_head()
    (world.repo / "work.txt").write_text("edited, not committed\n")
    (world.repo / ".copier-answers.yml").write_text("edited: yes\n")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    [line] = [ln for ln in out.splitlines() if ln.startswith("SET ASIDE ")]
    m = re.fullmatch(r"SET ASIDE 2 changed files to (refs/cplat/set-aside/\S+)", line)
    assert m, line
    ref = m.group(1)
    assert git(world.repo, "rev-parse", f"{ref}^") == head                                        # one commit on top of the head
    assert git(world.repo, "show", f"{ref}:work.txt") == "edited, not committed"
    assert git(world.repo, "status", "--porcelain", "--untracked-files=no").split() == ["M", PLAN_MD]
    assert (world.repo / "work.txt").read_text() == "t2 work\n"
    assert any(ln.startswith("LAND RE-PLAN ") for ln in out.splitlines())
    assert git(world.repo, "stash", "list") == ""                                                 # never the shared stash
    assert git(world.bare, "for-each-ref", "refs/cplat") == "" and world.pr_head() == pr_head     # never pushed


# ---------------- AC-295.5: any other reason stops once ----------------

def relayout_plan(world) -> None:
    """The committed plan in a layout `replan-land` cannot edit: the id of t1 is not on the line that starts its entry."""
    p = world.repo / PLAN_MD
    text = p.read_text()
    head, _, rest = text.partition("tasks:\n")
    body, _, tail = rest.partition("---\n")
    rows = ("  - title: model\n    id: t1\n    files: [f.txt]\n    covers: [AC-007.1]\n    parallel_safe: true\n"
            "    depends_on: []\n    done: true\n"
            "  - title: hook\n    id: t2\n    files: [work.txt]\n    covers: [AC-007.2]\n    parallel_safe: true\n"
            "    depends_on: []\n    done: true\n")
    p.write_text(head + "tasks:\n" + rows + "---\n" + tail)
    feature_commit(world, {}, "chore(plan): another layout")


def test_a_layout_it_cannot_edit_stops_once_with_the_condition_named(world, capsys):  # AC-295.5
    conflict_in_f(world)
    relayout_plan(world)
    go_back(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 4, out + err
    [stop] = stop_lines(out)
    assert stop.startswith(f"STOPPED: {COULD_NOT_START}") and "plan.md" in stop
    st = state(world)
    assert st["phase"] == "land" and st["cause"] == "decision" and st["escalated"].startswith(COULD_NOT_START)
    assert st["land_replan"]["state"] == "stopped"
    assert git(world.repo, "rev-parse", "HEAD") == head
    clean_checkout(world)
    assert tasks(world.repo)["t1"]["done"] is True


def test_a_re_plan_without_ship_state_stops_with_the_same_prefix(world, capsys):  # AC-295.5
    pending(world, capsys)
    ship.state_path(world.repo).unlink()
    rc, out, err = build(world, capsys, "replan-land")
    assert rc != 0
    assert f"{COULD_NOT_START} " in out + err and "no pending land re-plan" in out + err


@pytest.fixture()
def dispatch(tmp_path, monkeypatch):
    """The dispatcher world of spec 167 (test_266_answer.py), under a name of its own: `world` is the land world here."""
    w = dispatch_world.World(tmp_path, monkeypatch)
    yield w
    w.close()


def test_the_answer_to_the_could_not_start_stop_goes_on_from_build(dispatch):  # AC-295.5
    sid = stopped_spec(dispatch, reason="escalated: which way?", phase="land")
    wt = dispatch.worktree("spec-007")
    ship_path = pathlib.Path(dispatch_world.git(wt, "rev-parse", "--absolute-git-dir")) / "cplat-ship.json"
    ship_path.write_text(json.dumps({"spec": sid, "phase": "build", "branch": "feature/007", "pr": "#7",
                                     "land_replan": {"count": 0, "state": "pending", "pr": "#7", "paths": ["f.txt"]}}))
    (wt / "docs" / "specs" / sid / "plan.md").unlink()                                   # a plan the re-plan cannot start from
    rc, lines = land_replan.begin(wt, sid)
    assert rc == 4 and len(lines) == 1 and lines[0].startswith(f"STOPPED: {COULD_NOT_START}"), lines
    st = json.loads(ship_path.read_text())
    assert st["phase"] == "land" and st["land_replan"]["state"] == "stopped"
    r = dispatch.run("answer", "spec-7", "--answer", "go ahead")
    assert r.rc == 0, r
    assert "answered: spec 007; it goes on from build (re-plan after a land conflict)" in r.lines, r
    st = json.loads(ship_path.read_text())
    assert st["phase"] == "build" and st["land_replan"]["count"] == 0 and st["land_replan"]["state"] == "pending"
