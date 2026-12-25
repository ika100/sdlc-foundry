"""Spec 247 acceptance tests: `/system:new` creates or joins a cluster repo (AC-247.5, AC-247.6).

Contract: design.md, "`cplat system new`". Everything runs through `newapp.main` / `newapp.resolve`. `gh` is a PATH stub: cluster_fixtures' stub plus a
wrapper that answers `gh repo list <org> --topic cluster-gitops --json nameWithOwner` from GH_CLUSTERS and clones a cluster repo from a bare
fixture (GH_CLONES), so that the registration PR is a real branch in a local bare repo. The wiring of the components (`compose`) is replaced by a
fake that writes an in-cluster database into the new system's `system.yaml`: the operators the cluster repo must list follow from it."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import clusterops
import core
import newapp
from support_247 import GhWorld
from system_fixtures import git

MANIFEST = {"system": "shop", "owner": "acme",
            "components": [{"name": "shop-api", "description": "API", "type": "service", "lang": "go"}]}
LIBRARY_ONLY = {"system": "shop", "owner": "acme",
                "components": [{"name": "shop-models", "description": "Models", "type": "library", "lang": "python"}]}


class World(GhWorld):
    def __init__(self, tmp_path, monkeypatch, shared_renders):
        super().__init__(tmp_path, monkeypatch, shared_renders)
        monkeypatch = self.mp
        self.compose_calls: list[list[str]] = []
        monkeypatch.setattr(newapp.compose, "main", self.compose)
        monkeypatch.setattr(newapp.core, "has_gh", lambda: True)
        monkeypatch.setattr(newapp, "_remote_exists", lambda slug: False)
        monkeypatch.setattr(newapp, "_published", lambda slug: False)
        self.out = tmp_path / "out"

    def compose(self, argv):
        self.compose_calls.append(list(argv))
        app_dir = Path(argv[argv.index("--repo-dir") + 1])
        f = app_dir / "applications" / "shop" / "system.yaml"
        doc = yaml.safe_load(f.read_text())
        doc["components"] = {"shop-api": {"type": "service", "lang": "go", "repo": "acme/shop-api", "image": "ghcr.io/acme/shop-api", "port": 8080,
                                          "probes": {"liveness": "/health", "readiness": "/ready"}, "uses": ["db"],
                                          "instances": {"dev": {}, "staging": {}, "prod": {}}}}
        doc["resources"] = {"db": {"type": "database"}}
        f.write_text(yaml.safe_dump(doc, sort_keys=False))
        print("opened https://github.com/acme/shop-gitops/pull/3")
        return 0

    def args(self, manifest=MANIFEST, *extra):
        f = self.tmp / "system.yml"
        f.write_text(yaml.safe_dump(manifest))
        return [str(f), "--org", "acme", "--dir", str(self.out), "--skip-tasks", *extra]


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch, shared_renders)


def run(argv, capsys):
    rc = newapp.main(argv)
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def system_doc(world, name="shop"):
    return yaml.safe_load((world.out / f"{name}-gitops" / "applications" / name / "system.yaml").read_text())


# ---------------- AC-247.5: no cluster repo yet, create one ----------------

def test_ac_247_5_dry_run_names_the_cluster_repo_before_anything_is_created(world, capsys):  # AC-247.5
    rc, out = run(world.args(MANIFEST, "--dry-run"), capsys)
    assert rc == 0, out
    assert re.search(r"\[outward\] create the private cluster repo acme/acme-cluster \(topic cluster-gitops\) listing shop; operators: .*lgtm; "
                     r"dev gets observability: \{ui: lgtm\}", out), out
    assert not world.out.exists() and not any("repo create" in c for c in world.gh())


def test_ac_247_5_a_cluster_option_names_the_new_repo(world, capsys):  # AC-247.5
    rc, out = run(world.args(MANIFEST, "--dry-run", "--cluster", "platform"), capsys)
    assert rc == 0 and "create the private cluster repo acme/platform (topic cluster-gitops)" in out, out


def test_ac_247_5_the_default_name_is_lowercased_cut_to_40_and_has_no_trailing_hyphen(world, capsys):  # AC-247.5
    org = "Acme" + "x" * 35        # 39 characters: "<org>-cluster" is cut at 40, which leaves "<org>-" and the hyphen goes
    assert len(f"{org}-cluster"[:40]) == 40 and f"{org}-cluster".lower()[:40].endswith("-")
    expected = f"{org}-cluster".lower()[:40].rstrip("-")
    assert expected == org.lower()
    argv = world.args(MANIFEST, "--dry-run")
    argv[argv.index("--org") + 1] = org
    rc, out = run(argv, capsys)
    assert rc == 0 and f"create the private cluster repo {org}/{expected} " in out, out
    assert len(expected) <= 40 and not expected.endswith("-")


def test_ac_247_5_the_cluster_repo_is_created_private_with_the_topic_and_lists_the_system(world, capsys):  # AC-247.5
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    calls = world.gh()
    create = [c for c in calls if c.startswith("repo create") and "acme/acme-cluster" in c]
    assert len(create) == 1 and "--private" in create[0] and "--public" not in create[0], calls
    assert any(c.startswith("repo edit") and "acme/acme-cluster" in c and "--add-topic cluster-gitops" in c for c in calls), calls
    cdir = world.out / "acme-cluster"
    doc = yaml.safe_load((cdir / "cluster.yaml").read_text())
    assert doc["systems"] == {"shop": {"repo": "acme/shop-gitops"}}
    # every operator the system needs in any environment (its own render's operator_needs: kyverno only where a policy is on; the starter's is off) plus lgtm
    needed = set().union(*clusterops.needs(world.out / "shop-gitops", "shop").values())
    assert {"cloudnative-pg", "lgtm"} <= needed, needed
    assert needed | {"lgtm"} <= set(doc["operators"]), (needed, doc["operators"])
    assert git(cdir, "rev-list", "--count", "HEAD").strip() == "1", "the system is listed in the first commit"
    assert "shop-gitops" in git(cdir, "show", "HEAD:cluster.yaml")


def test_ac_247_5_the_cluster_repos_check_passes_once_the_system_pr_is_merged_and_the_secret_is_set(world, capsys):  # AC-247.5
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    cdir = world.out / "acme-cluster"
    # "merged": the system repo as its main serves it (the stub gh reads the fixture of the repo)
    fx = world.s["fixtures"] / "acme__shop-gitops"
    shutil.copytree(world.out / "shop-gitops", fx, ignore=shutil.ignore_patterns(".git"), dirs_exist_ok=True)
    (fx / ".platform-version").write_text("platform: 6.0.0\n")      # as the release serves it: this checkout is still a 5.x version
    env = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "acme/acme-cluster", "GH_TOKEN": "gh-token", "SYSTEMS_TOKEN": "systems-token"}
    p = subprocess.run([sys.executable, "scripts/check.py"], cwd=cdir, capture_output=True, text=True, env={**os.environ, **env})
    assert p.returncode == 0, p.stdout + p.stderr
    assert "ERROR" not in p.stdout + p.stderr


def test_ac_247_5_a_new_system_can_pull_private_images(world, capsys):  # AC-247.5, #1682
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    cdir = world.out / "acme-cluster"
    doc = yaml.safe_load((cdir / "cluster.yaml").read_text())
    assert doc["pullSecret"] == {"key": "ghcr-read", "registry": "ghcr.io"} and "external-secrets" in doc["operators"]
    p = subprocess.run([sys.executable, "scripts/render.py"], cwd=cdir, capture_output=True, text=True)   # the template's own task
    assert p.returncode == 0, p.stdout + p.stderr
    text = (cdir / "rendered" / "operators" / "pull-secret.yaml").read_text()
    assert "kind: ClusterExternalSecret" in text and "operators/pull-secret.yaml" in (cdir / "rendered" / "kustomization.yaml").read_text()
    # #1684: the lines the secrets scan reads as credentials carry its allow comment
    flagged = [ln for ln in text.splitlines() if re.match(r"\s*(- )?(externalSecretName|secretKey): ", ln)]
    assert len(flagged) == 3 and all(ln.endswith("# pragma: allowlist secret") for ln in flagged), flagged   # interface: detect-secrets reads this comment


def test_ac_247_5_public_system_repos_need_no_token_step(world, capsys):  # AC-247.5, #1683
    rc, out = run(world.args(MANIFEST, "--public"), capsys)
    assert rc == 0, out
    assert "SYSTEMS_TOKEN" not in out and "cd acme-cluster && devbox run cluster-up" in out


def test_ac_247_5_the_dev_environment_gets_lgtm_staging_and_prod_do_not(world, capsys):  # AC-247.5
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    envs = system_doc(world)["environments"]
    assert envs["dev"].get("observability") == {"ui": "lgtm"}
    assert "observability" not in envs["staging"] and "observability" not in envs["prod"]


def test_ac_247_5_next_steps_in_order_merge_token_cluster_up(world, capsys):  # AC-247.5
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    steps = ("review and merge the pull request in acme/shop-gitops", "gh secret set SYSTEMS_TOKEN -R acme/acme-cluster",
             "cd acme-cluster && devbox run cluster-up")
    for s in steps:
        assert s in out, f"missing next step: {s}"
    a, b, c = (out.index(s) for s in steps)
    assert a < b < c
    assert "Contents: read" in out[b:c]
    assert "acme-cluster-local" in out[c:]
    assert "created the private cluster repo acme/acme-cluster listing shop" in out


def test_ac_247_5_no_command_stores_a_credential_or_merges_a_pr(world, capsys):  # AC-247.5
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    assert "created the private cluster repo acme/acme-cluster" in out
    assert not any(c.startswith("secret set") or c.startswith("pr merge") for c in world.gh()), world.gh()


def test_ac_247_5_without_github_the_cluster_repo_is_made_locally_and_the_commands_are_printed(world, capsys):  # AC-247.5
    rc, out = run(world.args(MANIFEST, "--no-github"), capsys)
    assert rc == 0, out
    assert (world.out / "acme-cluster" / "cluster.yaml").is_file(), "the cluster repo is created locally under --dir"
    doc = yaml.safe_load((world.out / "acme-cluster" / "cluster.yaml").read_text())
    assert doc["systems"] == {"shop": {"repo": "acme/shop-gitops"}} and "lgtm" in doc["operators"]
    assert "gh repo create acme/acme-cluster" in out and "gh repo edit acme/acme-cluster --add-topic cluster-gitops" in out


def test_ac_247_5_property_operators_install_is_no_longer_passed(world):  # AC-247.5
    req = newapp.resolve(world.args(MANIFEST, "--no-github"))
    gitops = next(e for e in req["entries"] if e["shape"] == "system")
    assert not any("property_operators" in a for a in gitops["args"]), gitops["args"]


# ---------------- AC-247.6: join the one cluster repo, several, none to deploy ----------------

def test_ac_247_6_one_cluster_repo_gets_a_registration_pr_and_no_new_repo(world, capsys):  # AC-247.6
    slug, bare = world.cluster("home", operators=["cloudnative-pg"])
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    assert f"registered in {slug}: https://github.com/acme/home/pull/7" in out
    assert not any(c.startswith("repo create") and "-cluster" in c for c in world.gh()), world.gh()
    assert not any("--add-topic cluster-gitops" in c for c in world.gh())
    assert not (world.out / "acme-cluster").exists()
    branches = [b.strip(" *") for b in git(bare, "branch", "--list").splitlines() if b.strip(" *") != "main"]
    assert branches, "the registration PR is a branch of the cluster repo"
    listed = yaml.safe_load(git(bare, "show", f"{branches[0]}:cluster.yaml"))
    assert listed["systems"]["shop"] == {"repo": "acme/shop-gitops"}


def test_ac_247_6_joining_changes_nothing_about_lgtm(world, capsys):  # AC-247.6
    world.cluster("home", operators=["cloudnative-pg"])
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    assert "registered in acme/home: " in out
    assert "observability" not in system_doc(world)["environments"]["dev"]
    assert "lgtm" not in out
    assert not any(c.startswith("secret set") or c.startswith("pr merge") for c in world.gh())


def test_ac_247_6_joining_asks_to_add_the_repo_to_the_existing_token(world, capsys):  # AC-247.6
    world.cluster("home")
    rc, out = run(world.args(MANIFEST), capsys)
    assert rc == 0, out
    step = next((ln for ln in out.splitlines() if "token" in ln.lower() and "repositories" in ln), "")
    assert "acme/shop-gitops" in step, out


def test_ac_247_6_the_dry_run_names_the_registration_pr(world, capsys):  # AC-247.6
    world.cluster("home")
    rc, out = run(world.args(MANIFEST, "--dry-run"), capsys)
    assert rc == 0 and "[outward] open the registration PR in acme/home (as /cluster:add does)" in out, out


def test_ac_247_6_several_cluster_repos_without_cluster_fail_before_any_repo_is_created(world):  # AC-247.6
    world.cluster("east")
    world.cluster("west")
    with pytest.raises(core.PlatformError) as e:
        newapp.resolve(world.args(MANIFEST))
    assert re.search(r"acme has several cluster repos \((acme/)?east, (acme/)?west\): pass --cluster <name>", str(e.value)), str(e.value)
    assert not world.out.exists() and not any(c.startswith("repo create") for c in world.gh())


def test_ac_247_6_a_cluster_name_that_is_not_a_cluster_repo_fails_the_same_way(world):  # AC-247.6
    world.cluster("east")
    world.cluster("west")
    with pytest.raises(core.PlatformError) as e:
        newapp.resolve(world.args(MANIFEST, "--cluster", "north"))
    assert re.search(r"--cluster north is not a cluster repo of acme \(cluster repos: (acme/)?east, (acme/)?west\)", str(e.value)), str(e.value)
    assert not world.out.exists() and not any(c.startswith("repo create") for c in world.gh())


def test_ac_247_6_cluster_picks_one_of_several(world, capsys):  # AC-247.6
    world.cluster("east")
    slug, _ = world.cluster("west")
    rc, out = run(world.args(MANIFEST, "--cluster", "west"), capsys)
    assert rc == 0 and f"registered in {slug}: " in out, out


def test_ac_247_6_nothing_to_deploy_registers_on_no_cluster_and_creates_none(world, capsys):  # AC-247.6
    rc, out = run(world.args(LIBRARY_ONLY), capsys)
    assert rc == 0, out
    assert "nothing to deploy: registered on no cluster" in out
    assert not (world.out / "acme-cluster").exists()
    assert not any("cluster-gitops" in c or "acme-cluster" in c for c in world.gh()), world.gh()
