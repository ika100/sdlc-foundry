"""Unit tests of the worker pod (spec 259): workload_pod and deployment() without HTTP."""
from resources_fixtures import platform_render_module

SVC = {"name": "worker", "image": "ghcr.io/acme/worker", "port": "none", "provides": [], "consumes": [], "uses": [], "environments": ["dev"], "_eff": {}}
EXEC = ["python", "-m", "worker.alive"]


def r():
    return platform_render_module("render_259_unit")


def container(svc: dict, **kw) -> dict:
    return r().workload_pod("shop", svc, "dev", False, None, None, **kw)["containers"][0]


def test_exec_probes_use_the_http_periods_and_thresholds():
    c = container({**SVC, "probes": {"exec": EXEC}}, http=False)
    assert c["startupProbe"] == {"exec": {"command": EXEC}, "periodSeconds": 3, "failureThreshold": 40}
    assert c["livenessProbe"] == {"exec": {"command": EXEC}, "periodSeconds": 10}
    assert c["readinessProbe"] == {"exec": {"command": EXEC}, "periodSeconds": 5}
    assert "ports" not in c and all(e["name"] != "PORT" for e in c["env"])


def test_a_worker_without_probes_has_none():
    c = container(SVC, http=False)
    assert not {"startupProbe", "livenessProbe", "readinessProbe"} & set(c)


def test_probes_false_leaves_exec_probes_out():
    c = container({**SVC, "probes": {"exec": EXEC}}, http=False, probes=False)
    assert "startupProbe" not in c


def test_http_pod_keeps_todays_container():
    svc = {**SVC, "port": 8080, "probes": {"liveness": "/health", "readiness": "/ready"}}
    c = container(svc, http=True)
    assert c["ports"] == [{"name": "http", "containerPort": 8080}]
    assert {"name": "PORT", "value": "8080"} in c["env"]
    assert c["startupProbe"] == {"httpGet": {"path": "/health", "port": "http"}, "periodSeconds": 3, "failureThreshold": 40}
    assert c["livenessProbe"] == {"httpGet": {"path": "/health", "port": "http"}, "periodSeconds": 10}
    assert c["readinessProbe"] == {"httpGet": {"path": "/ready", "port": "http"}, "periodSeconds": 5}
    assert list(c) == ["name", "image", "ports", "env", "startupProbe", "livenessProbe", "readinessProbe", "securityContext"]


def test_deployment_of_a_worker_has_no_http():
    d = r().deployment("shop", {**SVC, "probes": {"exec": EXEC}}, "dev")
    c = d["spec"]["template"]["spec"]["containers"][0]
    assert "ports" not in c and c["livenessProbe"]["exec"]["command"] == EXEC
