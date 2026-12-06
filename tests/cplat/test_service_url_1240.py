"""#1240: a component reaches another one in the cluster at http://<component>, because every rendered Service listens on
port 80 (targetPort: the container port). render-check refuses an env value that calls a component at another port, and
the system plan check refuses such a URL in a plan, both with the address to use."""
import copy
import importlib.util

import pytest
import yaml

from support_110 import has_error, plan_text, validate, world
from system_fixtures import PROBES, ROOT, generated, render5, tiny

WEB = {"type": "website", "lang": "typescript", "repo": "acme/web", "image": "ghcr.io/acme/web", "port": 3000, "probes": dict(PROBES)}


def system(url, where="component"):
    doc = tiny()
    web = copy.deepcopy(WEB)
    if where == "component":
        web["env"] = {"API_URL": url}
    else:
        web["instances"] = {"dev": {"env": {"API_URL": url}}}
    doc["components"]["web"] = web
    return doc


@pytest.mark.parametrize("url", ["http://api:8080", "http://api.shop-dev.svc.cluster.local:8080/v1"])
@pytest.mark.parametrize("where", ["component", "instance"])
def test_render_refuses_a_component_url_with_the_container_port(tmp_path, url, where):
    p = render5(tmp_path, system(url, where))
    assert p.returncode == 1
    assert "env API_URL (dev) calls api at port 8080" in p.stderr and "use http://api" in p.stderr
    assert generated(tmp_path) == {}


@pytest.mark.parametrize("url", ["http://api", "http://api:80/v1", "http://api.shop-dev.svc.cluster.local", "http://api-v2:8080",
                                 "https://payments.example.com:8443"])
def test_render_takes_the_service_address_and_other_hosts(tmp_path, url):
    p = render5(tmp_path, system(url))
    assert p.returncode == 0, p.stderr
    svc = yaml.safe_load(generated(tmp_path)["applications/shop/overlays/dev/api/service.yaml"])
    assert svc["spec"]["ports"][0]["port"] == 80


def script(name):
    spec = importlib.util.spec_from_file_location(f"{name}_1240", ROOT / "templates" / "gitops-app" / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_plan_check_mirrors_the_service_port():
    render, plan = script("render"), script("plan")
    assert plan.SERVICE_PORT == render.SERVICE_PORT


def plan_with(text):
    return plan_text().replace("## Contract\n", f"## Contract\n\nThe web calls the API at {text}.\n", 1)


def test_the_plan_check_refuses_a_component_url_with_the_container_port(tmp_path):
    root = world(tmp_path)
    proc = validate(root, plan_with("`http://todo-api:8080`"))
    assert proc.returncode == 1
    assert has_error(proc, "http://todo-api:8080: the Service of todo-api listens on port 80; write http://todo-api")
    gitops = plan_text().replace(
        "  - {id: todo-web,",
        "  - {id: shop-gitops, shape: gitops-app, summary: wiring, acs: [], depends_on: [], done: false, order: before-merge,"
        " gitops: [{env: {TODO_API_URL: 'http://todo-api:8000'}, component: todo-web}]}\n  - {id: todo-web,")
    assert has_error(validate(root, gitops), "http://todo-api:8000: the Service of todo-api listens on port 80")


@pytest.mark.parametrize("text", ["`http://todo-api`", "`http://todo-api:80`", "`http://localhost:8080`", "port 8080 in the container"])
def test_the_plan_check_takes_the_service_address(tmp_path, text):
    root = world(tmp_path)
    proc = validate(root, plan_with(text))
    assert proc.returncode == 0, proc.stderr


def test_a_finished_plan_is_left_alone(tmp_path):
    root = world(tmp_path)
    assert validate(root, plan_with("`http://todo-api:8080`").replace("status: draft", "status: completed")
                    .replace("done: false", "done: true")).returncode == 0
