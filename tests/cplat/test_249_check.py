"""Spec 249 acceptance tests, `devbox run check` (scripts/check.py): every listed system's gateway and secret store against the cluster
that runs each environment (AC-249.3), the pull secret that needs external-secrets (AC-249.4) and a system on today's defaults
(AC-249.8, guard).

Contract: design.md section 4. The system repos are fixture directories served by a `gh` stub on PATH; the cluster repo is a shared
Copier render of templates/cluster-gitops."""
import re

import pytest

from cluster_fixtures import ORG, base, cluster_repo, render_ok, script, stubs, system_repo, write_cluster
from support_201 import HOME, LOCAL, SPLIT, TODO_REPO, multi, setup, split_repo, todo
from support_249 import GW, OPS, PULL, SHARED_STORE, exposed_doc

ALPHA = f"{ORG}/alpha-gitops"
HINT_GW = "set gateway: {name: edge-gw, namespace: infra} in " + TODO_REPO
HOME_STORE = {"name": "platform-secrets", "provider": {"fake": {"data": []}}}


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path)
    s = stubs(tmp_path, monkeypatch)
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    return repo, s


def register(repo, systems, doc=None, exceptions=None, **more):
    setup(repo, doc or multi(operators=OPS, systems=systems, **more), exceptions)
    p = script(repo, "render.py")
    assert p.returncode == 0, p.stdout + p.stderr


def check(repo):
    p = script(repo, "check.py")
    return p, p.stdout + p.stderr


def errors(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith("ERROR:")]


# ---------------- AC-249.3: the gateway ----------------

def test_ac_249_3_a_gateway_that_differs_from_the_cluster_of_the_environment_is_one_error_line(world):  # AC-249.3
    repo, s = world
    split_repo(s["fixtures"], exposed_doc())
    register(repo, todo(), exceptions={HOME: {"gateway": GW}})
    p, out = check(repo)
    assert p.returncode == 1, out
    assert errors(out) == ["ERROR: todo (prod): gateway kube-system/traefik-gateway, cluster home declares infra/edge-gw; " + HINT_GW], out
    assert re.search(r"^FAILED: 1 problem\(s\)$", out, re.M)


def test_ac_249_3_the_gateway_is_compared_with_the_cluster_each_environment_runs_on(world):  # AC-249.3
    repo, s = world
    doc = exposed_doc()
    doc["gateway"] = GW      # the system names the gateway of home
    split_repo(s["fixtures"], doc)
    register(repo, todo(), exceptions={HOME: {"gateway": GW}})
    p, out = check(repo)
    assert p.returncode == 1, out
    assert errors(out) == ["ERROR: todo (dev): gateway infra/edge-gw, cluster local declares kube-system/traefik-gateway; "
                           "set gateway: {name: traefik-gateway, namespace: kube-system} in " + TODO_REPO], out


def test_ac_249_3_a_system_that_names_the_clusters_gateway_passes(world):  # AC-249.3
    repo, s = world
    doc = exposed_doc()
    doc["gateway"] = GW
    split_repo(s["fixtures"], doc)
    register(repo, todo(), multi(operators=OPS, systems=todo(), gateway=GW))
    p, out = check(repo)
    assert p.returncode == 0 and not errors(out), out


def test_ac_249_3_an_environment_without_an_exposed_component_is_not_compared(world):  # AC-249.3
    repo, s = world
    split_repo(s["fixtures"], exposed_doc())
    register(repo, todo(), exceptions={LOCAL: {"gateway": GW}})
    p, out = check(repo)
    assert errors(out) == ["ERROR: todo (dev): gateway kube-system/traefik-gateway, cluster local declares infra/edge-gw; " + HINT_GW], out
    assert "todo (staging)" not in out, "staging exposes nothing, so its gateway is never compared"


def test_ac_249_3_an_exposed_external_component_does_not_trigger_the_gateway_comparison(world):  # AC-249.3
    from support_228 import kust_comp
    repo, s = world
    doc = exposed_doc()
    doc["components"]["api"].pop("expose")
    doc["components"]["ai-ops"] = kust_comp(namespace="ai-ops") | {"expose": True}
    split_repo(s["fixtures"], doc)
    register(repo, todo(), multi(operators=OPS, systems=todo(), gateway=GW))
    p, out = check(repo)
    assert not [e for e in errors(out) if "gateway" in e], out
    doc["components"]["api"]["expose"] = True      # the same system with an exposed own component is compared
    split_repo(s["fixtures"], doc)
    assert [e for e in errors(check(repo)[1]) if "gateway" in e], "a non-external exposed component is compared"


def test_ac_249_3_a_repo_with_one_cluster_compares_every_exposed_environment_with_it(world):  # AC-249.3
    repo, s = world
    system_repo(s["fixtures"], ALPHA, exposed_doc("alpha", cluster_keys=None))
    write_cluster(repo, base(operators=OPS, gateway=GW, systems={"alpha": {"repo": ALPHA}}))
    render_ok(repo, repo.joinpath("cluster.yaml").read_text())
    p, out = check(repo)
    assert p.returncode == 1, out
    assert errors(out) == [f"ERROR: alpha (dev): gateway kube-system/traefik-gateway, cluster home declares infra/edge-gw; "
                           f"set gateway: {{name: edge-gw, namespace: infra}} in {ALPHA}",
                           f"ERROR: alpha (prod): gateway kube-system/traefik-gateway, cluster home declares infra/edge-gw; "
                           f"set gateway: {{name: edge-gw, namespace: infra}} in {ALPHA}"], out


