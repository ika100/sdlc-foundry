"""Spec 227 acceptance tests, the generated tree's new name (AC-227.9): `rendered/` instead of `cluster/`, the old tree removed by the
render, `render-check` failing beside it, `/platform:update` doing the move in its one commit, a behind cluster's kept renderer
writing `rendered/<cluster>/`, and bootstrap (identity guard and paths) after the move.

Contract: design.md, "The move (AC-227.9)". kubectl answers per kube context (support_201.kube_stub); gh, k3d, docker, helm and curl
are PATH stubs that log every call."""
import json
import os
import subprocess

import pytest

from cluster_fixtures import ORG, cluster_repo, git, render, script, stubs
from support_201 import kube_calls, kube_stub, multi, setup, todo
from support_227 import (HOME, LOCAL, app, extra, lines, load, ok_render, one, pin_later, put, rtree, run_update, snap, to_legacy,
                         update_world, whole)

CTX = "my-ctx"
REPO_URL = f"https://github.com/{ORG}/home"
LEGACY_LINE = ("moved the generated tree cluster/ to rendered/; after the merge run KUBE_CONTEXT=<ctx> REPO_TOKEN=<token> "
               "devbox run bootstrap <cluster> once for each cluster (docs/CLUSTERS.md)")
OLD_ERROR = "ERROR: cluster/ is the generated tree of an earlier release; run devbox run render (it writes rendered/ and removes cluster/)"


@pytest.fixture()
def repo(shared_renders, tmp_path):
    return cluster_repo(shared_renders, tmp_path)


# ---------------- the tree is written to rendered/ and cluster/ goes ----------------

def test_ac_227_9_the_template_starts_with_a_rendered_tree_and_no_cluster_tree(repo):  # AC-227.9
    assert (repo / "rendered" / "kustomization.yaml").is_file()
    assert (repo / "rendered" / "operators-root.yaml").is_file() and (repo / "rendered" / "systems-root.yaml").is_file()
    assert not (repo / "cluster").exists()


def test_ac_227_9_render_writes_rendered_and_removes_the_cluster_tree_of_a_one_cluster_repo(repo):  # AC-227.9
    put(repo, "cluster.yaml", one())
    put(repo, "cluster/operators-root.yaml", "# an earlier release\n")
    put(repo, "cluster/operators/old.yaml", "# stale\n")
    put(repo, "cluster/kustomization.yaml", "# stale\n")
    ok_render(repo)
    assert not (repo / "cluster").exists(), "every file under cluster/ and the emptied directories are removed"
    assert load(repo, "rendered/operators-root.yaml")["spec"]["source"]["path"] == "rendered/operators"
    assert load(repo, "rendered/systems-root.yaml")["spec"]["source"]["path"] == "rendered/systems"
    assert "operators-root.yaml" in load(repo, "rendered/kustomization.yaml")["resources"]


def test_ac_227_9_render_writes_rendered_per_cluster_and_removes_the_cluster_tree(repo):  # AC-227.9
    setup(repo, multi(operators=("cloudnative-pg", "external-secrets")))
    put(repo, "cluster/local/operators-root.yaml", "# an earlier release\n")
    put(repo, "cluster/home/operators-root.yaml", "# an earlier release\n")
    ok_render(repo)
    assert not (repo / "cluster").exists()
    for c in (LOCAL, HOME):
        assert {"operators-root.yaml", "systems-root.yaml", "kustomization.yaml"} <= set(rtree(repo, c))
        assert load(repo, f"rendered/{c}/operators-root.yaml")["spec"]["source"]["path"] == f"rendered/{c}/operators"
        assert load(repo, f"rendered/{c}/systems-root.yaml")["spec"]["source"]["path"] == f"rendered/{c}/systems"


def test_ac_227_9_the_moved_tree_holds_the_same_applications_so_nothing_is_reinstalled(repo):  # AC-227.9
    setup(repo, multi(operators=("cloudnative-pg", "external-secrets"), systems={"todo": {"repo": "acme/todo-gitops"}}))
    ok_render(repo)
    new = {c: rtree(repo, c) for c in (LOCAL, HOME)}
    assert new[LOCAL] and "systems/todo.yaml" in new[LOCAL]
    to_legacy(repo)
    assert (repo / "cluster" / "local" / "operators-root.yaml").is_file() and not (repo / "rendered").exists()
    ok_render(repo)
    assert not (repo / "cluster").exists()
    assert {c: rtree(repo, c) for c in (LOCAL, HOME)} == new, "the children keep their names and content; only the roots' paths moved"


