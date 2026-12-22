"""Spec 254 acceptance tests: a land that never touches the checkout (AC-254.4) and the merge of the base the join uses (AC-254.6).

`land_merge.REMOTE`, `cleanup(local=)`, `merge_base_into` and `pr.wait(before_merge=)`, driven on the gh stub world of land171_world.py
as test_land_merge_unit does.
"""
import pytest

import land_merge
import pr as prmod
import ship
from core import run
from land171_world import BRANCH, PR_URL, git, make_world

SPEC_DIR = "docs/specs/007-price-alerts/"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def land_remote(world):
    watch = ship.CheckWatch(world.repo, PR_URL, 300)
    rounds = land_merge.Rounds()
    status, cs, failed, lines = land_merge.wait_green(world.repo, PR_URL, watch, 900, 1, rounds, run, mode=land_merge.REMOTE)
    assert status == "green"
    out = land_merge.settle(world.repo, PR_URL, watch, 900, 1, rounds, run, mode=land_merge.REMOTE)
    out.lines = lines + out.lines
    return out


def test_the_remote_mode_catches_up_but_never_touches_the_checkout_ac_254_4():  # AC-254.4
    assert land_merge.REMOTE.catch_up is True and land_merge.REMOTE.local is False
    assert land_merge.CATCH_UP.local is True and land_merge.RELEASE.local is True


def test_a_remote_land_merges_and_deletes_the_remote_branch_but_no_local_step_runs_ac_254_4(world):  # AC-254.4
    head = git(world.repo, "rev-parse", "HEAD")
    out = land_remote(world)
    assert out.status == "merged" and out.sha == world.main_tip()
    assert world.bare_git("branch", "--list", BRANCH) == ""                         # the remote branch is gone
    assert git(world.repo, "branch", "--show-current") == BRANCH                    # no switch
    assert git(world.repo, "branch", "--list", BRANCH) != ""                        # no local branch deletion
    assert git(world.repo, "rev-parse", "HEAD") == head                             # no pull
    assert not any("local main" in ln or "switching" in ln for ln in out.lines)


def test_cleanup_without_the_local_steps_deletes_only_the_remote_branch_ac_254_4(world):  # AC-254.4
    land_merge.merge(world.repo, PR_URL, world.pr_head(), run)
    world.configure(pr={"state": "MERGED"})
    lines = land_merge.cleanup(world.repo, PR_URL, run, local=False)
    assert world.bare_git("branch", "--list", BRANCH) == ""
    assert git(world.repo, "branch", "--show-current") == BRANCH and git(world.repo, "branch", "--list", BRANCH) != ""
    assert not any("local" in ln for ln in lines)


def test_a_conflict_the_land_would_regenerate_in_the_checkout_stops_a_remote_land_ac_254_4(world):  # AC-254.4
    world.feature_adds_spec(199)
    world.other_adds_spec(108)
    head = git(world.repo, "rev-parse", "HEAD")
    with pytest.raises(land_merge.Unresolvable) as e:
        land_remote(world)
    assert "does not touch the checkout" in str(e.value)
    assert git(world.repo, "rev-parse", "HEAD") == head and git(world.repo, "status", "--porcelain") == ""


def test_wait_of_an_already_merged_pr_in_remote_mode_leaves_the_checkout_alone_ac_254_4(world):  # AC-254.4
    land_merge.merge(world.repo, PR_URL, world.pr_head(), run)
    world.configure(pr={"state": "MERGED"})
    ok, lines = prmod.wait(world.repo, PR_URL, True, 900, 1, 300, mode=land_merge.REMOTE)
    assert ok and git(world.repo, "branch", "--show-current") == BRANCH and git(world.repo, "branch", "--list", BRANCH) != ""
    assert world.bare_git("branch", "--list", BRANCH) == ""


def test_wait_passes_before_merge_to_the_land_and_a_refusal_merges_nothing_ac_254_4(world):  # AC-254.4
    ok, lines = prmod.wait(world.repo, PR_URL, True, 900, 1, 300, mode=land_merge.REMOTE,
                           before_merge=lambda: (False, ["STOPPED: spec changed"]))
    assert not ok and "STOPPED: spec changed" in lines and world.events("merge-attempt") == []


# ---------------- merge_base_into (AC-254.6) ----------------

def fetch(world):
    git(world.repo, "fetch", "-q", "origin", "main")


def test_merge_base_into_merges_the_base_as_a_signed_off_merge_commit_ac_254_6(world):  # AC-254.6
    world.other_commit({"g.txt": "from main\n"})
    fetch(world)
    mine = git(world.repo, "rev-parse", "HEAD")
    lines = land_merge.merge_base_into(world.repo, "origin/main", run, label=BRANCH)
    assert lines and (world.repo / "g.txt").read_text() == "from main\n"
    assert git(world.repo, "rev-list", "--parents", "-n1", "HEAD").split()[1:] == [mine, git(world.repo, "rev-parse", "origin/main")]
    assert "Signed-off-by:" in git(world.repo, "log", "-1", "--format=%B")


def test_merge_base_into_with_the_base_already_in_the_branch_does_nothing_ac_254_6(world):  # AC-254.6
    fetch(world)
    head = git(world.repo, "rev-parse", "HEAD")
    assert land_merge.merge_base_into(world.repo, "origin/main", run, label=BRANCH) == [f"{BRANCH} already contains origin/main"]
    assert git(world.repo, "rev-parse", "HEAD") == head


def conflict_on_the_spec(world):
    p = world.repo / SPEC_DIR / "spec.md"
    world.other_commit({SPEC_DIR + "spec.md": p.read_text().replace("Traders miss moves.", "Main says this.")})
    p.write_text(p.read_text().replace("Traders miss moves.", "The branch says this."))
    git(world.repo, "commit", "-qam", "branch edits the spec")
    fetch(world)


def test_merge_base_into_keeps_the_branchs_side_of_the_named_folder_ac_254_6(world):  # AC-254.6
    conflict_on_the_spec(world)
    land_merge.merge_base_into(world.repo, "origin/main", run, label=BRANCH, keep_ours=(SPEC_DIR,))
    assert "The branch says this." in (world.repo / SPEC_DIR / "spec.md").read_text()
    assert git(world.repo, "status", "--porcelain") == ""
    assert len(git(world.repo, "rev-list", "--parents", "-n1", "HEAD").split()) == 3


def test_merge_base_into_aborts_on_any_other_conflict_ac_254_6(world):  # AC-254.6
    world.other_commit({"f.txt": "one\nmain line\nthree\n"})
    (world.repo / "f.txt").write_text("one\nfeature line\nthree\n")
    git(world.repo, "commit", "-qam", "feat: edit f")
    fetch(world)
    head = git(world.repo, "rev-parse", "HEAD")
    with pytest.raises(land_merge.Unresolvable) as e:
        land_merge.merge_base_into(world.repo, "origin/main", run, label=BRANCH, keep_ours=(SPEC_DIR,))
    assert "f.txt" in str(e.value) and BRANCH in str(e.value)
    assert git(world.repo, "rev-parse", "HEAD") == head and git(world.repo, "status", "--porcelain") == ""


def test_regenerate_keeps_its_behaviour_on_top_of_merge_base_into_ac_254_14(world):  # AC-254.14  (guard)
    world.feature_adds_spec(199)
    world.other_adds_spec(108)
    watch = ship.CheckWatch(world.repo, PR_URL, 300)
    [line] = land_merge.regenerate(world.repo, PR_URL, watch, land_merge.Rounds(), run)
    assert line and world.bare_git("branch", "--list", BRANCH) != ""
