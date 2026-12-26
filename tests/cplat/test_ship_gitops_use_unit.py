"""Spec 279 (t2) unit tests: `gitops use` is idempotent and replaces, a red validation leaves the checkout alone, the commit is signed."""
import pytest

import core
import ship
from gitops279_support import GITOPS, cli, gitops_state, install_prs, pr_url, record_runs, use, xdg  # noqa: F401
from test_ship import git, repo  # noqa: F401
from test_ship_checks import gh, gitops_plan  # noqa: F401


@pytest.fixture()
def run(repo, gh, monkeypatch, xdg):  # noqa: F811
    prs = install_prs(monkeypatch, gh)
    gitops_plan(repo)
    ship.start(repo, "7", True)
    return repo, prs


def test_use_twice_with_the_same_url_keeps_one_record(run, capsys):
    repo, prs = run
    url = prs.add(pr_url(12))
    assert use(capsys, repo, url)[0] == 0
    first = gitops_state(repo)
    assert use(capsys, repo, url)[0] == 0
    assert gitops_state(repo) == first


def test_use_replaces_an_unmerged_recorded_pr(run, capsys):
    repo, prs = run
    prs.add(pr_url(12))
    prs.add(pr_url(13))
    use(capsys, repo, pr_url(12))
    use(capsys, repo, pr_url(13))
    assert gitops_state(repo)["pr"] == pr_url(13)


def test_a_red_validation_changes_neither_status_nor_log(run, capsys, gh):
    repo, _ = run
    assert cli(capsys, repo, "gitops", "prepare", "g1")[0] == 0
    d = ship.gitops_checkout(repo, GITOPS)
    (d / "x.yaml").write_text("a: 1\n")
    (repo / "body.md").write_text("b")
    head, status = git(d, "rev-parse", "HEAD"), git(d, "status", "--porcelain")
    gh.ci_rc = 1
    with pytest.raises(core.PlatformError, match="is red in"):
        ship.gitops_pr(repo, "g1", "feat(shop): x", repo / "body.md")
    assert git(d, "rev-parse", "HEAD") == head and git(d, "status", "--porcelain") == status


def test_the_commit_of_gitops_pr_is_signed_off(run, capsys, monkeypatch):
    repo, _ = run
    cli(capsys, repo, "gitops", "prepare", "g1")
    d = ship.gitops_checkout(repo, GITOPS)
    (d / "x.yaml").write_text("a: 1\n")
    (repo / "body.md").write_text("b")
    record_runs(monkeypatch)
    ship.gitops_pr(repo, "g1", "feat(shop): x", repo / "body.md")
    assert "Signed-off-by:" in git(d, "log", "-1", "--format=%B")
