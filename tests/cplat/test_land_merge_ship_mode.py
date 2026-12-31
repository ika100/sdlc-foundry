"""Spec 295 acceptance tests: the catch-up of a ship's land (AC-295.2) and what stays for every other land (AC-295.7).

The world is the land world of spec 171 (a bare repository for GitHub, a `gh` stub). The stub brings a branch up to date unless it
conflicts, so `refuse_update` makes GitHub refuse the update the way it does when a branch fell behind inside the merge lock.
"""
import re
import subprocess

import pytest

import land_merge
import merge_lock
from land171_world import BRANCH, PR_URL, make_world
from support_266 import SPEC_ID, back_line, clean_checkout, conflict_in_f, is_ancestor, land, state

PHRASE = "rebase is a human decision"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def refuse_update(monkeypatch) -> None:
    """GitHub refuses `gh pr update-branch` for a reason that is no conflict of git."""
    real = merge_lock.run

    def run(cmd, **kw):
        if list(cmd)[:3] == ["gh", "pr", "update-branch"]:
            return subprocess.CompletedProcess(cmd, 1, "", "Head branch is out of date: the update was refused")
        return real(cmd, **kw)
    monkeypatch.setattr(merge_lock, "run", run)


def main_moves_during_the_wait(world, then=None) -> None:
    """After the first check poll of the land: main moves, and `then` (if any) changes the checkout."""
    def move():
        world.other_commit({"other.txt": "main moved\n"})
        if then:
            then()
    world.after_checks(move, nth=1)


# ---------------- AC-295.2: a branch that fell behind inside the merge lock ----------------

def test_no_mode_but_a_ships_land_is_ship_mode():  # AC-295.2
    for mode in (land_merge.CATCH_UP, land_merge.RELEASE, land_merge.REMOTE):
        assert getattr(mode, "ship", "no such field") is False


def test_for_spec_marks_a_ships_land_as_ship_mode(world):  # AC-295.2
    assert getattr(land_merge.for_spec(world.repo, SPEC_ID), "ship", None) is True
    assert getattr(land_merge.for_spec(world.repo, None), "ship", None) is True


def test_a_refused_update_with_a_conflict_goes_back_to_the_build_naming_the_paths(world, capsys, monkeypatch):  # AC-295.2
    conflict_in_f(world)
    refuse_update(monkeypatch)
    head = world.pr_head()
    rc, out, err = land(world, capsys)
    assert rc == 3, out + err
    assert out.rstrip().splitlines()[-1] == back_line("f.txt")
    assert PHRASE not in out + err and world.events("merged") == []
    assert state(world)["phase"] == "build" and state(world)["land_replan"]["paths"] == ["f.txt"]
    assert world.pr_head() == head
    clean_checkout(world)


def test_a_refused_update_with_a_clean_trial_merges_main_pushes_without_force_and_lands(world, capsys, monkeypatch):  # AC-295.2
    refuse_update(monkeypatch)
    main_moves_during_the_wait(world, then=lambda: world.local_commit("local.txt", "local\n", "wip: local work"))
    rc, out, err = land(world, capsys)
    assert rc == 0, out + err
    assert PHRASE not in out + err
    [merged] = world.events("merged")
    assert world.bare_git("show", f"{merged['head']}:other.txt") == "main moved"          # main was merged into the branch
    assert world.bare_git("show", f"{merged['head']}:local.txt") == "local"               # the push carried the local commit
    assert is_ancestor(world.bare, world.pre, merged["head"])                             # a fast-forward of the PR head, no rewrite
    assert "back to build" not in out


def test_a_branch_that_already_contains_main_is_pushed_and_lands(world, capsys, monkeypatch):  # AC-295.2
    refuse_update(monkeypatch)

    def merge_main_locally():
        subprocess.run(["git", "fetch", "-q", "origin"], cwd=world.repo, check=True)
        subprocess.run(["git", "merge", "-q", "--no-edit", "origin/main"], cwd=world.repo, check=True)
    main_moves_during_the_wait(world, then=merge_main_locally)
    rc, out, err = land(world, capsys)
    assert rc == 0, out + err
    assert PHRASE not in out + err
    [merged] = world.events("merged")
    assert world.bare_git("show", f"{merged['head']}:other.txt") == "main moved"
    assert re.search(rf"pushed \d+ local commit\(s\) of {re.escape(BRANCH)} that already contain main", out), out


