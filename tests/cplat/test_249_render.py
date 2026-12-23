"""Spec 249 acceptance tests, the cluster renderer: `gateway` and `pullSecret` in cluster.yaml and the exception files (AC-249.1), the
pullSecret-needs-external-secrets error that `devbox run render` shares with check (AC-249.4), the rendered pull-secret files
(AC-249.5, AC-249.6) and a repo without the new keys (AC-249.8, guard).

Contract: design.md "Contract" sections 1 to 3. The cluster repo is a shared Copier render of templates/cluster-gitops (cluster_fixtures);
`scripts/render.py` runs as a script, like `devbox run render`."""
import json

import pytest
import yaml

from cluster_fixtures import base, cluster_repo, render, render_ok, rendered, script
from support_201 import fails, multi, render_clusters, run_render, stdout_lines
from support_249 import (DEFAULT_GW, EXCEPTION_KEYS_249, ES, EXTERNAL_HINT, EXTERNAL_STORE, GW, HOME, KEYS_249, LOCAL, OPS, PULL, SHARED_STORE,
                         VAULT, credentials_image, relative)


@pytest.fixture()
def repo(shared_renders, tmp_path):
    return cluster_repo(shared_renders, tmp_path)


def docs_of(repo, rel):
    return [d for d in yaml.safe_load_all((repo / rel).read_text()) if d]


# ---------------- AC-249.1: declaring gateway and pullSecret ----------------

def test_ac_249_1_a_shared_gateway_and_pull_secret_appear_the_same_in_each_clusters_tree(repo):  # AC-249.1
    render_clusters(repo, multi(operators=OPS, gateway=GW, pullSecret=PULL))
    local, home = relative(rendered(repo), LOCAL), relative(rendered(repo), HOME)
    assert local["operators/pull-secret.yaml"] == home["operators/pull-secret.yaml"]
    assert yaml.safe_load(local["external.yaml"]) == {"gateway": "infra/edge-gw"} == yaml.safe_load(home["external.yaml"])


def test_ac_249_1_a_gateway_exception_changes_only_that_clusters_record_and_prints_one_line(repo):  # AC-249.1
    render_clusters(repo, multi(operators=OPS, gateway=GW))
    before = rendered(repo)
    p = run_render(repo, multi(operators=OPS, gateway=GW), {HOME: {"gateway": {"name": "other-gw", "namespace": "infra2"}}})
    assert p.returncode == 0, p.stderr
    after = rendered(repo)
    assert relative(after, LOCAL) == relative(before, LOCAL), "the other cluster's tree is untouched"
    assert {k for k in after if after[k] != before.get(k)} == {f"rendered/{HOME}/external.yaml"}
    assert yaml.safe_load(after[f"rendered/{HOME}/external.yaml"]) == {"gateway": "infra2/other-gw"}
    assert "EXCEPTION: cluster home: gateway: infra2/other-gw (shared: infra/edge-gw)" in stdout_lines(p)


def test_ac_249_1_a_pull_secret_exception_changes_only_that_clusters_file_and_prints_one_line(repo):  # AC-249.1
    doc = multi(operators=OPS, pullSecret=PULL)
    render_clusters(repo, doc)
    before = rendered(repo)
    p = run_render(repo, doc, {HOME: {"pullSecret": {"key": "home-read", "registry": "registry.example.com"}}})
    assert p.returncode == 0, p.stderr
    after = rendered(repo)
    assert relative(after, LOCAL) == relative(before, LOCAL)
    assert "key: home-read" not in after[f"rendered/{LOCAL}/operators/pull-secret.yaml"]
    home_docs = {d["kind"]: d for d in docs_of(repo, f"rendered/{HOME}/operators/pull-secret.yaml")}
    keys = {d["remoteRef"]["key"] for d in home_docs["ClusterExternalSecret"]["spec"]["externalSecretSpec"]["data"]}
    assert keys == {"home-read"}
    assert ("EXCEPTION: cluster home: pullSecret: key home-read, registry registry.example.com, name ghcr-pull "
            "(shared: key ghcr-read, registry ghcr.io, name ghcr-pull)") in stdout_lines(p)


def test_ac_249_1_a_pull_secret_exception_without_a_shared_one_names_none(repo):  # AC-249.1
    p = run_render(repo, multi(operators=OPS), {HOME: {"pullSecret": PULL}})
    assert p.returncode == 0, p.stderr
    assert "EXCEPTION: cluster home: pullSecret: key ghcr-read, registry ghcr.io, name ghcr-pull (shared: none)" in stdout_lines(p)
    files = rendered(repo)
    assert f"rendered/{HOME}/operators/pull-secret.yaml" in files and f"rendered/{LOCAL}/operators/pull-secret.yaml" not in files


