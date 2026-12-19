"""#1182: `devbox run cluster-up <cluster>` / `cluster-down <cluster>` act on the named cluster, and cluster-down deletes only this
repo's own k3d cluster.

The recipes run the way devbox 0.19 runs a script (`sh <generated file> <args>`: the recipe text with the arguments as positional
parameters), so a recipe that drops "$@" drops the name. k3d, docker, helm and curl are PATH stubs that log every call; no real cluster
is touched."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from cluster_fixtures import cluster_repo, script, stubs, sys_doc, system_repo
from support_201 import HOME, LOCAL, TODO_REPO, multi, render_clusters, todo
from waiting import with_prelude

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
TOOLS = ("k3d", "docker", "helm", "curl")


def devbox_run(repo: Path, recipe: str, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    """`devbox run <recipe> <args>` without devbox: the recipe's text runs with the arguments as "$@"."""
    body = json.loads((repo / "devbox.json").read_text())["shell"]["scripts"][recipe]
    text = body if isinstance(body, str) else "\n".join(body)
    return subprocess.run(["sh", "-c", f"set -e\n{text}", recipe, *args], cwd=repo, capture_output=True, text=True,
                          env={**os.environ, **(env or {})})


def k3d_calls(log: Path) -> list[str]:
    return [ln for ln in log.read_text().splitlines() if ln.startswith("k3d ")]


def deletes(log: Path) -> list[str]:
    return [ln for ln in k3d_calls(log) if ln.startswith("k3d cluster delete")]


# ---------------- cluster repo (templates/cluster-gitops) ----------------

@pytest.fixture()
def clusters(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path)
    s = stubs(tmp_path, monkeypatch, extra=TOOLS)
    render_clusters(repo, multi(operators=["cloudnative-pg"], systems=todo()))
    return repo, s


def test_cluster_down_with_a_name_deletes_that_cluster_only(clusters):
    repo, s = clusters
    p = devbox_run(repo, "cluster-down", HOME)
    assert p.returncode == 0, p.stdout + p.stderr
    assert deletes(s["kube_log"]) == ["k3d cluster delete home-home"]
    assert "home-home" in p.stdout


def test_cluster_down_without_a_name_in_a_repo_with_clusters_deletes_nothing(clusters):
    repo, s = clusters
    p = devbox_run(repo, "cluster-down")
    assert p.returncode != 0
    assert f"clusters: {LOCAL}, {HOME}" in p.stderr
    assert k3d_calls(s["kube_log"]) == []


@pytest.mark.parametrize("args", [("prod",), ("k3d-home-home",), (HOME, LOCAL)])
def test_cluster_down_refuses_a_name_that_is_not_one_cluster_of_this_repo(clusters, args):
    repo, s = clusters
    p = devbox_run(repo, "cluster-down", *args)
    assert p.returncode != 0
    assert "ERROR" in p.stderr
    assert k3d_calls(s["kube_log"]) == []


def test_cluster_up_with_a_name_builds_that_cluster_and_shows_only_its_hosts(clusters):
    repo, s = clusters
    system_repo(s["fixtures"], TODO_REPO, sys_doc("todo"), hostnames={"todo": ["todo.todo-dev.localhost"]})   # a dev host
    p = devbox_run(repo, "cluster-up", HOME, env={"LOCAL_HTTP_PORT": "8098", "STUB_PORT": "8098"})
    out = p.stdout + p.stderr
    assert p.returncode == 0, out
    log = s["kube_log"].read_text()
    assert "k3d cluster create home-home" in log and "home-local" not in log
    assert "todo-dev.localhost" not in out, "home runs only prod; the dev host is not served there"


