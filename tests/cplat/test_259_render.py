"""Spec 259 acceptance tests, the renderer: a worker (`port: none`, AC-259.1, .2, .3), the migration Job (AC-259.5, .7) and the guard that
a system without the new keys renders as before (AC-259.9).

Contract: design.md, sections "system.yaml keys", "Render errors", "Rendered files of a worker instance" and "Rendered files of a
migrating instance". The renderer runs as a script in a hand-built checkout; nothing touches the network or a cluster.
A test names its criterion in a `# AC-259.n` comment."""
import copy
import subprocess

import pytest
import yaml

from broker_fixtures import broker, events
from resources_fixtures import APP, comp, db, fails, ok, platform_render_module, render_50  # noqa: F401
from scale_fixtures import odir
from system_fixtures import PINS, ROOT, full5, generated, render, rich5, tiny, write_system

P = "applications/shop/system.yaml: "
RES = {"requests": {"cpu": "50m", "memory": "128Mi"}, "limits": {"memory": "256Mi"}}
NO_HTTP = "(a worker serves no HTTP: no expose, metrics or HTTP probes)"
MIGRATE = ["alembic", "upgrade", "head"]
EXEC = ["python", "-m", "worker.alive"]


def worker(name="worker", uses=(), envs=("dev",), **extra) -> dict:
    c = comp(name, uses, envs, resources=copy.deepcopy(RES), **extra)
    c["port"] = "none"
    c.pop("probes", None)
    if "probes" in extra:
        c["probes"] = extra["probes"]
    return c


def system(comps, resources=None, apis=None, **top) -> dict:
    doc = tiny()
    doc["components"] = comps
    doc["secretStore"] = {"name": "platform-secrets", "kind": "ClusterSecretStore"}
    if resources is not None:
        doc["resources"] = resources
    if apis is not None:
        doc["apis"] = apis
    doc.update(copy.deepcopy(top))
    return doc


def names(g, env, name) -> list[str]:
    return sorted(k.rsplit("/", 1)[-1] for k in g if k.startswith(odir(env, name) + "/"))


def dep(g, env="dev", name="worker") -> dict:
    return yaml.safe_load(g[f"{odir(env, name)}/deployment.yaml"])


def container(g, env="dev", name="worker") -> dict:
    return dep(g, env, name)["spec"]["template"]["spec"]["containers"][0]


def refused(tmp_path, doc, line: str) -> None:
    err = fails(tmp_path, doc, P + line)
    assert len([ln for ln in err.splitlines() if ln.strip()]) == 1, err


# ---------------- AC-259.1: a worker renders a Deployment without HTTP ----------------

def test_a_worker_has_no_port_no_port_variable_and_no_probes_ac_259_1(tmp_path):  # AC-259.1
    c = container(ok(tmp_path, system({"worker": worker()})))
    assert "ports" not in c
    assert "PORT" not in [e["name"] for e in c["env"]]
    assert not {"startupProbe", "livenessProbe", "readinessProbe"} & set(c)


def test_a_worker_renders_no_service_and_no_httproute_ac_259_1(tmp_path):  # AC-259.1
    g = ok(tmp_path, system({"worker": worker()}))
    assert "deployment.yaml" in names(g, "dev", "worker")
    assert not {"service.yaml", "httproute.yaml"} & set(names(g, "dev", "worker"))
    assert not [k for k in g if k.endswith(("/service.yaml", "/httproute.yaml")) and "/worker/" in k]


def test_a_worker_keeps_replicas_resources_secrets_and_uses_ac_259_1(tmp_path):  # AC-259.1
    w = worker(uses=["orders-db"], replicas=3, secrets=[{"name": "worker-pay", "remote": {"keys": ["PAY_KEY"]}}])
    g = ok(tmp_path, system({"worker": w}, resources={"orders-db": db()}))
    d = dep(g)
    assert d["spec"]["replicas"] == 3
    c = d["spec"]["template"]["spec"]["containers"][0]
    assert c["resources"] == RES
    env = [e["name"] for e in c["env"]]
    assert "DATABASE_URL" in env
    assert {"secretRef": {"name": "worker-pay"}} in c["envFrom"]