def test_ac_249_1_effective_reports_the_gateway_and_the_pull_secret_of_each_cluster(repo):  # AC-249.1
    setup_doc = multi(operators=OPS, gateway=GW, pullSecret={"key": "k", "registry": "r.example.com", "name": "pull"})
    p = run_render(repo, setup_doc, {HOME: {"gateway": DEFAULT_GW}})
    assert p.returncode == 0, p.stdout + p.stderr
    eff = json.loads(script(repo, "render.py", "--effective").stdout)
    by = {c["name"]: c for c in eff["clusters"]}
    assert by[LOCAL].get("gateway") == GW and by[HOME].get("gateway") == DEFAULT_GW
    assert by[LOCAL].get("pull") == {"entry": "k", "registry": "r.example.com", "name": "pull"} == by[HOME].get("pull")


def test_ac_249_1_without_the_keys_the_effective_gateway_is_the_default_and_there_is_no_pull_secret(repo):  # AC-249.1
    render_clusters(repo, multi(operators=OPS))
    eff = json.loads(script(repo, "render.py", "--effective").stdout)
    for c in eff["clusters"]:
        assert c.get("gateway") == DEFAULT_GW and "pull" in c and c["pull"] is None


def test_ac_249_1_the_external_record_lists_the_gateway_between_operators_and_the_store(repo):  # AC-249.1
    render_clusters(repo, multi(operators=OPS, gateway=GW, secretStore=EXTERNAL_STORE))
    record = yaml.safe_load((repo / "rendered" / LOCAL / "external.yaml").read_text())
    assert list(record) == ["gateway", "secretStore"] and record["gateway"] == "infra/edge-gw"


def test_ac_249_1_a_repo_without_clusters_accepts_both_keys(repo):  # AC-249.1
    out = render_ok(repo, base(operators=OPS, gateway=GW, pullSecret=PULL))
    assert "rendered/operators/pull-secret.yaml" in out
    assert yaml.safe_load(out["rendered/external.yaml"]) == {"gateway": "infra/edge-gw"}


def test_ac_249_1_a_second_render_changes_no_file(repo):  # AC-249.1
    render_clusters(repo, multi(operators=OPS, gateway=GW, pullSecret=PULL))
    before = rendered(repo)
    p = render(repo, None)
    assert p.returncode == 0 and stdout_lines(p)[-1] == "rendered (0 file(s) changed)", p.stdout + p.stderr
    assert rendered(repo) == before
    assert script(repo, "render.py", "--check").returncode == 0


@pytest.mark.parametrize("override, message", [
    ({"bogus": 1}, f"unknown key 'bogus' (allowed: {KEYS_249})"),
    ({"gateway": "edge"}, "gateway must be a mapping {name, namespace}"),
    ({"gateway": {"name": "edge-gw", "bogus": 1}}, "gateway: unknown key 'bogus' (allowed: name, namespace)"),
    ({"gateway": {"name": "Edge_GW", "namespace": "infra"}}, "gateway.name: 'Edge_GW' must be a lowercase DNS name"),
    ({"gateway": {"name": "edge-gw", "namespace": "Infra_NS"}},
     "gateway.namespace: 'Infra_NS' must be a lowercase DNS label of at most 63 characters"),
    ({"pullSecret": "ghcr-read"}, "pullSecret must be a mapping {key, registry, name}"),
    ({"pullSecret": {"key": "k", "bogus": 1}}, "pullSecret: unknown key 'bogus' (allowed: key, registry, name)"),
    ({"pullSecret": {"registry": "ghcr.io"}}, "pullSecret.key is required: the secret store entry that holds username and token"),
    ({"pullSecret": {"key": ""}}, "pullSecret.key must be a non-empty string"),
    ({"pullSecret": {"key": "k", "registry": "Bad Host"}}, "pullSecret.registry: 'Bad Host' must be a registry host, e.g. ghcr.io"),
    ({"pullSecret": {"key": "k", "name": "Bad_Name"}}, "pullSecret.name: 'Bad_Name' must be a lowercase DNS name"),
], ids=["unknown-key", "gateway-scalar", "gateway-subkey", "gateway-name", "gateway-namespace", "pull-scalar", "pull-subkey", "pull-no-key",
        "pull-empty-key", "pull-registry", "pull-name"])
