"""#1488: a pull request GitHub merged during `cplat pr wait --merge` (auto-merge) ends the wait as merged; nothing is pushed."""
import pytest

from land171_world import git, make_world


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def auto_merge(world):
    """GitHub's auto-merge squashes the pull request into main while its checks run: the branch is now behind main."""
    head = world.pr_head()
    tree = world.bare_git("rev-parse", f"{head}^{{tree}}")
    squash = world.bare_git("commit-tree", tree, "-p", world.main_tip(), "-m", "feat(alerts): price alerts (#7)")
    world.bare_git("update-ref", "refs/heads/main", squash)
    world.configure(pr={"state": "MERGED", "mergeCommit": {"oid": squash}})
    return squash


@pytest.mark.parametrize("entry", ["pr", "ship"])
def test_a_pr_auto_merged_while_its_checks_ran_is_merged_without_a_push(world, capsys, entry):
    world.configure(checks={"default": ["pending", "pass"]})
    world.after_checks(lambda: auto_merge(world))
    code = world.land(entry)
    out = capsys.readouterr()
    assert code == 0, out
    assert world.events("update-branch") == [] and world.events("merge-attempt") == []
    assert "commit (merge)" not in git(world.repo, "reflog")       # no merge of main into the merged branch
    assert "was merged on GitHub already" in out.out and "ERROR" not in out.err


def test_settle_reports_the_merge_commit_of_an_already_merged_pr(world):
    import land_merge
    import ship
    from core import run
    from land171_world import PR_URL
    sha = auto_merge(world)
    watch = ship.CheckWatch(world.repo, PR_URL, 300)
    out = land_merge.settle(world.repo, PR_URL, watch, 900, 1, land_merge.Rounds(), run)
    assert (out.status, out.sha) == ("merged", sha)
    assert world.events("update-branch") == [] and world.events("merge-attempt") == []
