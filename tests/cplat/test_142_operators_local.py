"""Spec 247 (AC-247.4) replaces spec 142 (AC-142.2): `/system:ship` no longer applies operators (no `devbox run bootstrap`, no
`operators/`). Before it merges the gitops PR it compares what the system needs in dev with what the cluster repo provides, and
stops with the line of design.md, "System commands and ship"."""
import json
import shutil
import subprocess
import sys

import appship
import pytest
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
    """A 6.0 system repo whose api component uses a generated secret (external-secrets) and a database (cloudnative-pg)."""
    root = tmp_path / "shop-gitops"
    root.mkdir()
    write_system(root, system(None, {"api": comp("api")}))
    (root / "scripts").mkdir()
    shutil.copy(RENDER5, root / "scripts" / "render.py")
    (root / ".copier-answers.yml").write_text("github_org: acme\napp_name: shop\nproject_name: shop-gitops\n")
    (root / ".platform-version").write_text("platform: 6.0.0\n")
    done = subprocess.run([sys.executable, "scripts/render.py"], cwd=root, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    init_git(root)
    git(root, "remote", "add", "origin", f"https://github.com/{SLUG}.git")
    return root


def needed(repo):
    import clusterops
    return clusterops.needs(repo, "shop")["dev"]


def test_ship_applies_no_operator_ac_247_4():  # AC-247.4
    assert not hasattr(appship, "install_operators") and not hasattr(appship, "LOCAL_CONTEXT")


def test_a_missing_operator_stops_the_ship_naming_the_cluster_pr_ac_247_4(world, repo, monkeypatch):  # AC-247.4
    needs = sorted(needed(repo))
    world.cluster("home", systems=SHOP)
    monkeypatch.setenv("GH_OPEN_PRS", json.dumps({"cluster/operators-shop": "https://github.com/acme/home/pull/7"}))
    line = appship.operator_gate(repo)
    assert line == f"stopped before deploying: acme/home does not provide {', '.join(needs)} for dev; merge https://github.com/acme/home/pull/7"


def test_without_a_cluster_pr_the_stop_says_to_run_the_command_again_ac_247_4(world, repo):  # AC-247.4
    needs = sorted(needed(repo))
    world.cluster("home", systems=SHOP)
    line = appship.operator_gate(repo)
    assert line == f"stopped before deploying: acme/home does not provide {', '.join(needs)} for dev; run the system command again to open the cluster PR"


def test_a_cluster_that_provides_every_operator_lets_the_ship_go_on_ac_247_4(world, repo):  # AC-247.4
    world.cluster("home", systems=SHOP, operators=sorted(needed(repo)))
    assert appship.operator_gate(repo) is None


def test_no_cluster_repo_listing_the_system_does_not_stop_the_ship_ac_247_4(world, repo):  # AC-247.4
    world.cluster("home", systems={})
    assert appship.operator_gate(repo) is None
