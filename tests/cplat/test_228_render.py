"""Spec 228 acceptance tests, the system repo renderer: the namespace of an external component per environment (AC-228.1), the Helm
CRD option (AC-228.2), the one-line errors (AC-228.3), shared namespaces on one cluster (AC-228.4), a repo without the new keys
(AC-228.6) and namespace moves that keep the old resources (AC-228.9).

Contract: docs/specs/228-external-components-set-namespace-and/design.md "Contract"."""
import json
from pathlib import Path

import pytest

from support_228 import (
    ENVS, LOCAL, PER_ENV, SPLIT, application, destination, helm_comp, kust_comp, kust_overlay, load, ok, overlay_dir, run, stderr_lines,
    stdout_lines, system, tree,
)

GOLDEN = Path(__file__).with_name("zz_gen228.json")   # every file the unchanged renderer wrote for the keys-free system of the test below

ALL_LOCAL = {"dev": LOCAL, "staging": LOCAL, "prod": LOCAL}


# ---------------- AC-228.1: the namespace per environment ----------------

def test_a_helm_application_deploys_into_the_namespace_of_its_environment(tmp_path):  # AC-228.1
    ok(tmp_path, system(helm_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    assert {e: destination(tmp_path, e) for e in ENVS} == {"dev": "ai-ops-dev", "staging": "ai-ops-staging", "prod": "ai-ops"}
    assert application(tmp_path, "staging")["metadata"]["name"] == "ai-ops-staging-chart"


def test_a_kustomize_overlay_sets_the_namespace_of_its_environment(tmp_path):  # AC-228.1
    ok(tmp_path, system(kust_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    assert {e: kust_overlay(tmp_path, e)["namespace"] for e in ENVS} == {"dev": "ai-ops-dev", "staging": "ai-ops-staging", "prod": "ai-ops"}


def test_an_environment_missing_from_envnamespace_falls_back_to_the_global_namespace(tmp_path):  # AC-228.1
    ok(tmp_path, system(helm_comp(namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"}), SPLIT))
    assert {e: destination(tmp_path, e) for e in ENVS} == {"dev": "ai-ops-dev", "staging": "ai-ops", "prod": "ai-ops"}


def test_without_any_namespace_the_fallback_is_system_and_environment(tmp_path):  # AC-228.1
    ok(tmp_path, system(helm_comp(envNamespace={"dev": "ai-ops-dev"})))
    assert {e: destination(tmp_path, e) for e in ENVS} == {"dev": "ai-ops-dev", "staging": "shop-staging", "prod": "shop-prod"}


def test_a_kustomize_overlay_without_a_resolved_namespace_sets_none(tmp_path):  # AC-228.1
    ok(tmp_path, system(kust_comp(envNamespace={"dev": "ai-ops-dev"})))
    assert kust_overlay(tmp_path, "dev").get("namespace") == "ai-ops-dev"
    assert "namespace" not in kust_overlay(tmp_path, "staging") and "namespace" not in kust_overlay(tmp_path, "prod")


# ---------------- AC-228.2: skipCrds ----------------

def skip_of(root, env):
    return application(root, env)["spec"]["source"]["helm"].get("skipCrds")


def test_skipcrds_for_one_environment_reaches_only_that_application(tmp_path):  # AC-228.2
    ok(tmp_path, system(helm_comp(helm={"skipCrds": {"staging": True}}, namespace="ai-ops", envNamespace=PER_ENV)))
    assert skip_of(tmp_path, "staging") is True
    for env in ("dev", "prod"):
        assert "skipCrds" not in application(tmp_path, env)["spec"]["source"]["helm"]


def test_a_plain_boolean_skips_the_crds_in_every_environment(tmp_path):  # AC-228.2
    ok(tmp_path, system(helm_comp(helm={"skipCrds": True}, namespace="ai-ops", envNamespace=PER_ENV)))
    assert [skip_of(tmp_path, e) for e in ENVS] == [True, True, True]


@pytest.mark.parametrize("value", [False, {}, {"staging": False}, {"dev": True}])
def test_false_or_a_missing_key_changes_nothing(tmp_path, value):  # AC-228.2
    ok(tmp_path, system(helm_comp(helm={"skipCrds": value}, namespace="ai-ops", envNamespace=PER_ENV)))
    assert "skipCrds" not in application(tmp_path, "staging")["spec"]["source"]["helm"]
    assert (skip_of(tmp_path, "dev") is True) == (value == {"dev": True})
    assert destination(tmp_path, "staging") == "ai-ops-staging"   # the same render resolves the per-environment namespace


# ---------------- AC-228.3: one-line errors ----------------

def ns_ext(**ext):
    return {"namespace": "ai-ops", "envNamespace": PER_ENV, **ext}


def two_envs(**ext):
    return helm_comp(("dev", "staging"), **ext)


ERRORS = {
    "not-a-map": (helm_comp(envNamespace="ai-ops-dev"),
                  "components.ai-ops: external.envNamespace must be a mapping of environments to namespaces, e.g. {dev: ai-ops-dev}"),
    "list": (helm_comp(envNamespace=["ai-ops-dev"]),
             "components.ai-ops: external.envNamespace must be a mapping of environments to namespaces, e.g. {dev: ai-ops-dev}"),
    "unknown-env": (two_envs(envNamespace={"prod": "ai-ops"}),
                    "components.ai-ops: external.envNamespace.prod: ai-ops does not run in prod (it runs in: dev, staging)"),
    "not-a-label": (helm_comp(envNamespace={"dev": "Bad_NS"}),
                    "components.ai-ops: external.envNamespace.dev 'Bad_NS' must be a lowercase DNS label"),
    "kustomize-skipcrds": (kust_comp(skipCrds=True),
                           "components.ai-ops: skipCrds is for a helm chart; a kustomize package leaves CRDs out of an environment's "
                           "package with {env} in its path"),
    "skipcrds-beside-helm": (helm_comp(skipCrds=True),
                             "components.ai-ops: skipCrds belongs under external.helm (external.helm.skipCrds)"),
    "skipcrds-scalar": (helm_comp(helm={"skipCrds": 3}, namespace="ai-ops", envNamespace=PER_ENV),
                        "components.ai-ops: external.helm.skipCrds must be true, false or a mapping of environments to true/false, got 3"),
    "skipcrds-value": (helm_comp(helm={"skipCrds": {"staging": 2}}, namespace="ai-ops", envNamespace=PER_ENV),
                       "components.ai-ops: external.helm.skipCrds.staging must be true or false, got 2"),
    "skipcrds-unknown-env": (two_envs(helm={"skipCrds": {"prod": True}}, namespace="ai-ops", envNamespace={"staging": "ai-ops-staging"}),
                             "components.ai-ops: external.helm.skipCrds.prod: ai-ops does not run in prod (it runs in: dev, staging)"),
}


@pytest.mark.parametrize("case", ERRORS)
def test_a_malformed_key_fails_render_with_one_line_naming_the_component(tmp_path, case):  # AC-228.3
    comp, text = ERRORS[case]
    p = run(tmp_path, system(comp))
    assert p.returncode == 1, p.stdout + p.stderr
    assert stderr_lines(p) == [f"ERROR: {text}"]
    assert not (tmp_path / "applications/shop/overlays/dev/ai-ops").exists(), "a failed render writes nothing"


def test_a_system_that_stays_on_one_cluster_with_one_namespace_per_environment_renders(tmp_path):  # AC-228.3
    ok(tmp_path, system(helm_comp(namespace="ai-ops", envNamespace=PER_ENV, helm={"skipCrds": {"staging": False}})))
    assert destination(tmp_path, "staging") == "ai-ops-staging"


# ---------------- AC-228.4: a shared namespace on one cluster ----------------

HELM_COLLISION = ("ERROR: components.ai-ops: external helm chart in dev and staging deploys into namespace ai-ops on cluster {cluster}: "
                  "two Applications would own one Helm release; give one of them its own namespace with external.envNamespace.staging")
KUST_WARNING = ("WARNING: components.ai-ops: external kustomize package in dev and staging deploys into namespace ai-ops on cluster {cluster}; "
                "name its objects per environment or give one its own namespace with external.envNamespace")


def test_a_helm_namespace_shared_by_two_environments_with_no_cluster_named_fails(tmp_path):  # AC-228.4
    p = run(tmp_path, system(two_envs(namespace="ai-ops")))
    assert p.returncode == 1
    assert stderr_lines(p) == [HELM_COLLISION.format(cluster="(unnamed)")]


def test_a_helm_namespace_shared_by_two_environments_of_a_named_cluster_fails(tmp_path):  # AC-228.4
    p = run(tmp_path, system(helm_comp(namespace="ai-ops"), SPLIT))
    assert p.returncode == 1
    assert stderr_lines(p) == [HELM_COLLISION.format(cluster=LOCAL)]


def test_the_collision_comes_from_the_resolved_namespace_not_the_key(tmp_path):  # AC-228.4
    p = run(tmp_path, system(two_envs(envNamespace={"dev": "ai-ops", "staging": "ai-ops"})))
    assert p.returncode == 1
    assert stderr_lines(p) == [HELM_COLLISION.format(cluster="(unnamed)")]


def test_the_same_helm_namespace_on_different_clusters_is_fine(tmp_path):  # AC-228.4
    ok(tmp_path, system(helm_comp(namespace="ai-ops", envNamespace={"dev": "ai-ops-dev", "staging": "ai-ops-staging"}), SPLIT))
    assert destination(tmp_path, "prod") == "ai-ops" and destination(tmp_path, "dev") == "ai-ops-dev"


def test_a_kustomize_namespace_shared_on_one_cluster_warns_and_renders(tmp_path):  # AC-228.4
    p = ok(tmp_path, system(kust_comp(("dev", "staging"), namespace="ai-ops")))
    assert [ln for ln in stdout_lines(p) if ln.startswith("WARNING:")] == [KUST_WARNING.format(cluster="(unnamed)")]
    assert kust_overlay(tmp_path, "staging")["namespace"] == "ai-ops"


def test_the_kustomize_warning_names_the_cluster_and_each_colliding_pair(tmp_path):  # AC-228.4
    p = ok(tmp_path, system(kust_comp(namespace="ai-ops"), ALL_LOCAL))
    warnings = [ln for ln in stdout_lines(p) if ln.startswith("WARNING:")]
    assert len(warnings) == 3 and all("on cluster local;" in w for w in warnings)
    assert warnings[0] == KUST_WARNING.format(cluster=LOCAL)


def test_no_warning_when_the_namespaces_differ_or_the_clusters_do(tmp_path):  # AC-228.4
    p = ok(tmp_path, system(kust_comp(namespace="ai-ops", envNamespace=PER_ENV), SPLIT))
    assert not [ln for ln in stdout_lines(p) if ln.startswith("WARNING:")]
    assert kust_overlay(tmp_path, "dev").get("namespace") == "ai-ops-dev"


# ---------------- AC-228.6: a repo without the new keys ----------------

def test_external_components_without_the_new_keys_render_as_before(tmp_path):  # AC-228.6
    doc = system(helm_comp(("dev",), namespace="ai-ops"))
    doc["components"]["stock"] = kust_comp(("dev",), namespace="stock")
    ok(tmp_path, doc)
    # the complete text of every rendered file, as the renderer of the release before spec 228 wrote it (zz_gen228.json)
    golden = json.loads(GOLDEN.read_text())
    assert tree(tmp_path) == golden
    # the same system with a new key shows the change (red until the behaviour exists); the keys-free render above stays the golden
    keyed = tmp_path / "keyed"
    ok(keyed, system(helm_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})))
    assert destination(keyed, "dev") == "ai-ops-dev"
    assert tree(tmp_path) == golden


def test_a_second_render_changes_nothing_and_prints_no_move_line(tmp_path):  # AC-228.6
    doc = system(kust_comp(("dev",), namespace="ai-ops"))
    ok(tmp_path, doc)
    before = {p: p.read_bytes() for p in sorted((tmp_path / "applications").rglob("*")) if p.is_file()}
    p = ok(tmp_path, doc)
    assert {q: q.read_bytes() for q in sorted((tmp_path / "applications").rglob("*")) if q.is_file()} == before
    assert "UNMANAGED" not in p.stdout and ok(tmp_path, doc, "--check").stdout.strip().endswith("OK: up to date")
    # a new key on the same system does change the overlay (red until the behaviour exists), and the keys-free render stays as it was
    keyed = tmp_path / "keyed"
    ok(keyed, system(kust_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})))
    assert kust_overlay(keyed, "dev").get("namespace") == "ai-ops-dev"
    assert {q: q.read_bytes() for q in sorted((tmp_path / "applications").rglob("*")) if q.is_file()} == before


# ---------------- AC-228.9: a namespace move keeps the old resources ----------------

def line(component: str, env: str, old: str, new: str) -> str:
    return f"UNMANAGED: {component} {env}: {old} -> {new}: its resources in {old} stay; delete them by hand"


def test_a_helm_move_prints_the_line_and_exits_zero(tmp_path):  # AC-228.9
    first = ok(tmp_path, system(helm_comp(("dev",), namespace="ai-ops")))
    assert "UNMANAGED" not in first.stdout
    moved = ok(tmp_path, system(helm_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})))
    assert [ln for ln in stdout_lines(moved) if ln.startswith("UNMANAGED")] == [line("ai-ops", "dev", "ai-ops", "ai-ops-dev")]


def test_a_helm_move_gives_the_application_a_new_name_without_finalizers(tmp_path):  # AC-228.9
    ok(tmp_path, system(helm_comp(("dev",), namespace="ai-ops")))
    assert application(tmp_path, "dev")["metadata"]["name"] == "ai-ops-dev-chart"
    ok(tmp_path, system(helm_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})))
    app = application(tmp_path, "dev")
    assert app["metadata"]["name"] == "ai-ops-dev-ai-ops-dev-chart" and app["spec"]["destination"]["namespace"] == "ai-ops-dev"
    assert "finalizers" not in app["metadata"]
    assert sorted(p.name for p in overlay_dir(tmp_path, "dev").iterdir()) == ["application.yaml", "kustomization.yaml"]


