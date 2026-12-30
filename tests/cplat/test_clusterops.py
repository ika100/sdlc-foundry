"""Unit tests of `clusterops` (spec 247, t2): discovery by topic, what a cluster provides, the missing operators, the cluster pull request
(GitHub and local mode), the kube context record and the cluster topic. `gh` is support_247's stub GitHub (a real bare origin per cluster repo)."""
import json
import shutil
import subprocess
import sys

import pytest
import yaml

import clusterops
import core
import newsvc
import settings
from resources_fixtures import comp, system
from support_247 import GhWorld
from system_fixtures import RENDER5, git, init_git, write_system

SLUG = "acme/shop-gitops"
SHOP = {"shop": {"repo": SLUG}}


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    return GhWorld(tmp_path, monkeypatch, shared_renders)


@pytest.fixture()
def repo(tmp_path):
    """A rendered 6.0 system repo whose api component uses an in-cluster database: it needs cloudnative-pg in every environment."""
    root = tmp_path / "shop-gitops"
    root.mkdir()
    doc = system(None, {"api": comp("api")})
    doc["resources"] = {"db": {"type": "database"}}
    doc["components"]["api"]["uses"] = ["db"]
    write_system(root, doc)
    (root / "scripts").mkdir()
    shutil.copy(RENDER5, root / "scripts" / "render.py")
    (root / ".copier-answers.yml").write_text("github_org: acme\napp_name: shop\nproject_name: shop-gitops\n")
    (root / ".platform-version").write_text("platform: 6.0.0\n")
    done = subprocess.run([sys.executable, "scripts/render.py"], cwd=root, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    init_git(root)
    git(root, "remote", "add", "origin", f"https://github.com/{SLUG}.git")
    return root


def test_cluster_repos_are_found_by_the_topic(world):
    world.cluster("home")
    world.cluster("lab")
    assert clusterops.cluster_repos("acme") == ["acme/home", "acme/lab"]
    assert any(c.startswith("repo list acme --topic cluster-gitops") for c in world.gh()), world.gh()


def test_listing_names_only_the_cluster_repos_that_list_the_system(world):
    world.cluster("home", systems=SHOP)
    world.cluster("lab", systems={"other": {"repo": "acme/other-gitops"}})
    world.cluster("empty")
    assert clusterops.listing("acme", SLUG) == ["acme/home"]
    assert clusterops.listing("acme", "acme/nobody") == []


def test_provided_names_the_operators_per_environment(world):
    slug, bare = world.cluster("home", systems=SHOP, operators=["external-secrets", "kyverno"])
    with clusterops.checkout(slug) as cdir:
        have = clusterops.provided(cdir, SLUG)
        assert have == {env: {"external-secrets", "kyverno"} for env in clusterops.ENVS}
        assert clusterops.provided(cdir, "acme/nobody") == {}


def test_needs_and_missing_follow_operator_needs(world, repo):
    slug, bare = world.cluster("home", systems=SHOP, operators=["external-secrets"])
    needed = clusterops.needs(repo)
    assert all("cloudnative-pg" in needed[env] for env in clusterops.ENVS), needed
    with clusterops.checkout(slug) as cdir:
        gap = clusterops.missing(repo, cdir, "shop")
    assert all("cloudnative-pg" in gap[env] and "external-secrets" not in gap[env] for env in clusterops.ENVS), gap


def test_open_operator_pr_edits_the_cluster_repo_and_opens_one_pull_request(world):
    slug, bare = world.cluster("home", systems=SHOP, operators=["external-secrets"])
    url = clusterops.open_operator_pr(slug, "shop", ["cloudnative-pg"], "cluster/operators-shop",
                                      "feat(cluster): add cloudnative-pg for shop", "body")
    assert url == "https://github.com/acme/home/pull/7"
    listed = yaml.safe_load(git(bare, "show", "cluster/operators-shop:cluster.yaml"))
    assert listed["operators"] == ["external-secrets", "cloudnative-pg"]
    assert sum(c.startswith("pr create") for c in world.gh()) == 1


BRANCH = "cluster/operators-shop"
PR5 = "https://github.com/acme/home/pull/5"


def _open_pr_with(world, monkeypatch, *ops):
    """A cluster repo whose open PR on BRANCH (a real branch of its bare origin) adds `ops`."""
    slug, bare = world.cluster("home", systems=SHOP)
    clusterops.open_operator_pr(slug, "shop", list(ops), BRANCH, "feat(cluster): add first", "b")
    monkeypatch.setenv("GH_OPEN_PRS", json.dumps({BRANCH: PR5}))
    return slug, bare


def test_an_open_pull_request_gets_the_operators_it_lacks(world, monkeypatch):
    slug, bare = _open_pr_with(world, monkeypatch, "cloudnative-pg")
    url, how = clusterops.operator_pr(slug, "shop", ["cert-manager", "cloudnative-pg"], BRANCH, "feat(cluster): add more", "b")
    assert (url, how) == (PR5, "added to")
    assert yaml.safe_load(git(bare, "show", f"{BRANCH}:cluster.yaml"))["operators"] == ["cloudnative-pg", "cert-manager"]
    assert sum(c.startswith("pr create") for c in world.gh()) == 1


def test_an_open_pull_request_that_has_the_operators_is_left_as_it_is(world, monkeypatch):
    slug, bare = _open_pr_with(world, monkeypatch, "cloudnative-pg")
    before = git(bare, "rev-parse", BRANCH)
    assert clusterops.operator_pr(slug, "shop", ["cloudnative-pg"], BRANCH, "t", "b") == (PR5, "already in")
    assert git(bare, "rev-parse", BRANCH) == before


def test_an_old_open_pull_request_takes_in_main_first(world, monkeypatch, tmp_path):
    """#1745, journey 54: main got the pull request's operator another way, plus one more; the branch must still merge."""
    slug, bare = _open_pr_with(world, monkeypatch, "cloudnative-pg")
    with clusterops.checkout(slug) as main:
        clusterops.Target(slug).propose(main, "other", "feat(cluster): add two", "b",
                                        lambda d: clusterops.clusterrepo._render(d, clusterops.clusterrepo._edit(d, lambda s: None, ["kyverno", "cloudnative-pg"])))
        git(main, "push", "-q", "origin", "other:main")
    url, how = clusterops.operator_pr(slug, "shop", ["cert-manager"], BRANCH, "feat(cluster): add cert-manager", "b")
    assert (url, how) == (PR5, "added to")
    listed = yaml.safe_load(git(bare, "show", f"{BRANCH}:cluster.yaml"))["operators"]
    assert sorted(listed) == ["cert-manager", "cloudnative-pg", "kyverno"]
    assert git(bare, "merge-base", "main", BRANCH) == git(bare, "rev-parse", "main")    # no conflict is left for the pull request


def test_report_missing_says_when_no_pull_request_could_carry_the_operator(world, repo, monkeypatch):
    world.cluster("home", systems=SHOP)

    def refuse(*a, **k):
        raise core.PlatformError("the branch conflicts with main")
    monkeypatch.setattr(clusterops, "operator_pr", refuse)
    report = core.Report(title="t")
    clusterops.report_missing(repo, report)
    assert any("cloudnative-pg (prod)" in ln and "conflicts with main" in ln and "cluster.yaml" in ln and "opened" not in ln for ln in report.did)


def test_report_missing_names_what_it_did_to_an_open_pull_request(world, repo, monkeypatch):
    slug, bare = world.cluster("home", systems=SHOP)
    clusterops.open_operator_pr(slug, "shop", ["kyverno"], clusterops.operator_branch("shop"), "feat(cluster): add kyverno", "b")
    monkeypatch.setenv("GH_OPEN_PRS", json.dumps({clusterops.operator_branch("shop"): PR5}))
    report = core.Report(title="t")
    clusterops.report_missing(repo, report)
    assert f"operator cloudnative-pg (prod): acme/home does not provide it; added to {PR5}" in report.did
    assert "cloudnative-pg" in git(bare, "show", f"{clusterops.operator_branch('shop')}:cluster.yaml")


def test_report_missing_with_no_cluster_repo_names_the_register_step(world, repo):
    report = core.Report(title="t")
    gap = clusterops.report_missing(repo, report)
    assert set(gap["shop"]) == set(clusterops.ENVS)
    assert f"operator cloudnative-pg (dev): no cluster repo lists {SLUG}: register it with /cluster:add {SLUG} in the cluster repo" in report.did
    assert not any(c.startswith("pr create") for c in world.gh())


def test_report_missing_with_one_cluster_repo_opens_its_pull_request(world, repo):
    world.cluster("home", systems=SHOP)
    report = core.Report(title="t")
    clusterops.report_missing(repo, report)
    assert "operator cloudnative-pg (prod): acme/home does not provide it; opened https://github.com/acme/home/pull/7" in report.did


def test_report_missing_with_several_cluster_repos_opens_no_pull_request(world, repo):
    world.cluster("a", systems=SHOP)
    world.cluster("b", systems=SHOP)
    report = core.Report(title="t")
    clusterops.report_missing(repo, report)
    assert f"operator cloudnative-pg (dev): acme/a, acme/b list {SLUG}; add it to the one that runs dev" in report.did
    assert not any(c.startswith("pr create") for c in world.gh())


def test_report_missing_names_nothing_when_the_cluster_provides_everything(world, repo):
    world.cluster("home", systems=SHOP, operators=["cloudnative-pg", "kyverno"])   # kyverno: the default policy is not Off
    report = core.Report(title="t")
    assert clusterops.report_missing(repo, report) == {}
    assert report.did == []


def test_local_target_commits_on_the_branch_and_merged_means_ancestor_of_main(world, tmp_path):
    slug, bare = world.cluster("home", systems=SHOP)
    local = tmp_path / "local-cluster"
    subprocess.run(["git", "clone", "-q", str(bare), str(local)], check=True)
    target = clusterops.Target(slug, cluster_dir=local)
    assert target.open_url("cluster/operators-shop") is None and not target.merged("cluster/operators-shop")
    url = clusterops.open_operator_pr(slug, "shop", ["cloudnative-pg"], "cluster/operators-shop", "feat(cluster): add cloudnative-pg for shop", "b", target)
    assert url.endswith("@cluster/operators-shop")
    assert git(local, "rev-parse", "--abbrev-ref", "HEAD").strip() == "main", "the local repo is back on main"
    assert "cloudnative-pg" not in git(local, "show", "main:cluster.yaml")
    assert "cloudnative-pg" in git(local, "show", "cluster/operators-shop:cluster.yaml")
    assert target.open_url("cluster/operators-shop") == url and not target.merged("cluster/operators-shop")
    git(local, "merge", "-q", "--ff-only", "cluster/operators-shop")
    assert target.merged("cluster/operators-shop") and target.open_url("cluster/operators-shop") is None


def test_record_kube_context_keeps_the_other_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    file = settings.user_file()
    file.parent.mkdir(parents=True)
    file.write_text("coordinator_model: opus\nkube_contexts:\n  other: ctx-other\n")
    settings.record_kube_context("home", "k3d-home")
    assert yaml.safe_load(file.read_text()) == {"coordinator_model": "opus", "kube_contexts": {"other": "ctx-other", "home": "k3d-home"}}
    assert settings.kube_contexts(tmp_path / "no-repo") == {"other": "ctx-other", "home": "k3d-home"}


def test_record_kube_context_creates_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    settings.record_kube_context("home", "k3d-home")
    assert yaml.safe_load(settings.user_file().read_text()) == {"kube_contexts": {"home": "k3d-home"}}


def test_a_cluster_repo_gets_the_cluster_topic_and_a_service_its_own():
    assert newsvc.topic_of({"entry": {"deployable": False}, "shape": "cluster-gitops"}) == "cluster-gitops"
    assert newsvc.topic_of({"entry": {"deployable": True}, "shape": "service-python"}) == "deployable-service"
    assert newsvc.topic_of({"entry": {"deployable": False}, "shape": "library-python"}) is None


def test_needs_refuses_a_renderer_without_operator_needs(tmp_path):
    """#1758: a 5.x repo's renderer has no `operator_needs`; the refusal names the way forward instead of an AttributeError."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "render.py").write_text("def load_system(path):\n    return {}\n")
    with pytest.raises(core.PlatformError, match="older than 6.0"):
        clusterops.needs(tmp_path)
