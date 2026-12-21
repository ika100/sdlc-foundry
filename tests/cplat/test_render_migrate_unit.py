"""Unit tests of the migration Job (spec 259): migrate_job(), the Deployment wave and the render errors of migrate."""
import pytest
from resources_fixtures import platform_render_module

SVC = {"name": "orders", "image": "ghcr.io/acme/orders", "port": 8080, "probes": {"liveness": "/health", "readiness": "/ready"},
       "provides": [], "consumes": [], "uses": [], "environments": ["dev"], "_eff": {}, "migrate": ["alembic", "upgrade", "head"]}
LABELS = {"app.kubernetes.io/name": "orders-migrate", "app.kubernetes.io/part-of": "shop",
          "app.kubernetes.io/managed-by": "gitops-app", "app.kubernetes.io/component": "migrate"}


def r():
    return platform_render_module("render_259_migrate_unit")


def job(svc: dict = SVC) -> dict:
    return r().migrate_job("shop", svc, "dev", False, None, None)


def test_job_fields_and_labels():
    j = job()
    assert (j["apiVersion"], j["kind"], j["metadata"]["name"]) == ("batch/v1", "Job", "orders-migrate")
    assert j["metadata"]["labels"] == LABELS and j["spec"]["template"]["metadata"]["labels"] == LABELS
    assert j["metadata"]["labels"] is not j["spec"]["template"]["metadata"]["labels"]    # no YAML anchor in the dump
    assert j["metadata"]["annotations"] == {"argocd.argoproj.io/hook": "Sync", "argocd.argoproj.io/sync-wave": "1",
                                            "argocd.argoproj.io/hook-delete-policy": "BeforeHookCreation"}
    assert j["spec"]["backoffLimit"] == 0 and j["spec"]["activeDeadlineSeconds"] == 600
    assert "ttlSecondsAfterFinished" not in j["spec"]
    assert j["spec"]["template"]["spec"]["restartPolicy"] == "Never"


def test_job_pod_has_the_command_and_no_http():
    c = job()["spec"]["template"]["spec"]["containers"][0]
    assert c["command"] == ["alembic", "upgrade", "head"]
    assert not {"ports", "startupProbe", "livenessProbe", "readinessProbe"} & set(c)
    assert all(e["name"] != "PORT" for e in c["env"])


def test_a_worker_can_migrate():
    c = job({**SVC, "port": "none", "probes": {"exec": ["x"]}})["spec"]["template"]["spec"]["containers"][0]
    assert c["command"] == ["alembic", "upgrade", "head"] and "startupProbe" not in c


def test_job_name_is_cut_to_55_characters():
    assert r().migrate_job_name("a" * 54 + "-bcd") == "a" * 54 + "-migrate"


def test_deployment_annotation_only_with_migrate():
    assert r().deployment("shop", SVC, "dev")["metadata"]["annotations"] == {"argocd.argoproj.io/sync-wave": "2"}
    plain = {k: v for k, v in SVC.items() if k != "migrate"}
    assert "annotations" not in r().deployment("shop", plain, "dev")["metadata"]


def test_migrate_is_a_service_key_and_job_file_is_managed():
    assert "migrate" in r().SERVICE_KEYS and "migrate-job.yaml" in r().MANAGED_FILES


COMP = {"type": "service", "lang": "python", "repo": "acme/orders", "image": "ghcr.io/acme/orders", "port": 8080,
        "probes": {"liveness": "/health", "readiness": "/ready"}}


def refusal(tmp_path, **extra) -> str:
    mod = r()
    with pytest.raises(BaseException) as e:    # fail() exits with the line
        mod.validate_component(tmp_path, "orders", {**COMP, **extra})
    return str(e.value)


@pytest.mark.parametrize("bad", ["alembic upgrade head", [], ["a", 1], {"a": 1}])
def test_migrate_must_be_a_non_empty_list_of_strings(tmp_path, bad):
    assert "components.orders.migrate must be a non-empty list of strings (arguments, never one shell string)" in refusal(tmp_path, migrate=bad)


def test_migrate_with_schedule_is_refused(tmp_path):
    spec = {"type": "service", "lang": "python", "repo": "acme/orders", "image": "ghcr.io/acme/orders", "schedule": "0 3 * * *", "migrate": ["a"]}
    with pytest.raises(BaseException) as e:
        r().validate_component(tmp_path, "orders", spec)
    assert "components.orders: migrate cannot be combined with schedule" in str(e.value)


def test_a_valid_migrate_is_copied_onto_the_service(tmp_path):
    assert r().validate_component(tmp_path, "orders", {**COMP, "migrate": ["a", "b"]})["migrate"] == ["a", "b"]