def test_ac_249_1_a_bad_shared_value_fails_with_one_line_naming_the_problem(repo, override, message):  # AC-249.1
    fails(repo, {**multi(operators=OPS), **override}, message)


@pytest.mark.parametrize("exception, message", [
    ({"systems": {}}, f"'systems' is not a shared setting a cluster can override (allowed: {EXCEPTION_KEYS_249})"),
    ({"gateway": {"name": "edge-gw", "bogus": 1}}, "gateway: unknown key 'bogus' (allowed: name, namespace)"),
    ({"pullSecret": {"registry": "ghcr.io"}}, "pullSecret.key is required: the secret store entry that holds username and token"),
], ids=["not-shared", "gateway", "pull-no-key"])
def test_ac_249_1_a_bad_exception_fails_with_one_line_naming_the_exception_file(repo, exception, message):  # AC-249.1
    fails(repo, multi(operators=OPS), message, file="clusters/home/cluster.yaml", exceptions={HOME: exception})


# ---------------- AC-249.4: a pull secret needs external-secrets ----------------

def test_ac_249_4_a_shared_pull_secret_without_external_secrets_fails_the_render(repo):  # AC-249.4
    fails(repo, multi(operators=["cloudnative-pg"], pullSecret=PULL),
          f"pullSecret needs external-secrets on cluster home: {EXTERNAL_HINT}")


def test_ac_249_4_an_exception_that_leaves_external_secrets_out_fails_the_render(repo):  # AC-249.4
    fails(repo, multi(operators=OPS, pullSecret=PULL), f"pullSecret needs external-secrets installed on cluster home: {EXTERNAL_HINT}",
          file="clusters/home/cluster.yaml", exceptions={HOME: {"operators": {ES: False}}})


def test_ac_249_4_an_exception_pull_secret_on_a_cluster_without_external_secrets_fails_the_render(repo):  # AC-249.4
    fails(repo, multi(operators=["cloudnative-pg"]), f"pullSecret needs external-secrets installed on cluster home: {EXTERNAL_HINT}",
          file="clusters/home/cluster.yaml", exceptions={HOME: {"pullSecret": PULL}})


def test_ac_249_4_an_external_external_secrets_operator_satisfies_it(repo):  # AC-249.4
    p = run_render(repo, multi(operators=["cloudnative-pg", {ES: {"external": "2.12.0"}}], pullSecret=PULL))
    assert p.returncode == 0, p.stderr
    q = run_render(repo, multi(operators=OPS, pullSecret=PULL), {HOME: {"operators": {ES: {"external": "2.12.0"}}}})
    assert q.returncode == 0, q.stderr


# ---------------- AC-249.5, AC-249.6: the rendered pull-secret files ----------------

def test_ac_249_5_the_tree_holds_the_pull_secret_file_listed_after_the_last_operator_without_a_gitkeep(repo):  # AC-249.5
    render_clusters(repo, multi(operators=OPS, pullSecret=PULL))
    files = relative(rendered(repo), LOCAL)
    assert "operators/pull-secret.yaml" in files and "operators/.gitkeep" not in files
    resources = yaml.safe_load(files["kustomization.yaml"])["resources"]
    operators = [i for i, r in enumerate(resources) if r.startswith("operators/")]
    assert resources[operators[-1]] == "operators/pull-secret.yaml" and resources.count("operators/pull-secret.yaml") == 1