def test_a_worker_scales_to_zero_on_queue_lag_as_any_component_ac_259_1(tmp_path):  # AC-259.1
    w = worker(consumes=["jobs"], scale={"min": 0, "max": 8, "on": {"consumes": "jobs", "lag": 50}})
    doc = system({"worker": w, "api": comp("api", provides=["jobs"], resources=RES)}, resources={"bus": broker()}, apis=events("jobs"))
    g = ok(tmp_path, doc)
    assert "scaledobject.yaml" in names(g, "dev", "worker")
    assert "EVENTS_JOBS_" in " ".join(e["name"] for e in container(g)["env"])


def test_a_worker_is_the_deployment_of_a_component_with_a_port_minus_http_ac_259_1(tmp_path):  # AC-259.1
    (tmp_path / "plain").mkdir()
    (tmp_path / "wk").mkdir()
    shared = {"env": {"LOG_LEVEL": "INFO"}, "volumes": {"tmp": "/tmp"}, "user": 10001}
    plain = comp("worker", resources=RES, **shared)
    plain["instances"] = {"dev": {}}
    want = copy.deepcopy(container(ok(tmp_path / "plain", system({"worker": plain}))))
    for key in ("ports", "startupProbe", "livenessProbe", "readinessProbe"):
        want.pop(key)
    want["env"] = [e for e in want["env"] if e["name"] != "PORT"]
    assert container(ok(tmp_path / "wk", system({"worker": worker(**shared)}))) == want


def test_a_worker_may_provide_an_events_api_ac_259_1(tmp_path):  # AC-259.1  (the one API a worker may provide, AC-259.3)
    doc = system({"worker": worker(provides=["jobs"]), "api": comp("api", consumes=["jobs"], resources=RES)}, resources={"bus": broker()}, apis=events("jobs"))
    g = ok(tmp_path, doc)
    assert "deployment.yaml" in names(g, "dev", "worker") and "service.yaml" not in names(g, "dev", "worker")
    assert "EVENTS_JOBS_" in " ".join(e["name"] for e in container(g, name="api")["env"])


# ---------------- AC-259.2: exec probes ----------------

def test_exec_probes_run_the_command_with_the_http_periods_ac_259_2(tmp_path):  # AC-259.2
    c = container(ok(tmp_path, system({"worker": worker(probes={"exec": EXEC})})))
    assert c["startupProbe"] == {"exec": {"command": EXEC}, "periodSeconds": 3, "failureThreshold": 40}
    assert c["livenessProbe"] == {"exec": {"command": EXEC}, "periodSeconds": 10}
    assert c["readinessProbe"] == {"exec": {"command": EXEC}, "periodSeconds": 5}
    assert "ports" not in c


# ---------------- AC-259.3: the refusals, one line each ----------------

@pytest.mark.parametrize("key, value", [("expose", True), ("metrics", "/metrics")])
def test_port_none_with_expose_or_metrics_is_refused_ac_259_3(tmp_path, key, value):  # AC-259.3
    refused(tmp_path, system({"worker": worker(**{key: value})}), f"components.worker: {key} cannot be combined with port none {NO_HTTP}")


def test_expose_is_named_before_metrics_ac_259_3(tmp_path):  # AC-259.3
    refused(tmp_path, system({"worker": worker(expose=True, metrics="/m")}), f"components.worker: expose cannot be combined with port none {NO_HTTP}")


@pytest.mark.parametrize("key", ["liveness", "readiness"])
def test_port_none_with_http_probe_paths_is_refused_ac_259_3(tmp_path, key):  # AC-259.3
    refused(tmp_path, system({"worker": worker(probes={key: "/h"})}), f"components.worker: probes.{key} cannot be combined with port none {NO_HTTP}")


@pytest.mark.parametrize("api_type", ["openapi", "grpc", "graphql"])
def test_port_none_providing_an_http_api_is_refused_ac_259_3(tmp_path, api_type):  # AC-259.3
    doc = system({"worker": worker(provides=["feed"])}, apis={"feed": {"type": api_type}})
    refused(tmp_path, doc, f"components.worker: provides 'feed' ({api_type}) cannot be combined with port none (a worker serves no HTTP; it may provide events APIs)")


def test_exec_probes_with_a_port_are_refused_ac_259_3(tmp_path):  # AC-259.3
    refused(tmp_path, system({"api": comp("api", resources=RES, probes={"exec": EXEC})}),
            "components.api: probes.exec needs port none (a component with a port uses HTTP probes: liveness and readiness)")


