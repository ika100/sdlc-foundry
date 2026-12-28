"""Unit tests for the namespace label the system renderer sets (spec 249, design.md decision 3): the label is on every ApplicationSet that
deploys into an environment namespace and on the helm external application, never on the backup and engine sets."""
import yaml

from resources_fixtures import comp, db, system as resource_system
from support_228 import ENVS, PER_ENV, application, helm_comp, kust_comp, ok, system

APP = "applications/shop"
LABEL = {"labels": {"app.kubernetes.io/managed-by": "gitops-app"}}


def sets(root) -> dict[str, dict]:
    text = (root / APP / "applicationset.yaml").read_text()
    return {d["metadata"]["name"]: d for d in yaml.safe_load_all(text) if d}


def sync(doc) -> dict:
    return doc["spec"]["template"]["spec"]["syncPolicy"]


def test_the_label_is_on_the_component_addons_and_policies_sets(tmp_path):
    doc = resource_system({"orders-db": db()}, {"api": comp("api", ["orders-db"])})
    doc["environments"]["dev"]["policy"] = "audit"
    ok(tmp_path, doc)
    for kind in ("shop-dev", "shop-addons-dev", "shop-policies-dev"):
        assert sync(sets(tmp_path)[kind]).get("managedNamespaceMetadata") == LABEL, kind


def test_the_label_is_absent_from_backup_and_engine_sets(tmp_path):
    ok(tmp_path, resource_system({"orders-db": db()}, {"api": comp("api", ["orders-db"])}))
    for name, found in sets(tmp_path).items():
        if "-backup-" in name or "-engine-" in name:
            assert "managedNamespaceMetadata" not in sync(found), name


def test_a_kustomize_external_with_env_namespace_deploys_into_it(tmp_path):
    ok(tmp_path, system(kust_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    for env, ns in {"dev": "ai-ops-dev", "staging": "ai-ops-staging", "prod": "ai-ops"}.items():
        doc = sets(tmp_path)[f"shop-{env}"]
        elements = {e["name"]: e["namespace"] for e in doc["spec"]["generators"][0]["list"]["elements"]}
        assert elements["ai-ops"] == ns
        assert elements.get("api", f"shop-{env}") == f"shop-{env}"     # the fixture's api runs in dev only
        assert doc["spec"]["template"]["spec"]["destination"]["namespace"] == "{{namespace}}"


def test_a_helm_external_application_carries_the_label(tmp_path):
    ok(tmp_path, system(helm_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    for env in ENVS:
        assert application(tmp_path, env)["spec"]["syncPolicy"]["managedNamespaceMetadata"] == LABEL
