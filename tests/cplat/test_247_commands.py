"""Spec 247 acceptance tests: a system command that makes an environment need an operator its cluster does not provide (AC-247.4).

Contract: design.md, "System commands and ship". The system repo is a hand-built, rendered 6.0 gitops checkout (no `operators` key, no
`operators/`), the cluster repos are served by support_247's `gh` stub (a real bare origin per cluster repo)."""
import json
import re
import shutil
import subprocess
import sys

import pytest
import yaml

import cplat
from resources_fixtures import APP, comp, system
from support_247 import GhWorld
from system_fixtures import RENDER5, ROOT, git, init_git, write_system

SLUG = "acme/shop-gitops"
SHOP = {"shop": {"repo": SLUG}}


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    return GhWorld(tmp_path, monkeypatch, shared_renders)


def build_repo(tmp_path, doc, then=None):
    """Render `doc`; `then`, when given, replaces system.yaml after the render (a document that only `resource add` makes valid)."""
    root = tmp_path / "shop-gitops"
    root.mkdir()
    write_system(root, doc)
    (root / "scripts").mkdir()
    shutil.copy(RENDER5, root / "scripts" / "render.py")
    (root / ".copier-answers.yml").write_text("github_org: acme\napp_name: shop\nproject_name: shop-gitops\n")
    (root / ".platform-version").write_text("platform: 6.0.0\n")
    done = subprocess.run([sys.executable, "scripts/render.py"], cwd=root, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    if then is not None:
        write_system(root, then)
    init_git(root)
    git(root, "remote", "add", "origin", f"https://github.com/{SLUG}.git")
    return root


@pytest.fixture()
def repo(tmp_path):
    """The api component uses orders-db, which `resource add orders-db` then declares: only a used resource needs its operator."""
    return build_repo(tmp_path, system(None, {"api": comp("api")}), then=system(None, {"api": comp("api", ["orders-db"])}))


@pytest.fixture()
def plain_repo(tmp_path):
    """The api component uses nothing: the system's observability is the only thing that needs an operator."""
    return build_repo(tmp_path, system(None, {"api": comp("api")}))


@pytest.fixture()
def repo_with_db(tmp_path):
    """orders-db exists and no component uses it yet: `component set api --uses orders-db` makes the environments need cloudnative-pg."""
    return build_repo(tmp_path, system({"orders-db": {"type": "database"}}, {"api": comp("api")}))


def run(*argv, capsys):
    try:
        rc = cplat.main([*map(str, argv)])
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def add_database(repo, capsys):
    return run("resource", "add", "orders-db", "--type", "database", "--repo-dir", repo, capsys=capsys)


def lines(out):
    return [ln.strip() for ln in out.splitlines()]


def test_ac_247_4_no_cluster_repo_lists_the_system_the_command_names_the_register_step(world, repo, capsys):  # AC-247.4
    rc, out = add_database(repo, capsys)
    assert rc == 0, out
    for env in ("dev", "staging", "prod"):
        assert f"operator cloudnative-pg ({env}): no cluster repo lists {SLUG}: register it with /cluster:add {SLUG} in the cluster repo" in lines(out), out
    assert not (repo / "operators").exists(), "the system's PR renders no operator"
    assert not any(c.startswith("pr create") for c in world.gh())


def test_ac_247_4_exactly_one_cluster_repo_lists_the_system_a_pr_is_opened_there(world, repo, capsys):  # AC-247.4
    slug, bare = world.cluster("home", systems=SHOP, operators=["external-secrets", "kyverno"])
    rc, out = add_database(repo, capsys)
    assert rc == 0, out
    for env in ("dev", "staging", "prod"):
        assert f"operator cloudnative-pg ({env}): {slug} does not provide it; opened https://github.com/acme/home/pull/7" in lines(out), out
    assert not (repo / "operators").exists()
    created = [c for c in world.gh() if c.startswith("pr create")]
    assert len(created) == 1 and "feat(cluster): add cloudnative-pg for shop" in created[0], world.gh()
    listed = yaml.safe_load(git(bare, "show", "cluster/operators-shop:cluster.yaml"))
    assert "cloudnative-pg" in listed["operators"] and "external-secrets" in listed["operators"]
    assert not any(c.startswith("pr merge") for c in world.gh())


def test_ac_247_4_an_operator_the_cluster_provides_is_not_reported_and_opens_no_pr(world, repo, capsys):  # AC-247.4
    world.cluster("home", systems=SHOP, operators=["cloudnative-pg", "kyverno"])
    rc, out = add_database(repo, capsys)
    assert rc == 0, out
    assert "orders-db" in out and "(operators: " not in out
    assert "does not provide it" not in out and "no cluster repo lists" not in out and "through operators/" not in out
    assert not any(c.startswith("pr create") for c in world.gh())


def test_ac_247_4_two_cluster_repos_list_the_system_none_gets_a_pr(world, repo, capsys):  # AC-247.4
    world.cluster("a", systems=SHOP, operators=["kyverno"])
    world.cluster("b", systems=SHOP, operators=["kyverno"])
    rc, out = add_database(repo, capsys)
    assert rc == 0, out
    for env in ("dev", "staging", "prod"):
        assert f"operator cloudnative-pg ({env}): acme/a, acme/b list {SLUG}; add it to the one that runs {env}" in lines(out), out
    assert not any(c.startswith("pr create") for c in world.gh())


def test_ac_247_4_system_set_observability_lgtm_names_the_missing_operator(world, plain_repo, capsys):  # AC-247.4
    repo = plain_repo
    slug, bare = world.cluster("home", systems=SHOP, operators=["kyverno"])
    rc, out = run("system", "set", "--env", "dev", "--observability", "lgtm", "--repo-dir", repo, capsys=capsys)
    assert rc == 0, out
    assert f"operator lgtm (dev): {slug} does not provide it; opened https://github.com/acme/home/pull/7" in lines(out), out


def test_ac_247_4_component_set_names_the_missing_operator_and_opens_the_cluster_pr(world, repo_with_db, capsys):  # AC-247.4
    repo = repo_with_db
    slug, bare = world.cluster("home", systems=SHOP, operators=["kyverno"])
    rc, out = run("component", "set", "api", "--uses", "orders-db", "--repo-dir", repo, capsys=capsys)
    assert rc == 0, out
    for env in ("dev", "staging", "prod"):
        assert f"operator cloudnative-pg ({env}): {slug} does not provide it; opened https://github.com/acme/home/pull/7" in lines(out), out
    assert not (repo / "operators").exists()
    listed = yaml.safe_load(git(bare, "show", "cluster/operators-shop:cluster.yaml"))
    assert "cloudnative-pg" in listed["operators"]


def test_a_backup_names_the_operators_it_needs_and_opens_the_cluster_pr(world, tmp_path, capsys):  # AC-247.4, #1692
    repo = build_repo(tmp_path, system({"orders-db": {"type": "database"}}, {"api": comp("api", ["orders-db"])}))
    world.cluster("home", systems=SHOP, operators=["cloudnative-pg", "external-secrets"])
    rc, out = run("resource", "backup", "orders-db", "--env", "prod", "--to", "db-backups", "--schedule", "daily", "--repo-dir", repo, capsys=capsys)
    assert rc == 0, out
    for op in ("cert-manager", "plugin-barman-cloud", "seaweedfs"):
        assert re.search(rf"operator {op} \(prod\): acme/home does not provide it; opened https://", out), out


def test_ac_247_4_an_open_pr_on_the_operator_branch_is_reused(world, repo, capsys, monkeypatch):  # AC-247.4
    slug, bare = world.cluster("home", systems=SHOP, operators=["kyverno"])
    work =repo.parent / "seed-clone"
    subprocess.run(["git", "clone", "-q", str(bare), str(work)], check=True)
    git(work, "checkout", "-q", "-b", "cluster/operators-shop")
    git(work, "commit", "-q", "--allow-empty", "-m", "feat(cluster): add cloudnative-pg for shop")
    git(work, "push", "-q", "origin", "cluster/operators-shop")
    monkeypatch.setenv("GH_OPEN_PRS", json.dumps({"cluster/operators-shop": "https://github.com/acme/home/pull/5"}))
    rc, out = add_database(repo, capsys)
    assert rc == 0, out
    assert "operator cloudnative-pg (dev): acme/home does not provide it; added to https://github.com/acme/home/pull/5" in lines(out), out
    assert "cloudnative-pg" in git(bare, "show", "cluster/operators-shop:cluster.yaml"), "the open PR carries the operator (#1745)"
    assert not any(c.startswith("pr create") for c in world.gh()), "the open PR is reused, no second one"


def test_ac_247_4_system_set_operators_is_refused(world, repo, capsys):  # AC-247.4
    rc, out = run("system", "set", "--env", "dev", "--operators", "owner", "--repo-dir", repo, capsys=capsys)
    assert rc != 0
    assert "environments.dev.operators is gone in 6.0 (the cluster repo installs every operator)" in out, out
    assert "operators" not in yaml.safe_load((repo / APP / "system.yaml").read_text())["environments"]["dev"]


def test_ac_247_4_ship_never_applies_operators_and_stops_before_deploying():  # AC-247.4
    import appship
    import appship_joint
    assert not hasattr(appship, "install_operators"), "/system:ship never applies operators itself"
    joint = (ROOT / "scripts" / "cplat" / "appship_joint.py").read_text()
    shipped = (ROOT / "scripts" / "cplat" / "appship.py").read_text()
    assert "install_operators" not in shipped and "install_operators" not in joint
    # the stop of the contract (design.md, "System commands and ship"): both ship flows gate before the gitops PR is merged
    assert "stopped before deploying: " in shipped and "stopped before deploying: " in joint
    assert "run the system command again to open the cluster PR" in shipped + joint
    assert "operators/" not in getattr(appship_joint, "GENERATED", ())