def test_ac_227_9_render_check_fails_while_a_cluster_directory_exists_beside_rendered(repo):  # AC-227.9
    put(repo, "cluster.yaml", one())
    ok_render(repo)
    ok = render(repo, None, "--check")
    assert ok.returncode == 0 and "OK: up to date" in ok.stdout and (repo / "rendered").is_dir(), ok.stdout + ok.stderr
    put(repo, "cluster/operators-root.yaml", "# an earlier release\n")
    p = render(repo, None, "--check")
    assert p.returncode == 1, p.stdout + p.stderr
    assert OLD_ERROR in lines(p.stderr), p.stderr


def test_ac_227_9_the_tree_names_printed_for_the_scripts_are_the_rendered_ones(repo):  # AC-227.9
    put(repo, "cluster.yaml", one())
    assert lines(render(repo, None, "--trees").stdout) == ["home rendered"]
    setup(repo, multi())
    assert lines(render(repo, None, "--trees").stdout) == ["local rendered/local", "home rendered/home"]


def test_ac_227_9_a_cluster_behind_the_first_is_rendered_by_its_kept_renderer_into_rendered(repo):  # AC-227.9
    setup(repo, multi())
    pin_later(repo)
    p = ok_render(repo)
    assert any(ln.startswith("BEHIND: cluster home") for ln in lines(p.stdout))
    spec = json.loads((repo / ".platform" / "releases" / "4.12.0" / "stdin.json").read_text())
    assert spec["tree"] == "rendered/home" and spec["version"] == 1
    assert rtree(repo, HOME)["operators-root.yaml"] == "# kept: rendered/home\n"
    assert not (repo / "cluster").exists()


# ---------------- /platform:update ----------------

def test_ac_227_9_an_update_moves_the_tree_in_its_one_commit_and_names_it_in_one_line(shared_renders, tmp_path, monkeypatch):  # AC-227.9
    repo = update_world(shared_renders, tmp_path, monkeypatch)
    assert (repo / "cluster" / "local" / "operators-root.yaml").is_file(), "the repo starts with the tree of an earlier release"
    before = git(repo, "rev-parse", "HEAD").strip()
    report = run_update(repo)
    assert [d for d in report.did if d.startswith("moved the generated tree")] == [LEGACY_LINE]
    assert not (repo / "cluster").exists() and (repo / "rendered" / "local" / "operators-root.yaml").is_file()
    assert git(repo, "rev-list", "--count", f"{before}..HEAD").strip() == "1", "one commit"
    names = git(repo, "show", "--no-renames", "--name-status", "--format=", "HEAD")
    assert any(ln.startswith("D\tcluster/local/") for ln in names.splitlines()) and any(ln.startswith("A\trendered/local/") for ln in names.splitlines())
    assert git(repo, "status", "--porcelain").strip() == ""
    assert render(repo, None, "--check").returncode == 0


def test_ac_227_9_an_update_of_a_one_cluster_repo_names_the_move_without_a_cluster_name(shared_renders, tmp_path, monkeypatch):  # AC-227.9
    repo = update_world(shared_renders, tmp_path, monkeypatch, clusters=None)
    report = run_update(repo)
    moved = [d for d in report.did if d.startswith("moved the generated tree cluster/ to rendered/")]
    assert len(moved) == 1 and "devbox run bootstrap" in moved[0] and "<cluster>" not in moved[0] and moved[0].endswith("(docs/CLUSTERS.md)")
    assert not (repo / "cluster").exists() and (repo / "rendered" / "operators-root.yaml").is_file()


def test_ac_227_9_an_update_of_a_repo_that_already_has_rendered_names_no_move(shared_renders, tmp_path, monkeypatch):  # AC-227.9
    repo = update_world(shared_renders, tmp_path, monkeypatch, legacy=False)
    report = run_update(repo)
    assert (repo / "rendered" / "local" / "operators-root.yaml").is_file()
    assert not [d for d in report.did if d.startswith("moved the generated tree")]


# ---------------- bootstrap after the move ----------------

TOOLS = ("k3d", "docker", "helm", "curl")


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path)
    stubs(tmp_path, monkeypatch, extra=TOOLS)
    log = kube_stub(tmp_path, monkeypatch, reachable=(CTX,))
    return repo, log


def boot(repo, name=None, **env):
    e = {"KUBE_CONTEXT": CTX, "REPO_TOKEN": "tok-123", **env}
    base_env = {k: v for k, v in os.environ.items() if k not in ("KUBE_CONTEXT", "REPO_TOKEN")}
    return subprocess.run(["bash", "scripts/bootstrap.sh", *([name] if name else [])], cwd=repo, capture_output=True, text=True, env={**base_env, **e})


def applied(log):
    return [ln for ln in kube_calls(log) if " apply " in f" {ln} " and "--dry-run" not in ln]