# ---------------- AC-249.3: the secret store ----------------

def test_ac_249_3_a_secret_store_that_differs_is_one_error_line_per_environment_that_needs_external_secrets(world):  # AC-249.3
    repo, s = world
    split_repo(s["fixtures"], exposed_doc(secrets=True))
    register(repo, todo(), multi(operators=OPS, systems=todo(), secretStore=SHARED_STORE))
    p, out = check(repo)
    assert p.returncode == 1, out
    want = [f"ERROR: todo ({env}): secretStore platform-secrets, cluster {c} declares shared-store; "
            f"set secretStore: {{name: shared-store, kind: ClusterSecretStore}} in {TODO_REPO}" for env, c in SPLIT.items()]
    assert [e for e in errors(out) if "secretStore" in e] == want, out


def test_ac_249_3_a_store_is_compared_per_cluster_of_the_environment(world):  # AC-249.3
    repo, s = world
    split_repo(s["fixtures"], exposed_doc(secrets=True))
    register(repo, todo(), multi(operators=OPS, systems=todo()), exceptions={LOCAL: {"secretStore": HOME_STORE}})
    p, out = check(repo)
    assert p.returncode == 0 and not errors(out), out
    register(repo, todo(), multi(operators=OPS, systems=todo(), secretStore=SHARED_STORE), exceptions={HOME: {"secretStore": HOME_STORE}})
    p, out = check(repo)
    assert [e.split(":")[1].strip() for e in errors(out) if "secretStore" in e] == ["todo (dev)", "todo (staging)"], out


def test_ac_249_3_a_system_without_secret_keys_is_compared_with_todays_default_store(world):  # AC-249.3
    repo, s = world
    doc = exposed_doc(secrets=True)
    doc.pop("secretStore", None)
    split_repo(s["fixtures"], doc)
    register(repo, todo(), multi(operators=OPS, systems=todo(), secretStore=SHARED_STORE))
    p, out = check(repo)
    assert p.returncode == 1 and "ERROR: todo (dev): secretStore platform-secrets, cluster local declares shared-store; " in out, out


def test_ac_249_3_an_environment_that_needs_no_external_secrets_is_not_compared(world):  # AC-249.3
    repo, s = world
    split_repo(s["fixtures"], exposed_doc())
    register(repo, todo(), multi(operators=OPS, systems=todo(), secretStore=SHARED_STORE, gateway=GW))
    p, out = check(repo)
    assert not [e for e in errors(out) if "secretStore" in e], out
    assert [e for e in errors(out) if "gateway" in e], "the gateway of the exposed environments is still compared"


def test_ac_249_3_a_namespaced_secret_store_of_the_system_is_not_compared(world):  # AC-249.3
    repo, s = world
    doc = exposed_doc(secrets=True)
    doc["secretStore"] = {"name": "own-store", "kind": "SecretStore"}
    split_repo(s["fixtures"], doc)
    register(repo, todo(), multi(operators=OPS, systems=todo(), secretStore=SHARED_STORE, gateway=GW))
    p, out = check(repo)
    assert not [e for e in errors(out) if "secretStore" in e], out
    assert [e for e in errors(out) if "gateway" in e], "the gateway is still compared"


def test_ac_249_3_each_difference_counts_as_one_problem(world):  # AC-249.3
    repo, s = world
    split_repo(s["fixtures"], exposed_doc(secrets=True))
    register(repo, todo(), multi(operators=OPS, systems=todo(), gateway=GW, secretStore=SHARED_STORE))
    p, out = check(repo)
    assert p.returncode == 1, out
    lines = errors(out)
    assert len(lines) == 5 and re.search(rf"^FAILED: {len(lines)} problem\(s\)$", out, re.M), out    # dev+prod gateway, three stores


# ---------------- AC-249.4: a pull secret needs external-secrets ----------------

@pytest.mark.parametrize("operators", [[], ["cloudnative-pg"]])
def test_ac_249_4_a_pull_secret_without_external_secrets_fails_the_check_with_one_line(world, operators):  # AC-249.4
    repo, _ = world
    write_cluster(repo, base(operators=operators, pullSecret=PULL, systems={}))
    p, out = check(repo)
    assert p.returncode == 1, out
    lines = [ln for ln in out.splitlines() if "pullSecret" in ln]
    assert len(lines) == 1 and lines[0].startswith("ERROR: cluster.yaml: pullSecret needs external-secrets on cluster home"), out


def test_ac_249_4_a_cluster_that_lists_external_secrets_passes(world):  # AC-249.4
    repo, _ = world
    register(repo, {}, multi(operators=OPS, pullSecret=PULL))
    p, out = check(repo)
    assert p.returncode == 0, out


# ---------------- AC-249.8: today's defaults pass (guard) ----------------

def test_ac_249_8_a_system_on_todays_defaults_passes_a_cluster_that_declares_nothing(world):  # AC-249.8
    repo, s = world
    split_repo(s["fixtures"], exposed_doc(secrets=True))
    register(repo, todo())
    p, out = check(repo)
    assert p.returncode == 0 and not errors(out), out


def test_ac_249_8_a_system_that_omits_both_keys_passes_a_cluster_that_declares_only_the_store_default(world):  # AC-249.8
    repo, s = world
    doc = exposed_doc(secrets=True)
    doc.pop("secretStore", None)
    doc.pop("gateway", None)
    split_repo(s["fixtures"], doc)
    register(repo, todo(), multi(operators=OPS, systems=todo(), secretStore={"name": "platform-secrets"}))
    p, out = check(repo)
    assert p.returncode == 0 and not errors(out), out
