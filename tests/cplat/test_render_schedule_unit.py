"""Unit tests of the shared pod builder and the CronJob document of spec 258 (render.py functions, no files)."""
import copy

import pytest

from resources_fixtures import platform_render_module

R = platform_render_module("render_258_unit")

SVC = {"name": "report", "image": "ghcr.io/acme/report", "port": 8080, "probes": {"liveness": "/health", "readiness": "/ready"},
       "user": 65532, "env": {"LOG_LEVEL": "INFO"}, "resources": {"requests": {"cpu": "50m"}, "limits": {"memory": "256Mi"}},
       "volumes": {"tmp": "/tmp"}, "secretRefs": ["shared"]}


def pod(svc, http, **kw):
    return R.workload_pod("shop", svc, "dev", kw.get("obs", False), {}, {}, http)


def test_http_pod_keeps_port_ports_and_probes():
    c = pod(SVC, True)["containers"][0]
    assert {"name": "PORT", "value": "8080"} in c["env"]
    assert c["ports"] == [{"name": "http", "containerPort": 8080}]
    assert {"startupProbe", "livenessProbe", "readinessProbe"} <= set(c)
    assert list(c) == ["name", "image", "ports", "env", "envFrom", "resources", "startupProbe", "livenessProbe", "readinessProbe",
                       "securityContext", "volumeMounts"]


def test_pod_without_http_leaves_out_port_ports_and_probes():
    c = pod(SVC, False)["containers"][0]
    assert "ports" not in c and not {"startupProbe", "livenessProbe", "readinessProbe"} & set(c)
    assert all(e["name"] != "PORT" for e in c["env"])
    assert c["envFrom"] == [{"secretRef": {"name": "shared"}}] and c["securityContext"]["runAsUser"] == 65532


def test_command_goes_after_the_image():
    svc = {**SVC, "command": ["python", "-m", "report"]}
    c = pod(svc, False)["containers"][0]
    assert list(c)[:3] == ["name", "image", "command"] and c["command"] == ["python", "-m", "report"]


@pytest.mark.parametrize("suspend", [True, False])
def test_cronjob_fields(suspend):
    svc = {**{k: v for k, v in SVC.items() if k not in ("port", "probes")}, "schedule": "0 3 * * *", "suspend": suspend}
    cj = R.cronjob("shop", svc, "dev")
    spec = cj["spec"]
    assert (cj["apiVersion"], cj["kind"], cj["metadata"]["name"]) == ("batch/v1", "CronJob", "report")
    assert (spec["schedule"], spec["timeZone"], spec["concurrencyPolicy"], spec["suspend"]) == ("0 3 * * *", "Etc/UTC", "Forbid", suspend)
    assert (spec["startingDeadlineSeconds"], spec["successfulJobsHistoryLimit"], spec["failedJobsHistoryLimit"]) == (300, 3, 3)
    assert spec["jobTemplate"]["spec"]["backoffLimit"] == 1
    template = spec["jobTemplate"]["spec"]["template"]
    assert template["spec"]["restartPolicy"] == "Never"
    assert template["metadata"]["labels"] == cj["metadata"]["labels"] == spec["jobTemplate"]["metadata"]["labels"]


def test_suspend_defaults_to_false():
    svc = {**{k: v for k, v in SVC.items() if k not in ("port", "probes")}, "schedule": "0 3 * * *"}
    assert R.cronjob("shop", svc, "dev")["spec"]["suspend"] is False


def test_deployment_uses_the_shared_pod():
    dep = R.deployment("shop", SVC, "dev")
    assert dep["spec"]["template"]["spec"] == pod(SVC, True)


def test_policy_without_cronjobs_is_unchanged_and_with_them_reads_the_job_template():
    plain = R.guardrail_policy("shop", "dev", "Enforce", ["ghcr.io/"])
    cron = R.guardrail_policy("shop", "dev", "Enforce", ["ghcr.io/"], True)
    assert plain == R.guardrail_policy("shop", "dev", "Enforce", ["ghcr.io/"], False)
    assert len(plain["spec"]["matchConstraints"]["resourceRules"]) == 1
    assert cron["spec"]["matchConstraints"]["resourceRules"][1]["resources"] == ["cronjobs"]
    assert copy.deepcopy(cron["spec"]["validations"]) == plain["spec"]["validations"]
