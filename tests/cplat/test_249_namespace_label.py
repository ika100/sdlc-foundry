"""Spec 249 acceptance tests, the system renderer: every namespace an environment deploys to carries the label that the cluster's pull
secret selects (AC-249.5), also the namespace of an external component (`external.envNamespace`, `external.namespace`).

Contract: design.md decision 3. The renderer runs as a script in a hand-built checkout, like `devbox run render` (spec 228 helpers)."""
import yaml

from resources_fixtures import comp, db, system as resource_system
from support_228 import ENVS, PER_ENV, application, helm_comp, kust_comp, ok
from support_228 import system as system_228

APP = "applications/shop"
LABEL = {"labels": {"app.kubernetes.io/managed-by": "gitops-app"}}
NOT_AN_ENVIRONMENT = ("-backup-", "-engine-")


def system(comp, clusters=None) -> dict:
    """support_228.system with the fixture's api running in every environment (user decision at the stop of 249, 2026-12-12)."""
    doc = system_228(comp, clusters)
    doc["components"]["api"]["instances"] = {env: {} for env in ENVS}
    return doc


def sets(root, env=None) -> dict[str, dict]:
    text = (root / APP / ("applicationset.yaml" if env is None else f"applicationset-{env}.yaml")).read_text()
    return {d["metadata"]["name"]: d for d in yaml.safe_load_all(text) if d}


def sync(doc) -> dict:
    return doc["spec"]["template"]["spec"]["syncPolicy"]


def test_ac_249_5_the_component_applicationsets_label_the_namespace_they_create(tmp_path):  # AC-249.5
    ok(tmp_path, system(kust_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    found = sets(tmp_path)
    for env in ENVS:
        assert sync(found[f"shop-{env}"]).get("managedNamespaceMetadata") == LABEL
        assert "CreateNamespace=true" in sync(found[f"shop-{env}"])["syncOptions"]


def test_ac_249_5_the_addons_and_policies_applicationsets_label_it_too(tmp_path):  # AC-249.5
    doc = resource_system({"orders-db": db()}, {"api": comp("api", ["orders-db"])})
    doc["environments"]["dev"]["policy"] = "audit"
    ok(tmp_path, doc)
    found = sets(tmp_path)
    labelled = [n for n in found if "-addons-" in n or "-policies-" in n or n in {f"shop-{e}" for e in ENVS}]
    assert any("-addons-" in n for n in labelled) and any("-policies-" in n for n in labelled)
    for name in labelled:
        assert sync(found[name]).get("managedNamespaceMetadata") == LABEL, name


def test_ac_249_5_applicationsets_that_do_not_deploy_into_an_environment_namespace_get_no_label(tmp_path):  # AC-249.5
    ok(tmp_path, system(kust_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    found = sets(tmp_path)
    assert all(sync(found[f"shop-{env}"]).get("managedNamespaceMetadata") == LABEL for env in ENVS)
    for name, doc in found.items():
        if any(part in name for part in NOT_AN_ENVIRONMENT):
            assert "managedNamespaceMetadata" not in sync(doc), name


def test_ac_249_5_a_kustomize_external_deploys_into_its_resolved_namespace(tmp_path):  # AC-249.5
    ok(tmp_path, system(kust_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    found = sets(tmp_path)
    want = {"dev": "ai-ops-dev", "staging": "ai-ops-staging", "prod": "ai-ops"}
    for env in ENVS:
        doc = found[f"shop-{env}"]
        elements = {e["name"]: e.get("namespace") for e in doc["spec"]["generators"][0]["list"]["elements"]}
        assert elements == {"api": f"shop-{env}", "ai-ops": want[env]}
        assert doc["spec"]["template"]["spec"]["destination"]["namespace"] == "{{namespace}}"


def test_ac_249_5_a_system_without_externals_keeps_system_and_environment_as_the_namespace(tmp_path):  # AC-249.5
    ok(tmp_path, resource_system(None, {"api": comp("api")}))
    for env in ENVS:
        elements = sets(tmp_path)[f"shop-{env}"]["spec"]["generators"][0]["list"]["elements"]
        assert elements == [{"name": "api", "namespace": f"shop-{env}"}]


def test_ac_249_5_the_split_form_files_carry_the_same_label_and_elements(tmp_path):  # AC-249.5
    doc = system(kust_comp(namespace="ai-ops", envNamespace=PER_ENV), {"dev": "local", "staging": "local", "prod": "home"})
    ok(tmp_path, doc)
    for env in ENVS:
        found = sets(tmp_path, env)
        assert sync(found[f"shop-{env}"]).get("managedNamespaceMetadata") == LABEL
        assert {e["name"]: e.get("namespace") for e in found[f"shop-{env}"]["spec"]["generators"][0]["list"]["elements"]}.get("api") == f"shop-{env}"


def test_ac_249_5_a_helm_external_application_labels_its_namespace(tmp_path):  # AC-249.5
    ok(tmp_path, system(helm_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    for env in ENVS:
        assert application(tmp_path, env)["spec"]["syncPolicy"].get("managedNamespaceMetadata") == LABEL


def test_ac_249_5_the_cluster_repos_copy_of_the_renderer_is_the_same_file():  # AC-249.5
    from system_fixtures import ROOT
    app = (ROOT / "templates" / "gitops-app" / "scripts" / "render.py").read_bytes()
    assert (ROOT / "templates" / "cluster-gitops" / "scripts" / "system_render.py").read_bytes() == app
    assert b"managedNamespaceMetadata" in app
