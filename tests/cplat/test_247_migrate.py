"""Spec 247 acceptance tests: `/platform:update --migrate` moves a 5.x system to a cluster repo (AC-247.7, AC-247.8, AC-247.9).

Contract: design.md, "`cplat platform update --migrate` on a gitops-app repo that needs it". The module `migrate6` does not exist before the
feature, so everything runs through `cplat.main(["platform", "update", ...])` inside the test. The local mode (`--no-github --cluster-dir`) makes
a pull request a branch of the cluster repo's directory, so the state machine runs without GitHub; the GitHub-side choices of the cluster repo
(none, one, several) run on support_247's `gh` stub. Refusals must change nothing: the work trees, branches and HEAD are compared."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest
import yaml

import cplat
import core
import update
from cluster_fixtures import ORG, base, platform_module, stubs
from support_247 import GhWorld
from support_247_migrate import (differing_5x, OLD, URL_CLUSTER, back_to_main, branches, cluster_dir, five_x_repo, install_stubs, owner_dev_doc, owner_render_of,
                                 own_doc, snapshot, tree_of)
from system_fixtures import git

CHART_PG = None


def pg_version() -> str:
    return platform_module("render_247_pins").OPERATORS["cloudnative-pg"]["chart_version"]


@pytest.fixture()
def kube(tmp_path, monkeypatch):
    return install_stubs(tmp_path, monkeypatch)


def migrate(capsys, repo, *extra, cdir=None):
    argv = ["platform", "update", "--migrate", "--repo", str(repo), *([] if cdir is None else ["--no-github", "--cluster-dir", str(cdir)]), *extra]
    try:
        rc = cplat.main(argv)
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def lines(out):
    return [ln.strip() for ln in out.splitlines()]


# ---------------- AC-247.7: --dry-run ----------------

def test_ac_247_7_dry_run_changes_nothing_and_prints_the_cluster_repo_and_the_prs_in_order(kube, shared_renders, tmp_path, capsys):  # AC-247.7
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, "--dry-run", cdir=cdir)
    assert rc == 0, out
    assert snapshot(repo, cdir) == before
    ls = lines(out)
    assert any(re.fullmatch(r"cluster repo: acme/home \(the only cluster repo of acme\)", ln) for ln in ls), out
    assert "would open, in order:" in ls
    one = next(i for i, ln in enumerate(ls) if ln.startswith("1. "))
    assert re.fullmatch(rf"1\. acme/home: feat\(cluster\): take over the operators of shop — operators: cloudnative-pg {re.escape(pg_version())}.*", ls[one]), ls[one]
    assert re.fullmatch(r"2\. bootstrap \(a person, after 1 is merged\): KUBE_CONTEXT=\S+ REPO_TOKEN=<read-only token> devbox run bootstrap( home)?( in acme/home)?",
                        ls[one + 1]), ls[one + 1]
    assert re.fullmatch(rf"3\. acme/shop-gitops: chore: platform update {re.escape(OLD)} → \S+: the cluster repo installs the operators", ls[one + 2]), ls[one + 2]
    assert ls[one + 3] == "4. acme/home: feat(cluster): install shop from acme/shop-gitops"


def test_ac_247_7_the_cluster_repo_that_lists_the_system_is_used_and_leaves_out_step_4(kube, shared_renders, tmp_path, capsys):  # AC-247.7
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path, systems={"shop": {"repo": "acme/shop-gitops"}}, operators=["cloudnative-pg"])
    rc, out = migrate(capsys, repo, "--dry-run", cdir=cdir)
    assert rc == 0, out
    assert "cluster repo: acme/home (lists shop)" in lines(out), out
    assert not any(ln.startswith("4. ") or "install shop from" in ln for ln in lines(out)), out
    assert not any("take over the operators" in ln for ln in lines(out)), "the cluster repo already lists every operator"


def test_ac_247_7_without_a_cluster_repo_it_would_create_acme_cluster(shared_renders, tmp_path, monkeypatch, capsys, kube):  # AC-247.7
    world = GhWorld(tmp_path, monkeypatch, shared_renders)
    repo = five_x_repo(tmp_path)
    before = snapshot(repo)
    rc, out = migrate(capsys, repo, "--dry-run")
    assert rc == 0, out
    assert "cluster repo: acme/acme-cluster (acme has no cluster repo: would create it)" in lines(out), out
    assert snapshot(repo) == before and not any(c.startswith("repo create") for c in world.gh())


def test_ac_247_7_the_only_cluster_repo_of_the_organization_is_used(shared_renders, tmp_path, monkeypatch, capsys, kube):  # AC-247.7
    world = GhWorld(tmp_path, monkeypatch, shared_renders)
    world.cluster("home")
    repo = five_x_repo(tmp_path)
    rc, out = migrate(capsys, repo, "--dry-run")
    assert rc == 0 and "cluster repo: acme/home (the only cluster repo of acme)" in lines(out), out


def test_ac_247_7_several_cluster_repos_and_the_system_in_none_requires_cluster(shared_renders, tmp_path, monkeypatch, capsys, kube):  # AC-247.7
    world = GhWorld(tmp_path, monkeypatch, shared_renders)
    world.cluster("east")
    world.cluster("west")
    repo = five_x_repo(tmp_path)
    before = snapshot(repo)
    rc, out = migrate(capsys, repo, "--dry-run")
    assert rc == 1, out
    assert re.search(r"cannot choose a cluster repo: acme has several \((acme/)?east, (acme/)?west\) and none lists shop; pass --cluster <name>", out), out
    assert snapshot(repo) == before
    rc, out = migrate(capsys, repo, "--dry-run", "--cluster", "west")
    assert rc == 0, out


def test_ac_247_7_a_repo_with_several_systems_is_refused_naming_them(kube, shared_renders, tmp_path, capsys):  # AC-247.7
    repo = five_x_repo(tmp_path)
    other = repo / "applications" / "beta"
    other.mkdir()
    (other / "system.yaml").write_text(yaml.safe_dump({**own_doc(), "system": "beta"}, sort_keys=False))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "second system")
    cdir = cluster_dir(shared_renders, tmp_path)
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, "--dry-run", cdir=cdir)
    assert rc == 1 and re.search(r"cannot migrate: this repo holds several systems \(beta, shop\); give each its own repo first", out), out
    assert snapshot(repo, cdir) == before


def test_ac_247_7_a_plain_update_of_a_5x_gitops_repo_is_refused_with_the_migrate_hint(kube, tmp_path, capsys):  # AC-247.7
    repo = five_x_repo(tmp_path)
    before = snapshot(repo)
    rc = cplat.main(["platform", "update", "--repo", str(repo)])
    cap = capsys.readouterr()
    assert rc == 1, cap.out + cap.err
    assert f"this repo is on platform {OLD}: 6.0 moves the operators to a cluster repo" in cap.err
    assert "fix: /platform:update --migrate (preview with --dry-run)" in cap.err or "/platform:update --migrate (preview with --dry-run)" in cap.err
    assert snapshot(repo) == before


# ---------------- AC-247.8: the first run ----------------

def test_ac_247_8_the_first_run_opens_one_pr_in_the_cluster_repo_and_stops(kube, shared_renders, tmp_path, capsys):  # AC-247.8
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    main_cluster = git(cdir, "rev-parse", "main")
    sys_before = snapshot(repo)
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 0, out
    assert "cluster/migrate-shop" in branches(cdir)
    assert git(cdir, "rev-parse", "main") == main_cluster, "no command merges a PR"
    listed = yaml.safe_load(git(cdir, "show", "cluster/migrate-shop:cluster.yaml"))
    assert "cloudnative-pg" in listed["operators"] and "lgtm" not in listed["operators"]
    assert not listed.get("systems"), "the system is registered by the second run"
    assert "opened " in out and "devbox run bootstrap" in out and "KUBE_CONTEXT=" in out and "REPO_TOKEN=" in out
    assert "SYSTEMS_TOKEN" not in out, "the repo existed: no token step"
    back_to_main(repo)
    assert snapshot(repo) == sys_before, "no PR, no change in the system repo yet"
    assert (repo / "operators" / "root.yaml").is_file()


def test_ac_247_8_the_pr_lists_the_operators_with_the_version_they_run_today(kube, shared_renders, tmp_path, capsys):  # AC-247.8
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 0, out
    ver = yaml.safe_load((repo / "operators" / "apps" / "cloudnative-pg.yaml").read_text())["spec"]["source"]["targetRevision"]
    assert ver == pg_version()
    assert re.search(rf"cloudnative-pg {re.escape(ver)}", out + git(cdir, "log", "-1", "--format=%B", "cluster/migrate-shop")), out


def test_ac_247_8_an_operator_that_would_move_to_another_version_stops_everything(kube, shared_renders, tmp_path, capsys):  # AC-247.8
    repo = five_x_repo(tmp_path)
    f = repo / "operators" / "apps" / "cloudnative-pg.yaml"
    f.write_text(f.read_text().replace(f"targetRevision: {pg_version()}", "targetRevision: 0.1.0"))
    git(repo, "commit", "-qam", "older operator")
    cdir = cluster_dir(shared_renders, tmp_path)
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 1, out
    assert f"cannot migrate: operator cloudnative-pg would move from 0.1.0 to {pg_version()}; update this repo to the last 5.x release first" in out, out
    assert snapshot(repo, cdir) == before


def test_ac_247_8_a_cluster_repo_on_another_platform_release_stops_everything(kube, shared_renders, tmp_path, capsys):  # AC-247.8
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path, platform="5.0.0")
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 1, out
    assert re.search(r"cannot migrate: acme/home is on platform 5\.0\.0, this migration on \S+; run /platform:update in acme/home first", out), out
    assert snapshot(repo, cdir) == before


def test_ac_247_8_an_owner_operator_whose_installed_version_cannot_be_read_stops_everything(kube, shared_renders, tmp_path, capsys):  # AC-247.8
    repo = five_x_repo(tmp_path, owner_dev_doc())
    cdir = cluster_dir(shared_renders, tmp_path)
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 1, out
    assert re.search(r"cannot migrate: the installed version of cloudnative-pg \(operators: owner in dev\) cannot be read through no kube context; "
                     r"pass --context \[ENV=\]<ctx> for a context that reaches that cluster", out), out
    assert snapshot(repo, cdir) == before


def test_ac_247_8_the_unreadable_version_names_the_context_that_was_tried(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.8
    repo = five_x_repo(tmp_path, owner_dev_doc())
    cdir = cluster_dir(shared_renders, tmp_path)
    monkeypatch.setenv("KUBE_DOWN", "1")      # the context does not answer
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, "--context", "dev=k3d-home", cdir=cdir)
    assert rc == 1 and "cannot be read through k3d-home" in out and "operators: owner in dev" in out, out
    assert snapshot(repo, cdir) == before


def test_ac_247_8_an_owner_operator_is_declared_external_at_the_installed_chart_version(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.8
    repo = five_x_repo(tmp_path, owner_dev_doc())
    cdir = cluster_dir(shared_renders, tmp_path)
    monkeypatch.setenv("DEPLOY_CHART", f"cloudnative-pg-{pg_version()}")      # the helm.sh/chart label of the operator Deployment
    rc, out = migrate(capsys, repo, "--context", "dev=k3d-home", cdir=cdir)
    assert rc == 0, out
    listed = yaml.safe_load(git(cdir, "show", "cluster/migrate-shop:cluster.yaml"))
    external = [o["cloudnative-pg"] for o in listed["operators"] if isinstance(o, dict) and "cloudnative-pg" in o]
    assert external == [{"external": pg_version()}], listed["operators"]
    assert "cloudnative-pg" not in [o for o in listed["operators"] if isinstance(o, str)], "never taken over (ADR-140)"


def test_ac_247_8_lgtm_is_listed_when_the_system_installed_it(kube, shared_renders, tmp_path, capsys):  # AC-247.8
    repo = five_x_repo(tmp_path, own_doc(lgtm=True))
    assert (repo / "operators" / "apps" / "lgtm.yaml").is_file(), "the 5.x system installed LGTM under operators/"
    cdir = cluster_dir(shared_renders, tmp_path)
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 0, out
    listed = yaml.safe_load(git(cdir, "show", "cluster/migrate-shop:cluster.yaml"))
    assert "lgtm" in listed["operators"] and "cloudnative-pg" in listed["operators"]


def test_ac_247_8_a_created_cluster_repo_is_private_has_the_topic_and_the_token_step(kube, shared_renders, tmp_path, monkeypatch, capsys):  # AC-247.8
    world = GhWorld(tmp_path, monkeypatch, shared_renders)
    repo = five_x_repo(tmp_path)
    rc, out = migrate(capsys, repo)
    assert rc == 0, out
    calls = world.gh()
    create = [c for c in calls if c.startswith("repo create") and "acme/acme-cluster" in c]
    assert len(create) == 1 and "--private" in create[0] and "--public" not in create[0], calls
    assert any(c.startswith("repo edit") and "acme/acme-cluster" in c and "--add-topic cluster-gitops" in c for c in calls), calls
    assert "gh secret set SYSTEMS_TOKEN -R acme/acme-cluster" in out and "Contents: read" in out
    assert not any(c.startswith("secret set") or c.startswith("pr merge") for c in calls), calls


# ---------------- AC-247.9: the second run ----------------

def first_run_and_merge(capsys, repo, cdir):
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 0, out
    back_to_main(repo, cdir)
    return out


def test_ac_247_9_a_cluster_pr_that_is_not_merged_makes_the_second_run_wait(kube, shared_renders, tmp_path, capsys):  # AC-247.9
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    first_run_and_merge(capsys, repo, cdir)
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 1 and re.search(r"waiting for \S+ to be merged", out), out
    assert snapshot(repo, cdir) == before


def test_ac_247_9_without_a_kube_context_the_takeover_cannot_be_proved(kube, shared_renders, tmp_path, capsys):  # AC-247.9
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    first_run_and_merge(capsys, repo, cdir)
    git(cdir, "merge", "-q", "--no-edit", "cluster/migrate-shop")
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, cdir=cdir)
    assert rc == 1, out
    assert "no kube context reaches the cluster to prove the takeover (tried none): pass --context <ctx> from a machine that reaches it" in out, out
    assert snapshot(repo, cdir) == before


def test_ac_247_9_platform_operators_not_synced_from_the_cluster_repo_stops_the_run(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.9
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    first_run_and_merge(capsys, repo, cdir)
    git(cdir, "merge", "-q", "--no-edit", "cluster/migrate-shop")
    monkeypatch.setenv("APP_REPO", "https://github.com/acme/shop-gitops")      # still synced from the system repo
    monkeypatch.setenv("APP_SYNC", "Synced")
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, "--context", "k3d-home", cdir=cdir)
    assert rc == 1, out
    assert re.search(r"the cluster's platform-operators application is not synced from acme/home yet: in acme/home run "
                     r"KUBE_CONTEXT=k3d-home REPO_TOKEN=<read-only token> devbox run bootstrap( home)?", out), out
    assert snapshot(repo, cdir) == before


def takeover_done(monkeypatch):
    monkeypatch.setenv("APP_REPO", URL_CLUSTER)
    monkeypatch.setenv("APP_SYNC", "Synced")


def test_ac_247_9_after_the_takeover_both_prs_open_and_the_render_is_byte_identical(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.9
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    expected = owner_render_of(repo, tmp_path)
    first_run_and_merge(capsys, repo, cdir)
    git(cdir, "merge", "-q", "--no-edit", "cluster/migrate-shop")
    takeover_done(monkeypatch)
    rc, out = migrate(capsys, repo, "--context", "k3d-home", cdir=cdir)
    assert rc == 0, out
    # the system repo PR: operators/, the keys and the answers are gone, applications/ and bootstrap/ equal the 5.x owner render
    assert "chore/platform-migrate-6" in branches(repo)
    names = git(repo, "ls-tree", "-r", "--name-only", "chore/platform-migrate-6").splitlines()
    assert not any(n.startswith("operators/") for n in names)
    assert tree_of(repo, "chore/platform-migrate-6", "applications/", "bootstrap/") == expected
    system_yaml = yaml.safe_load(git(repo, "show", "chore/platform-migrate-6:applications/shop/system.yaml"))
    assert all("operators" not in env for env in system_yaml["environments"].values())
    answers = git(repo, "show", "chore/platform-migrate-6:.copier-answers.yml")
    assert "property_operators" not in answers and "resource_metrics" not in answers
    changed = git(repo, "diff", "--name-only", "main", "chore/platform-migrate-6").split()
    # nothing else changes: the removals, the answers, the stamp, and the one file the (fake) template update brings, the 6.0 renderer
    for n in changed:
        assert n.startswith("operators/") or n in (".copier-answers.yml", ".platform-version", "applications/shop/system.yaml", "scripts/render.py", "README.md"), \
            f"{n} must not change in the migration"
    # the registration PR in the cluster repo
    reg = [b for b in branches(cdir) if b not in ("main", "cluster/migrate-shop")]
    assert reg, branches(cdir)
    listed = yaml.safe_load(git(cdir, "show", f"{reg[0]}:cluster.yaml"))
    assert listed["systems"]["shop"] == {"repo": "acme/shop-gitops"}


def test_ac_247_9_the_registration_prs_check_passes_once_the_system_repo_pr_is_merged(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.9
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    first_run_and_merge(capsys, repo, cdir)
    git(cdir, "merge", "-q", "--no-edit", "cluster/migrate-shop")
    takeover_done(monkeypatch)
    rc, out = migrate(capsys, repo, "--context", "k3d-home", cdir=cdir)
    assert rc == 0, out
    reg = next(b for b in branches(cdir) if b not in ("main", "cluster/migrate-shop"))
    git(repo, "checkout", "-q", "chore/platform-migrate-6")          # the system repo PR, merged: main serves its tree
    git(cdir, "checkout", "-q", reg)                                  # the registration PR, whose check is run
    s = stubs(tmp_path, monkeypatch)
    shutil.copytree(repo, s["fixtures"] / "acme__shop-gitops", ignore=shutil.ignore_patterns(".git"), dirs_exist_ok=True)
    (s["fixtures"] / "acme__shop-gitops" / ".platform-version").write_text("platform: 6.0.0\n")      # as the release serves it: this checkout is still a 5.x version
    env = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "acme/home", "GH_TOKEN": "gh-token", "SYSTEMS_TOKEN": "systems-token"}
    p = subprocess.run([sys.executable, "scripts/check.py"], cwd=cdir, capture_output=True, text=True, env={**os.environ, **env})
    assert p.returncode == 0, p.stdout + p.stderr
    assert "ERROR" not in p.stdout + p.stderr


def test_ac_247_9_the_hook_jobs_that_waited_for_an_operator_may_differ_and_are_listed(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.9
    repo = five_x_repo(tmp_path, own_doc(backup=True))
    plugin = {n for n in git(repo, "ls-files").splitlines() if n.endswith("plugin-wait-job.yaml")}
    assert plugin, "the 5.x system installed its operators: its database has a plugin wait Job"
    webhook = {n for n in git(repo, "ls-files", "applications/").splitlines() if "webhook" in (repo / n).read_text().lower()}
    assert webhook, "the 5.x bucket-credentials Job waits for the SeaweedFS operator's webhook (#926)"
    cdir = cluster_dir(shared_renders, tmp_path)
    expected = owner_render_of(repo, tmp_path)
    first_run_and_merge(capsys, repo, cdir)
    git(cdir, "merge", "-q", "--no-edit", "cluster/migrate-shop")
    takeover_done(monkeypatch)
    rc, out = migrate(capsys, repo, "--context", "k3d-home", cdir=cdir)
    assert rc == 0, out
    assert tree_of(repo, "chore/platform-migrate-6", "applications/", "bootstrap/") == expected
    differing = {n for n in git(repo, "diff", "--name-only", "main", "chore/platform-migrate-6", "--", "applications/").split()
                 if not n.endswith("/system.yaml")}
    assert plugin <= differing and differing & webhook, differing
    hook_files = {n for n in differing if n.endswith(("/backups/credentials-job.yaml", "/orders-db/kustomization.yaml"))}      # the hook Job and the kustomization that lists it
    assert differing <= plugin | webhook | hook_files, f"only the operator-wait hook Jobs may differ: {sorted(differing - plugin - webhook - hook_files)}"
    body = git(repo, "log", "-1", "--format=%B", "chore/platform-migrate-6")     # local mode: the PR body is the commit message of its branch
    for n in sorted(differing):
        assert n in body, f"the system repo PR body lists {n}"


def test_ac_247_9_a_system_the_cluster_already_lists_needs_one_run_with_only_the_system_pr(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.9
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path, systems={"shop": {"repo": "acme/shop-gitops"}}, operators=["cloudnative-pg"])
    takeover_done(monkeypatch)
    rc, out = migrate(capsys, repo, "--context", "k3d-home", cdir=cdir)
    assert rc == 0, out
    assert "chore/platform-migrate-6" in branches(repo)
    assert branches(cdir) == ["main"], "no operator PR, no registration PR"


def test_ac_247_9_no_flag_skips_the_takeover_check(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.9
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    first_run_and_merge(capsys, repo, cdir)
    git(cdir, "merge", "-q", "--no-edit", "cluster/migrate-shop")
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, cdir=cdir)      # no --context, no current kube context
    assert rc == 1 and "no kube context reaches the cluster to prove the takeover (tried none)" in out, out
    assert snapshot(repo, cdir) == before
    monkeypatch.setenv("KUBE_DOWN", "1")             # a context that does not answer is no proof either
    rc, out = migrate(capsys, repo, "--context", "k3d-home", cdir=cdir)
    assert rc == 1 and "no kube context reaches the cluster to prove the takeover (tried k3d-home)" in out, out
    assert snapshot(repo, cdir) == before and "chore/platform-migrate-6" not in branches(repo)


def test_ac_247_9_template_changes_since_5x_do_not_stop_the_migration_and_are_listed(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.9
    # the repo's own 5.x renderer labels differently from the 6.0 template's: the 5.x owner render differs from the 6.0 render by newer templates only
    repo = five_x_repo(tmp_path, patch=differing_5x)
    cdir = cluster_dir(shared_renders, tmp_path, systems={"shop": {"repo": "acme/shop-gitops"}}, operators=["cloudnative-pg"])
    takeover_done(monkeypatch)
    rc, out = migrate(capsys, repo, "--context", "k3d-home", cdir=cdir)
    assert rc == 0, out
    assert "chore/platform-migrate-6" in branches(repo)
    body = git(repo, "log", "-1", "--format=%B", "chore/platform-migrate-6")     # local mode: the PR body is the commit message of its branch
    heading, _, listed = body.partition("Template changes since")
    assert listed, body
    drift = [ln[2:] for ln in listed.splitlines() if ln.startswith("- ")]
    assert drift and all(n.startswith(("applications/", "bootstrap/")) for n in drift) and any(n.endswith("deployment.yaml") for n in drift), drift


def test_ac_247_9_a_render_that_differs_stops_the_migration_naming_the_files(kube, shared_renders, tmp_path, capsys, monkeypatch):  # AC-247.9
    # a difference the migration itself causes: the update leaves a file that the same renderer does not make of the copy from before the migration
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path, systems={"shop": {"repo": "acme/shop-gitops"}}, operators=["cloudnative-pg"])
    takeover_done(monkeypatch)
    real_execute = update.execute

    def execute_and_leave_a_stray_edit(req):
        report = real_execute(req)
        stray = sorted((req["repo"] / "applications").rglob("deployment.yaml"))[0]
        stray.write_text(stray.read_text() + "# left by the migration\n")
        return report

    monkeypatch.setattr(update, "execute", execute_and_leave_a_stray_edit)
    before = snapshot(repo, cdir)
    rc, out = migrate(capsys, repo, "--context", "k3d-home", cdir=cdir)
    assert rc == 1, out
    m = re.search(r"cannot migrate: the 6\.0 render differs from the 5\.x render: (\S.*)", out)
    assert m, out
    named = [f.strip() for f in m.group(1).split(",")]
    assert named and all(f.startswith(("applications/", "bootstrap/")) for f in named), named
    assert any(f.endswith("deployment.yaml") for f in named), named
    assert snapshot(repo, cdir) == before and "chore/platform-migrate-6" not in branches(repo)


def test_ac_247_9_json_output_has_the_steps_and_the_stop(kube, shared_renders, tmp_path, capsys):  # AC-247.9
    repo = five_x_repo(tmp_path)
    cdir = cluster_dir(shared_renders, tmp_path)
    rc, out = migrate(capsys, repo, "--dry-run", "--json", cdir=cdir)
    assert rc == 0, out
    data = json.loads(out[out.index("{"):])
    assert data["cluster"] == "acme/home" and isinstance(data["why"], str)
    kinds = [s["kind"] for s in data["steps"]]
    assert kinds == ["operators", "bootstrap", "system", "register"], kinds
    assert all(s["state"] in ("todo", "open", "merged", "done", "skipped") for s in data["steps"])
    assert "stopped" in data