@pytest.mark.parametrize("bad", ["python -m w", [], ["ok", 3]])
def test_exec_probes_must_be_a_list_of_strings_ac_259_3(tmp_path, bad):  # AC-259.3
    refused(tmp_path, system({"worker": worker(probes={"exec": bad})}),
            "components.worker.probes.exec must be a non-empty list of strings (arguments, never one shell string)")


def test_port_none_with_another_probes_key_is_refused_ac_259_3(tmp_path):  # AC-259.3
    refused(tmp_path, system({"worker": worker(probes={"exec": EXEC, "startup": "/s"})}), "components.worker.probes: unknown key 'startup' (allowed with port none: exec)")


def test_port_none_with_only_an_unknown_probes_key_is_refused_ac_259_3(tmp_path):  # AC-259.3
    refused(tmp_path, system({"worker": worker(probes={"tcp": 5432})}), "components.worker.probes: unknown key 'tcp' (allowed with port none: exec)")


def test_port_none_on_a_website_is_refused_ac_259_3(tmp_path):  # AC-259.3
    c = worker(type="website", lang="typescript")
    refused(tmp_path, system({"worker": c}), "components.worker: port none needs type service (a website serves HTTP)")


def test_a_component_without_port_still_fails_as_today_ac_259_3(tmp_path):  # AC-259.3
    c = comp("api", resources=RES)
    del c["port"]
    refused(tmp_path, system({"api": c}), "components.api: missing 'port'")


# ---------------- AC-259.5: the migration Job ----------------

def migrating(**extra) -> dict:
    c = comp("orders", ["orders-db"], resources=copy.deepcopy(RES), migrate=list(MIGRATE),
             env={"LOG_LEVEL": "INFO"}, volumes={"tmp": "/tmp"}, user=10001,
             secrets=[{"name": "orders-pay", "remote": {"keys": ["PAY_KEY"]}}], secretRefs=["shared-config"])
    c.update(copy.deepcopy(extra))
    return c


def migdoc(c=None, **top) -> dict:
    return system({"orders": c or migrating()}, resources={"orders-db": db()}, **top)


def migrate_job(g, env="dev", name="orders") -> dict:
    return yaml.safe_load(g[f"{odir(env, name)}/migrate-job.yaml"])


def test_each_instance_renders_a_migrate_job_ac_259_5(tmp_path):  # AC-259.5
    g = ok(tmp_path, migdoc(migrating(instances={"dev": {}, "staging": {}, "prod": {}})))
    for env in ("dev", "staging", "prod"):
        assert "migrate-job.yaml" in names(g, env, "orders"), env
        k = yaml.safe_load(g[f"{odir(env, 'orders')}/kustomization.yaml"])
        assert "migrate-job.yaml" in k["resources"] and "deployment.yaml" in k["resources"]


def test_the_migrate_job_document_is_what_the_design_says_ac_259_5(tmp_path):  # AC-259.5
    j = migrate_job(ok(tmp_path, migdoc()))
    assert (j["apiVersion"], j["kind"]) == ("batch/v1", "Job")
    assert j["metadata"]["name"] == "orders-migrate"
    assert j["metadata"]["annotations"] == {"argocd.argoproj.io/hook": "Sync", "argocd.argoproj.io/sync-wave": "1",
                                            "argocd.argoproj.io/hook-delete-policy": "BeforeHookCreation"}
    labels = {"app.kubernetes.io/name": "orders-migrate", "app.kubernetes.io/part-of": "shop",
              "app.kubernetes.io/managed-by": "gitops-app", "app.kubernetes.io/component": "migrate"}
    assert j["metadata"]["labels"] == labels and j["spec"]["template"]["metadata"]["labels"] == labels
    assert "app" not in j["spec"]["template"]["metadata"]["labels"], "the component's Service must not select the migration pod"
    assert j["spec"]["backoffLimit"] == 0 and j["spec"]["activeDeadlineSeconds"] == 600
    assert j["spec"]["template"]["spec"]["restartPolicy"] == "Never"
    assert j["spec"]["template"]["spec"]["containers"][0]["command"] == MIGRATE