def test_cluster_up_of_the_cluster_that_runs_dev_shows_the_dev_host(clusters):
    repo, s = clusters
    system_repo(s["fixtures"], TODO_REPO, sys_doc("todo"), hostnames={"todo": ["todo.todo-dev.localhost"]})
    p = devbox_run(repo, "cluster-up", LOCAL, env={"LOCAL_HTTP_PORT": "8098", "STUB_PORT": "8098"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Exposed: http://todo.todo-dev.localhost:8098/" in p.stdout


def test_cluster_up_refuses_an_unknown_name_before_creating_anything(clusters):
    repo, s = clusters
    p = devbox_run(repo, "cluster-up", "prod", env={"LOCAL_HTTP_PORT": "8098"})
    assert p.returncode != 0 and "unknown cluster 'prod'" in p.stderr
    assert k3d_calls(s["kube_log"]) == []


def test_bootstrap_recipe_passes_the_cluster_name(clusters):
    repo, s = clusters
    p = devbox_run(repo, "bootstrap", HOME, env={"KUBE_CONTEXT": "k3d-home-home", "REPO_TOKEN": "tok"})
    assert "name the cluster" not in p.stderr, "the name reached bootstrap.sh"


# ---------------- system repo (templates/gitops-app) ----------------

def gitops(tmp_path: Path, system: str | None = "demo"):
    root = tmp_path / "gitops"
    (root / "applications").mkdir(parents=True)
    if system:
        (root / "applications" / system).mkdir()
    (root / "scripts").mkdir()
    for f in ("local-cluster.sh", "ports.sh", "cluster-pointer.sh"):
        shutil.copy(TEMPLATES / "gitops-app" / "scripts" / f, root / "scripts" / f)
    shutil.copy(TEMPLATES / "gitops-app" / "devbox.json", root / "devbox.json")
    (root / ".copier-answers.yml").write_text("github_org: acme\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    log.touch()
    for tool in ("k3d", "kubectl", "docker"):
        (bin_dir / tool).write_text(with_prelude(f'#!/bin/sh\necho "{tool} $*" >> "{log}"\nexit 0\n'))
        (bin_dir / tool).chmod(0o755)
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "LOCAL_CLUSTER": ""}
    return root, env, log


def test_gitops_cluster_down_deletes_nothing_and_points_to_the_cluster_repo(tmp_path):  # spec 247: the system repo owns no cluster
    root, env, log = gitops(tmp_path)
    p = devbox_run(root, "cluster-down", env=env)
    assert p.returncode == 1
    assert "managed by the cluster repo" in p.stderr and "devbox run cluster-down" in p.stderr
    assert k3d_calls(log) == [] and deletes(log) == []


@pytest.mark.parametrize("arg", ["demo-local", "k3d-demo-local", "other-local"])
def test_gitops_cluster_down_with_any_name_deletes_nothing(tmp_path, arg):
    root, env, log = gitops(tmp_path)
    p = devbox_run(root, "cluster-down", arg, env=env)
    assert p.returncode == 1 and "managed by the cluster repo" in p.stderr
    assert k3d_calls(log) == []


@pytest.mark.parametrize("recipe", ["cluster-down", "cluster-up"])
def test_gitops_cluster_recipes_point_to_the_cluster_repo_for_another_clusters_name(tmp_path, recipe):
    root, env, log = gitops(tmp_path)
    p = devbox_run(root, recipe, "other-local", env=env)
    assert p.returncode == 1
    assert "managed by the cluster repo" in p.stderr and f"devbox run {recipe}" in p.stderr
    assert k3d_calls(log) == []


def test_gitops_cluster_down_without_a_system_never_calls_k3d(tmp_path):
    root, env, log = gitops(tmp_path, system=None)
    p = devbox_run(root, "cluster-down", env=env)
    assert p.returncode == 1 and "managed by the cluster repo" in p.stderr
    assert k3d_calls(log) == []


def test_gitops_cluster_ui_recipe_passes_arguments_to_k9s(tmp_path):
    root, env, log = gitops(tmp_path)
    (tmp_path / "bin" / "k9s").write_text(with_prelude(f'#!/bin/sh\necho "k9s $*" >> "{log}"\n'))
    (tmp_path / "bin" / "k9s").chmod(0o755)
    p = devbox_run(root, "cluster-ui", "--readonly", env=env)
    assert p.returncode == 0, p.stderr
    assert "k9s --context k3d-demo-local -n demo-dev --readonly" in log.read_text()