def test_a_catch_up_that_cannot_start_names_why_and_never_says_rebase(world, capsys, monkeypatch):  # AC-295.2
    refuse_update(monkeypatch)
    main_moves_during_the_wait(world, then=lambda: (world.repo / "f.txt").write_text("changed, not committed\n"))
    rc, out, err = land(world, capsys)
    assert rc == 1, out + err
    assert "could not be brought up to main" in out + err and "uncommitted changes" in out + err
    assert PHRASE not in out + err and world.events("merged") == []


def dispatcher_land(world, monkeypatch) -> dict:
    """`cplat dispatch land` of a local ship unit (the unit file is a dict in memory, as in test_dispatch_land_ship_unit.py)."""
    import dispatch_units as du
    rec = {"unit": "u1", "kind": "ship", "pr": PR_URL, "worktree": str(world.repo), "status": "landing"}
    monkeypatch.setattr(du.ds, "worktree_path", lambda slug, key: world.repo)
    monkeypatch.setattr(du.ds, "read_unit", lambda wt: rec)
    monkeypatch.setattr(du, "update_unit", lambda wt, fn: fn(rec))
    rec["rc"] = du.land(world.repo, "acme/shop-api", "u1")
    return rec


def test_the_dispatchers_land_goes_back_to_the_build_after_a_refused_update(world, capsys, monkeypatch):  # AC-295.2
    conflict_in_f(world)
    refuse_update(monkeypatch)
    rec = dispatcher_land(world, monkeypatch)
    out = capsys.readouterr()
    assert rec["rc"] == 3 and rec["landed"] == "back-to-build" and rec["landed_summary"] == back_line("f.txt")
    assert PHRASE not in rec["landed_summary"] + out.out + out.err
    assert state(world)["phase"] == "build" and world.events("merged") == []


def test_the_dispatchers_land_merges_main_and_lands_after_a_refused_update_with_a_clean_trial(world, capsys, monkeypatch):  # AC-295.2
    refuse_update(monkeypatch)
    main_moves_during_the_wait(world, then=lambda: world.local_commit("local.txt", "local\n", "wip: local work"))
    rec = dispatcher_land(world, monkeypatch)
    out = capsys.readouterr()
    assert rec["rc"] == 0 and rec["landed"] == "merged", rec
    assert PHRASE not in rec.get("landed_summary", "") + out.out + out.err
    [merged] = world.events("merged")
    assert world.bare_git("show", f"{merged['head']}:other.txt") == "main moved"
    assert world.bare_git("show", f"{merged['head']}:local.txt") == "local"


# ---------------- AC-295.7: what stays (guard) ----------------

def test_pr_wait_merge_outside_a_ship_keeps_its_stop_word_for_a_refused_update(world, capsys, monkeypatch):  # AC-295.7
    refuse_update(monkeypatch)
    main_moves_during_the_wait(world, then=lambda: (world.repo / "f.txt").write_text("changed, not committed\n"))
    capsys.readouterr()
    rc = world.land("pr")
    cap = capsys.readouterr()
    assert rc == 1, cap.out + cap.err
    assert "human decision" in cap.err and "could not be brought up" not in cap.out + cap.err
    assert world.events("merged") == [] and "land_replan" not in state(world)


def test_pr_wait_merge_outside_a_ship_does_not_go_back_to_build_for_a_conflict(world, capsys, monkeypatch):  # AC-295.7
    conflict_in_f(world)
    refuse_update(monkeypatch)
    capsys.readouterr()
    rc = world.land("pr")
    cap = capsys.readouterr()
    assert rc == 1 and PHRASE in cap.err and "f.txt" in cap.err
    assert "back to build" not in cap.out + cap.err and "land_replan" not in state(world)