def test_ac_249_5_the_documents_come_in_the_contracts_order_with_their_sync_waves(repo):  # AC-249.5
    render_clusters(repo, multi(operators=OPS, pullSecret=PULL))
    docs = docs_of(repo, f"rendered/{LOCAL}/operators/pull-secret.yaml")
    assert [d["kind"] for d in docs] == ["Namespace", "ServiceAccount", "ClusterRole", "ClusterRoleBinding", "ConfigMap", "Job",
                                         "ClusterExternalSecret", "CronJob"]
    waves = [d["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] for d in docs]
    assert waves == ["1", "1", "1", "1", "1", "2", "3", "3"]


def test_ac_249_5_the_cluster_external_secret_selects_system_namespaces_and_builds_the_docker_config(repo):  # AC-249.5
    render_clusters(repo, multi(operators=OPS, secretStore=SHARED_STORE, pullSecret={"key": "ghcr-read", "registry": "ghcr.io"}))
    ces = {d["kind"]: d for d in docs_of(repo, f"rendered/{LOCAL}/operators/pull-secret.yaml")}["ClusterExternalSecret"]
    spec = ces["spec"]
    assert spec["externalSecretName"] == "ghcr-pull"
    assert spec["namespaceSelectors"] == [{"matchLabels": {"app.kubernetes.io/managed-by": "gitops-app"},
                                           "matchExpressions": [{"key": "cluster-gitops/pull-secret", "operator": "DoesNotExist"}]}]
    inner = spec["externalSecretSpec"]
    assert inner["secretStoreRef"] == {"kind": "ClusterSecretStore", "name": "shared-store"}
    assert inner["target"]["template"]["type"] == "kubernetes.io/dockerconfigjson"
    assert inner["target"]["creationPolicy"] == "Owner" and inner["target"]["deletionPolicy"] == "Delete"
    assert inner["data"] == [{"secretKey": "username", "remoteRef": {"key": "ghcr-read", "property": "username"}},
                             {"secretKey": "token", "remoteRef": {"key": "ghcr-read", "property": "token"}}]
    config = inner["target"]["template"]["data"][".dockerconfigjson"]
    assert '"ghcr.io"' in config and 'b64enc' in config and "password" not in config


def test_ac_249_5_the_secret_name_and_registry_follow_the_declaration(repo):  # AC-249.5
    render_clusters(repo, multi(operators=OPS, pullSecret={"key": "k", "registry": "registry.example.com:5000", "name": "pull"}))
    docs = {d["kind"]: d for d in docs_of(repo, f"rendered/{LOCAL}/operators/pull-secret.yaml")}
    ces = docs["ClusterExternalSecret"]["spec"]
    assert ces["externalSecretName"] == "pull" and ces["externalSecretSpec"]["target"]["name"] == "pull"
    assert '"registry.example.com:5000"' in ces["externalSecretSpec"]["target"]["template"]["data"][".dockerconfigjson"]
    assert docs["ConfigMap"]["data"]["NAME"] == "pull" and docs["ConfigMap"]["data"]["REGISTRY"] == "registry.example.com:5000"


def test_ac_249_5_the_reconciler_runs_on_the_platforms_pinned_image(repo):  # AC-249.5
    render_clusters(repo, multi(operators=OPS, pullSecret=PULL))
    docs = {d["kind"]: d for d in docs_of(repo, f"rendered/{LOCAL}/operators/pull-secret.yaml")}
    image = credentials_image()
    assert docs["Job"]["spec"]["template"]["spec"]["containers"][0]["image"] == image
    assert docs["CronJob"]["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["image"] == image


def test_ac_249_5_no_credential_value_is_rendered_printed_or_read(repo, monkeypatch):  # AC-249.5
    dummy = "ghp_dummyTokenValue0123456789"
    monkeypatch.setenv("PULL_TOKEN", dummy)
    monkeypatch.setenv("GH_TOKEN", dummy)
    p = run_render(repo, multi(operators=OPS, pullSecret=PULL))
    assert p.returncode == 0, p.stdout + p.stderr
    assert (repo / "rendered" / LOCAL / "operators" / "pull-secret.yaml").is_file()
    second = render(repo, None)
    checked = script(repo, "render.py", "--check")
    checked_systems = script(repo, "check.py")
    for out in (p, second, checked, checked_systems):
        assert dummy not in out.stdout + out.stderr
    assert not [k for k, v in rendered(repo).items() if dummy in v]


def test_ac_249_5_removing_the_pull_secret_removes_the_file_and_restores_the_placeholder(repo):  # AC-249.5
    render_clusters(repo, multi(operators=OPS, pullSecret=PULL))
    render_clusters(repo, multi(operators=OPS))
    files = relative(rendered(repo), LOCAL)
    assert "operators/pull-secret.yaml" not in files
    assert "operators/pull-secret.yaml" not in yaml.safe_load(files["kustomization.yaml"])["resources"]


def test_ac_249_6_the_selector_leaves_every_namespace_marked_as_a_conflict_alone(repo):  # AC-249.6
    render_clusters(repo, multi(operators=OPS, pullSecret=PULL))
    ces = {d["kind"]: d for d in docs_of(repo, f"rendered/{LOCAL}/operators/pull-secret.yaml")}["ClusterExternalSecret"]
    selector = ces["spec"]["namespaceSelectors"][0]
    assert {"key": "cluster-gitops/pull-secret", "operator": "DoesNotExist"} in selector["matchExpressions"]


def test_ac_249_5_cluster_up_gets_entry_secret_name_and_store_provider_from_effective(repo):  # AC-249.5
    run_render(repo, multi(operators=OPS, pullSecret={"key": "k", "registry": "r.example.com", "name": "pull"}), {HOME: {"secretStore": VAULT}})
    eff = {c["name"]: c for c in json.loads(script(repo, "render.py", "--effective").stdout)["clusters"]}
    assert (eff[LOCAL]["pull"]["entry"], eff[LOCAL]["pull"]["name"], eff[LOCAL]["store"]["provider"]) == ("k", "pull", "kubernetes")
    assert (eff[HOME]["pull"]["entry"], eff[HOME]["pull"]["name"], eff[HOME]["store"]["provider"]) == ("k", "pull", "vault")
    up = (repo / "scripts" / "cluster-up.sh").read_text()
    for field in (".pull.entry", ".pull.name", ".store.provider"):
        assert field in up
    assert "--effective" in up and "--pull-secret" not in up
    assert script(repo, "render.py", "--pull-secret", LOCAL).returncode == 2   # the flag is gone


def test_ac_249_5_an_external_store_has_no_provider_and_no_pull_secret_shows_as_null_in_effective(repo):  # AC-249.5
    render_clusters(repo, multi(operators=OPS, secretStore=EXTERNAL_STORE, pullSecret=PULL))
    local = next(c for c in json.loads(script(repo, "render.py", "--effective").stdout)["clusters"] if c["name"] == LOCAL)
    assert local["store"]["provider"] is None and local["pull"]["entry"] == "ghcr-read"
    render_clusters(repo, multi(operators=OPS))
    local = next(c for c in json.loads(script(repo, "render.py", "--effective").stdout)["clusters"] if c["name"] == LOCAL)
    assert local["pull"] is None


# ---------------- AC-249.8: a repo that declares neither key renders as before (guard) ----------------

def test_ac_249_8_without_the_keys_no_pull_secret_file_and_no_external_record_appear(repo):  # AC-249.8
    render_clusters(repo, multi(operators=OPS))
    for c in (LOCAL, HOME):
        files = relative(rendered(repo), c)
        assert "operators/pull-secret.yaml" not in files and "external.yaml" not in files
    p = render(repo, None)
    assert stdout_lines(p)[-1] == "rendered (0 file(s) changed)" and not [ln for ln in stdout_lines(p) if ln.startswith("EXCEPTION")]


def test_ac_249_8_the_tree_of_a_repo_without_the_keys_is_the_one_recorded_by_the_125_layout(repo):  # AC-249.8
    out = render_ok(repo, base(operators=OPS, systems={"todo": {"repo": "acme/todo-gitops"}}))
    assert sorted(out) == ["rendered/kustomization.yaml", "rendered/operators-root.yaml", "rendered/operators/cloudnative-pg.yaml",
                           "rendered/operators/external-secrets.yaml", "rendered/operators/secret-store.yaml", "rendered/systems-root.yaml",
                           "rendered/systems/todo.yaml"]
    assert yaml.safe_load(out["rendered/kustomization.yaml"])["resources"] == [
        "operators-root.yaml", "systems-root.yaml", "operators/cloudnative-pg.yaml", "operators/external-secrets.yaml",
        "operators/secret-store.yaml", "systems/todo.yaml"]
    for op in ("cloudnative-pg", "external-secrets"):
        doc = yaml.safe_load(out[f"rendered/operators/{op}.yaml"])
        assert doc["kind"] == "Application" and doc["metadata"]["name"] == f"operator-{op}"
    again = render_ok(repo, base(operators=OPS, systems={"todo": {"repo": "acme/todo-gitops"}}))
    assert again == out, "a second render is byte-identical"


def test_ac_249_8_a_repo_without_clusters_and_without_the_keys_keeps_its_placeholder(repo):  # AC-249.8
    out = render_ok(repo, base(operators=[]))
    assert "rendered/operators/.gitkeep" in out and "rendered/operators/pull-secret.yaml" not in out
    assert not [k for k in out if k.endswith("external.yaml")]


def test_ac_249_1_a_declared_default_gateway_only_adds_the_record(repo):  # AC-249.1
    render_clusters(repo, multi(operators=OPS))
    before = rendered(repo)
    render_clusters(repo, multi(operators=OPS, gateway=DEFAULT_GW))
    after = rendered(repo)
    assert {k for k in after if after[k] != before.get(k)} == {f"rendered/{c}/external.yaml" for c in (LOCAL, HOME)}
    assert yaml.safe_load(after[f"rendered/{LOCAL}/external.yaml"]) == {"gateway": "kube-system/traefik-gateway"}