def test_the_migrate_job_pod_is_the_deployments_pod_without_http_ac_259_5(tmp_path):  # AC-259.5
    g = ok(tmp_path, migdoc())
    d = dep(g, name="orders")["spec"]["template"]["spec"]
    pod = migrate_job(g)["spec"]["template"]["spec"]
    want = copy.deepcopy(d["containers"][0])
    for key in ("ports", "startupProbe", "livenessProbe", "readinessProbe"):
        want.pop(key)
    want["env"] = [e for e in want["env"] if e["name"] != "PORT"]
    want["command"] = MIGRATE
    assert pod["containers"][0] == want
    assert pod["securityContext"] == d["securityContext"] and pod["volumes"] == d["volumes"]
    env = [e["name"] for e in pod["containers"][0]["env"]]
    assert "DATABASE_URL" in env
    assert {"secretRef": {"name": "orders-pay"}} in pod["containers"][0]["envFrom"]
    assert pod["containers"][0]["envFrom"] == d["containers"][0]["envFrom"]


def test_the_migrate_job_image_is_pinned_like_the_deployments_ac_259_5(tmp_path):  # AC-259.5
    write_system(tmp_path, migdoc(), pins={("dev", "orders"): "1.2.3"})
    assert render(tmp_path).returncode == 0
    k = yaml.safe_load((tmp_path / odir("dev", "orders") / "kustomization.yaml").read_text())
    assert k["images"] == [{"name": "ghcr.io/acme/orders", "newTag": "1.2.3"}]
    assert "migrate-job.yaml" in k["resources"]


def test_the_deployment_of_a_migrating_component_waits_for_the_job_ac_259_6(tmp_path):  # AC-259.6
    g = ok(tmp_path, migdoc())
    assert dep(g, name="orders")["metadata"]["annotations"] == {"argocd.argoproj.io/sync-wave": "2"}
    (tmp_path / "plain").mkdir()
    plain = ok(tmp_path / "plain", system({"api": comp("api", resources=RES)}))
    assert "sync-wave" not in str(dep(plain, name="api")["metadata"])


def test_removing_migrate_removes_the_job_file_ac_259_5(tmp_path):  # AC-259.5
    assert "migrate-job.yaml" in names(ok(tmp_path, migdoc()), "dev", "orders")
    g = ok(tmp_path, migdoc({k: v for k, v in migrating().items() if k != "migrate"}))
    assert "migrate-job.yaml" not in names(g, "dev", "orders")


def test_a_long_component_name_is_cut_for_the_job_name_ac_259_5():  # AC-259.5
    import model
    r = platform_render_module("render_259")
    name = "a" * 54 + "-bcdef"
    for fn in (model.migrate_job_name, r.migrate_job_name):
        assert fn("orders") == "orders-migrate"
        assert fn(name) == "a" * 54 + "-migrate"          # cut to 55 characters, "a...a-" loses its trailing dash
        assert len(fn("x" * 60)) == 55 + len("-migrate")


def test_a_worker_can_migrate_too_ac_259_5(tmp_path):  # AC-259.5
    w = worker(uses=["orders-db"], migrate=list(MIGRATE))
    g = ok(tmp_path, system({"worker": w}, resources={"orders-db": db()}))
    pod = migrate_job(g, name="worker")["spec"]["template"]["spec"]["containers"][0]
    assert pod["command"] == MIGRATE and "ports" not in pod


# ---------------- AC-259.7: the migrate refusals, one line each ----------------

@pytest.mark.parametrize("bad", ["alembic upgrade head", [], ["ok", 3]])
def test_migrate_must_be_a_list_of_strings_ac_259_7(tmp_path, bad):  # AC-259.7
    refused(tmp_path, migdoc(migrating(migrate=bad)), "components.orders.migrate must be a non-empty list of strings (arguments, never one shell string)")


def test_migrate_without_a_database_is_refused_ac_259_7(tmp_path):  # AC-259.7
    c = comp("orders", resources=RES, migrate=list(MIGRATE))
    refused(tmp_path, system({"orders": c}), "components.orders: migrate needs a database resource in uses (the migration runs against DATABASE_URL)")