def test_a_moved_helm_application_keeps_its_name_on_the_next_render(tmp_path):  # AC-228.9
    ok(tmp_path, system(helm_comp(("dev",), namespace="ai-ops")))
    moved = system(helm_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"}))
    ok(tmp_path, moved)
    again = ok(tmp_path, moved)
    assert application(tmp_path, "dev")["metadata"]["name"] == "ai-ops-dev-ai-ops-dev-chart"
    assert "UNMANAGED" not in again.stdout


def test_a_helm_move_from_the_default_namespace_names_it(tmp_path):  # AC-228.9
    ok(tmp_path, system(helm_comp(("dev",))))
    moved = ok(tmp_path, system(helm_comp(("dev",), envNamespace={"dev": "ai-ops-dev"})))
    assert line("ai-ops", "dev", "shop-dev", "ai-ops-dev") in stdout_lines(moved)


def test_the_move_line_is_printed_by_a_check_run_too(tmp_path):  # AC-228.9
    ok(tmp_path, system(helm_comp(("dev",), namespace="ai-ops")))
    p = run(tmp_path, system(helm_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})), "--check")
    assert line("ai-ops", "dev", "ai-ops", "ai-ops-dev") in stdout_lines(p)


def test_a_kustomize_move_keeps_a_prune_protected_copy_of_the_old_namespace(tmp_path):  # AC-228.9
    ok(tmp_path, system(kust_comp(("dev",), namespace="ai-ops")))
    moved = ok(tmp_path, system(kust_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})))
    assert [ln for ln in stdout_lines(moved) if ln.startswith("UNMANAGED")] == [line("ai-ops", "dev", "ai-ops", "ai-ops-dev")]
    top = kust_overlay(tmp_path, "dev")
    assert top["resources"] == ["current", "retained-ai-ops"]
    assert top["images"] == [{"name": "ghcr.io/acme/ai-ops", "newTag": "latest"}]
    cur = load(overlay_dir(tmp_path, "dev") / "current/kustomization.yaml")
    assert cur["namespace"] == "ai-ops-dev" and cur["resources"] == ["../../../../external/stock"]
    kept = load(overlay_dir(tmp_path, "dev") / "retained-ai-ops/kustomization.yaml")
    assert kept["namespace"] == "ai-ops" and kept["resources"] == ["../../../../external/stock"]
    assert kept["commonAnnotations"] == {"argocd.argoproj.io/sync-options": "Prune=false", "argocd.argoproj.io/compare-options": "IgnoreExtraneous"}


def test_the_retained_copy_stays_until_a_person_deletes_it(tmp_path):  # AC-228.9
    ok(tmp_path, system(kust_comp(("dev",), namespace="ai-ops")))
    moved = system(kust_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"}))
    ok(tmp_path, moved)
    again = ok(tmp_path, moved)
    assert (overlay_dir(tmp_path, "dev") / "retained-ai-ops/kustomization.yaml").is_file()
    assert "UNMANAGED" not in again.stdout
    assert ok(tmp_path, moved, "--check").returncode == 0


def test_moving_back_takes_the_objects_over_and_retains_the_other_copy(tmp_path):  # AC-228.9
    ok(tmp_path, system(kust_comp(("dev",), namespace="ai-ops")))
    ok(tmp_path, system(kust_comp(("dev",), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})))
    back = ok(tmp_path, system(kust_comp(("dev",), namespace="ai-ops")))
    assert line("ai-ops", "dev", "ai-ops-dev", "ai-ops") in stdout_lines(back)
    assert sorted(p.name for p in overlay_dir(tmp_path, "dev").iterdir() if p.is_dir()) == ["current", "retained-ai-ops-dev"]
    assert kust_overlay(tmp_path, "dev")["resources"] == ["current", "retained-ai-ops-dev"]