def clustered(repo):
    setup(repo, multi(operators=["cloudnative-pg", "external-secrets"], systems=todo()))
    ok_render(repo)
    assert (repo / "rendered" / "home" / "operators-root.yaml").is_file(), "the render wrote rendered/home/"


def test_ac_227_9_bootstrap_applies_the_roots_of_the_rendered_tree(world):  # AC-227.9
    repo, log = world
    clustered(repo)
    p = boot(repo, HOME)
    assert p.returncode == 0, p.stdout + p.stderr
    calls = kube_calls(log)
    ops = [i for i, ln in enumerate(calls) if "rendered/home/operators-root.yaml" in ln]
    systems = [i for i, ln in enumerate(calls) if "rendered/home/systems-root.yaml" in ln]
    assert ops and systems and ops[0] < systems[0], calls
    assert not any("cluster/home/" in ln or "rendered/local/" in ln for ln in calls)


def test_ac_227_9_bootstrap_of_a_one_cluster_repo_applies_rendered_roots(world):  # AC-227.9
    repo, log = world
    put(repo, "cluster.yaml", one())
    ok_render(repo)
    assert boot(repo).returncode == 0
    calls = kube_calls(log)
    assert any("rendered/operators-root.yaml" in ln for ln in calls) and any("rendered/systems-root.yaml" in ln for ln in calls)


def test_ac_227_9_a_context_still_syncing_the_old_path_of_the_same_cluster_may_be_bootstrapped_again(world):  # AC-227.9
    repo, log = world
    clustered(repo)
    p = boot(repo, HOME, KUBE_OPERATORS_SOURCE=f"{REPO_URL} cluster/home/operators")
    assert p.returncode == 0, p.stdout + p.stderr
    assert any("rendered/home/operators-root.yaml" in ln for ln in applied(log)), "the roots are applied with the new path"


@pytest.mark.parametrize("source", ["rendered/local/operators", "cluster/local/operators"])
def test_ac_227_9_a_context_that_runs_another_cluster_of_this_repo_stops_the_bootstrap(world, source):  # AC-227.9
    repo, log = world
    clustered(repo)
    p = boot(repo, HOME, KUBE_OPERATORS_SOURCE=f"{REPO_URL} {source}")
    assert p.returncode == 1, p.stdout + p.stderr
    assert (f"ERROR: {CTX} already runs cluster local of this repo (platform-operators syncs {source}); "
            "bootstrapping home there would replace it. Nothing was changed.") in p.stderr
    assert applied(log) == []


def test_ac_227_9_the_same_cluster_at_its_rendered_path_may_be_bootstrapped_again(world):  # AC-227.9
    repo, log = world
    clustered(repo)
    assert boot(repo, HOME, KUBE_OPERATORS_SOURCE=f"{REPO_URL} rendered/home/operators").returncode == 0


@pytest.mark.parametrize("source", ["rendered/operators", "cluster/operators"])
def test_ac_227_9_the_one_cluster_path_belongs_to_the_first_cluster_only(world, source):  # AC-227.9
    repo, log = world
    clustered(repo)
    log.write_text("")
    p = boot(repo, HOME, KUBE_OPERATORS_SOURCE=f"{REPO_URL} {source}")
    assert p.returncode == 1 and "bootstrapping home there would replace it. Nothing was changed." in p.stderr
    assert applied(log) == []
    q = boot(repo, LOCAL, KUBE_OPERATORS_SOURCE=f"{REPO_URL} {source}")
    assert q.returncode == 0, q.stdout + q.stderr
    assert any("rendered/local/operators-root.yaml" in ln for ln in applied(log))


def test_ac_227_9_the_extras_and_the_rendered_files_are_what_the_roots_sync_after_the_move(repo):  # AC-227.9
    setup(repo, multi())
    extra(repo, HOME, "runner.yaml", app("runner"))
    ok_render(repo)
    before = snap(repo, "clusters")
    to_legacy(repo)
    ok_render(repo)
    assert snap(repo, "clusters") == before
    assert "extras/runner.yaml" in rtree(repo, HOME) and not (repo / "cluster").exists()
    assert not [k for k in whole(repo) if k.startswith("cluster/")]


def test_ac_227_9_a_second_render_after_the_move_changes_no_file(repo):  # AC-227.9
    put(repo, "cluster.yaml", one())
    put(repo, "cluster/operators-root.yaml", "# an earlier release\n")
    ok_render(repo)
    assert (repo / "rendered" / "operators-root.yaml").is_file() and not (repo / "cluster").exists()
    again = ok_render(repo)
    assert lines(again.stdout)[-1] == "rendered (0 file(s) changed)"
    assert script(repo, "render.py", "--check").returncode == 0