def test_migrate_with_only_a_cache_in_uses_is_refused_ac_259_7(tmp_path):  # AC-259.7
    c = comp("orders", ["cache"], resources=RES, migrate=list(MIGRATE))
    refused(tmp_path, system({"orders": c}, resources={"cache": {"type": "cache"}}),
            "components.orders: migrate needs a database resource in uses (the migration runs against DATABASE_URL)")


def test_migrate_on_a_library_keeps_the_unknown_key_line_and_a_service_allows_it_ac_259_7(tmp_path):  # AC-259.7
    lib = {"type": "library", "lang": "python", "repo": "acme/lib", "migrate": list(MIGRATE)}
    fails(tmp_path, system({"lib": lib}), P + "components.lib: unknown key 'migrate' (allowed: ")
    err = fails(tmp_path, system({"api": comp("api", resources=RES, bogus=1)}), P + "components.api: unknown key 'bogus' (allowed: ")
    assert "migrate" in err, "a service component's allowed keys list migrate"


def test_migrate_on_a_scheduled_component_is_refused_ac_259_7(tmp_path):  # AC-259.7
    c = {"type": "service", "lang": "python", "repo": "acme/report", "image": "ghcr.io/acme/report", "schedule": "0 3 * * *", "user": 65532,
         "resources": copy.deepcopy(RES), "uses": ["orders-db"], "migrate": list(MIGRATE), "instances": {"dev": {}}}
    refused(tmp_path, system({"report": c}, resources={"orders-db": db()}),
            "components.report: migrate cannot be combined with schedule (a scheduled component has no rollout to run a migration before)")


def test_migrate_on_an_external_component_is_refused_ac_259_7(tmp_path):  # AC-259.7
    c = {"type": "service", "lang": "python", "repo": "acme/stock", "image": "ghcr.io/acme/stock", "migrate": list(MIGRATE),
         "external": {"kustomize": "external/stock"}, "instances": {"dev": {}}}
    refused(tmp_path, system({"stock": c}), "components.stock is external: migrate belongs in its package, not in system.yaml")


# ---------------- AC-259.9 (guard): systems without the new keys render as before ----------------

BEFORE = "158fbdc1"       # the commit before spec 259 touched the renderer (spec 258's CronJob)
RENDERERS = ["templates/gitops-app/scripts/render.py", "templates/cluster-gitops/scripts/system_render.py"]   # the template and its copy


def _frozen_render(tmp_path, doc, path) -> dict[str, str]:
    """The renderer of the commit before spec 259. A checkout without that commit (a shallow clone) fails the guard, never skips it:
    a skipped guard would say nothing about AC-259.9 (CI fetches the full history, `fetch-depth: 0`)."""
    got = subprocess.run(["git", "show", f"{BEFORE}:{path}"], cwd=ROOT, capture_output=True, text=True)
    if got.returncode != 0:
        pytest.fail(f"commit {BEFORE} is not available in this checkout ({got.stderr.strip()}): fetch the full history, the guard cannot pass without it")
    script = tmp_path / "render_before_259.py"
    script.write_text(got.stdout)
    root = tmp_path / "before"
    root.mkdir()
    write_system(root, doc, pins=PINS)
    p = render(root, script=script)
    assert p.returncode == 0, p.stderr
    return generated(root)


@pytest.mark.parametrize("path", RENDERERS, ids=["render.py", "system_render.py"])
@pytest.mark.parametrize("make", [full5, rich5], ids=["full", "rich"])
def test_a_system_without_the_new_keys_renders_the_same_files_ac_259_9(tmp_path, make, path):  # AC-259.9  (guard)
    doc = make()
    before = _frozen_render(tmp_path, doc, path)
    root = tmp_path / "after"
    root.mkdir()
    write_system(root, doc, pins=PINS)
    p = render(root, script=ROOT / path)
    assert p.returncode == 0, p.stderr
    after = generated(root)
    assert sorted(after) == sorted(before)
    assert not [k for k in before if before[k] != after[k]]


def test_no_migrate_job_and_no_wave_appear_without_migrate_ac_259_9(tmp_path):  # AC-259.9  (guard)
    write_system(tmp_path, rich5(), pins=PINS)
    assert render(tmp_path).returncode == 0
    g = generated(tmp_path)
    assert not [k for k in g if k.endswith("migrate-job.yaml")]
    assert not [k for k, v in g.items() if k.endswith("deployment.yaml") and "sync-wave" in v]
