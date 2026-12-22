"""Spec 258 acceptance tests, the renderer: a service component with `schedule` renders a CronJob (AC-258.1, .2, .3) and a system
without the new keys renders as before (AC-258.8).

Contract: design.md, sections "system.yaml keys", "Render errors", "Rendered files of a scheduled instance" and "Guard-rail policy".
The renderer runs as a script in a hand-built checkout (system_fixtures, resources_fixtures); nothing touches the network or a cluster.
A test names its criterion in a `# AC-258.n` comment."""
import copy
import os
import subprocess

import pytest
import yaml

from broker_fixtures import broker, events
from resources_fixtures import APP, comp, db, fails, ok, tree
from scale_fixtures import labels, odir
from system_fixtures import ROOT, full5, generated, render, render5, rich5, tiny, write_system, PINS

P = "applications/shop/system.yaml: "
RES = {"requests": {"cpu": "50m", "memory": "128Mi"}, "limits": {"memory": "256Mi"}}
CRON = "0 3 * * *"
EXCLUDED = ("port", "probes", "expose", "replicas", "scale", "metrics")
WHY = "(a scheduled component runs to completion: no port, probes, expose, replicas, scale or metrics)"
CRON_TEXT = "is not a five-field cron expression (minute hour day-of-month month day-of-week, in UTC)"


def job(name="report", envs=("dev", "staging", "prod"), **extra) -> dict:
    """A scheduled component: an image and a schedule, no port and no probes."""
    c = {"type": "service", "lang": "python", "repo": f"acme/{name}", "image": f"ghcr.io/acme/{name}", "schedule": CRON, "user": 65532,
         "resources": copy.deepcopy(RES), "instances": {e: {} for e in envs}}
    c.update(copy.deepcopy(extra))
    return c


def sched(tmp_path=None, resources=None, comps=None, apis=None, **top) -> dict:
    doc = tiny()
    doc["components"] = comps if comps is not None else {"report": job()}
    doc["secretStore"] = {"name": "platform-secrets", "kind": "ClusterSecretStore"}
    if resources is not None:
        doc["resources"] = resources
    if apis is not None:
        doc["apis"] = apis
    doc.update(copy.deepcopy(top))
    return doc


def cronjob(g, env="dev", name="report") -> dict:
    return yaml.safe_load(g[f"{odir(env, name)}/cronjob.yaml"])


def pod_of(cj: dict) -> dict:
    return cj["spec"]["jobTemplate"]["spec"]["template"]["spec"]


def names(g, env, name) -> list[str]:
    return sorted(k.rsplit("/", 1)[-1] for k in g if k.startswith(odir(env, name) + "/"))


# ---------------- AC-258.1: one CronJob per instance, and nothing HTTP ----------------

def test_a_scheduled_instance_renders_a_cronjob_and_no_http_objects_ac_258_1(tmp_path):  # AC-258.1
    g = ok(tmp_path, sched())
    for env in ("dev", "staging", "prod"):
        assert names(g, env, "report") == ["cronjob.yaml", "kustomization.yaml"], env
    everything = " ".join(g)
    for gone in ("deployment.yaml", "service.yaml", "httproute.yaml", "hpa.yaml", "scaledobject.yaml", "poddisruptionbudget"):
        assert gone not in everything, gone


def test_the_cronjob_document_is_what_the_design_says_ac_258_1(tmp_path):  # AC-258.1
    doc = sched(comps={"report": job(env={"LOG_LEVEL": "INFO"})})
    got = cronjob(ok(tmp_path, doc))
    pod_labels = labels("report")
    container = {"name": "app", "image": "ghcr.io/acme/report", "env": [{"name": "LOG_LEVEL", "value": "INFO"}], "resources": RES,
                 "securityContext": {"runAsNonRoot": True, "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                     "capabilities": {"drop": ["ALL"]}, "runAsUser": 65532}}
    assert got == {
        "apiVersion": "batch/v1", "kind": "CronJob", "metadata": {"name": "report", "labels": pod_labels},
        "spec": {"schedule": CRON, "timeZone": "Etc/UTC", "concurrencyPolicy": "Forbid", "suspend": False, "startingDeadlineSeconds": 300,
                 "successfulJobsHistoryLimit": 3, "failedJobsHistoryLimit": 3,
                 "jobTemplate": {"metadata": {"labels": pod_labels},
                                 "spec": {"backoffLimit": 1,
                                          "template": {"metadata": {"labels": pod_labels},
                                                       "spec": {"securityContext": {"runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}},
                                                                "containers": [container], "restartPolicy": "Never"}}}}}}


def test_the_kustomization_pins_the_image_the_way_a_deployment_does_ac_258_1(tmp_path):  # AC-258.1
    write_system(tmp_path, sched(), pins={("dev", "report"): "1.2.3"})
    assert render(tmp_path).returncode == 0
    k = yaml.safe_load((tmp_path / odir("dev", "report") / "kustomization.yaml").read_text())
    assert k["resources"] == ["cronjob.yaml"]
    assert k["images"] == [{"name": "ghcr.io/acme/report", "newTag": "1.2.3"}]


def test_a_new_pin_moves_the_cronjobs_image_tag_as_for_a_deployment_ac_258_4(tmp_path):  # AC-258.4
    import model
    write_system(tmp_path, sched(), pins={("dev", "report"): "1.0.0"})
    assert render(tmp_path).returncode == 0
    app_dir = tmp_path / APP
    model.write_pin(app_dir, "dev", "report", "2.0.0")          # what pin-dev and /instance:promote write
    assert render(tmp_path).returncode == 0, "a render after the pin keeps it"
    assert model.read_pin(app_dir, "dev", "report") == "2.0.0"
    k = yaml.safe_load((app_dir / "overlays/dev/report/kustomization.yaml").read_text())
    assert k["images"] == [{"name": "ghcr.io/acme/report", "newTag": "2.0.0"}] and k["resources"] == ["cronjob.yaml"]


def test_the_pod_gets_what_the_deployment_gets_without_ports_and_probes_ac_258_1(tmp_path):  # AC-258.1
    shared = {"uses": ["orders-db"], "env": {"LOG_LEVEL": "INFO", "A_FIRST": "1"}, "secretRefs": ["shared-config"], "volumes": {"tmp": "/tmp"},
              "consumes": ["jobs"], "secrets": [{"name": "report-pay", "remote": {"keys": ["PAY_KEY"]}}], "user": 10001}

    def system_with(report: dict) -> dict:
        return sched(resources={"orders-db": db(), "bus": broker()}, apis=events("jobs"),
                     comps={"report": report, "api": comp("api", provides=["jobs"], resources=RES)},
                     environments={"dev": {"host": "{component}.{system}-dev.localhost", "observability": {"ui": "lgtm"}}, "staging": {}, "prod": {}})

    plain = comp("report", resources=RES, **shared)           # the same component as a Deployment: the reference for the pod
    plain["instances"] = {"dev": {}}
    (tmp_path / "plain").mkdir()
    (tmp_path / "cron").mkdir()
    dep = yaml.safe_load(ok(tmp_path / "plain", system_with(plain))[f"{odir('dev', 'report')}/deployment.yaml"])["spec"]["template"]["spec"]
    cj_pod = pod_of(cronjob(ok(tmp_path / "cron", system_with(job(**shared, instances={"dev": {}})))))
    want = copy.deepcopy(dep["containers"][0])
    for key in ("ports", "startupProbe", "livenessProbe", "readinessProbe"):
        want.pop(key)
    want["env"] = [e for e in want["env"] if e["name"] != "PORT"]
    got = cj_pod["containers"][0]
    assert "ports" not in got and not {"startupProbe", "livenessProbe", "readinessProbe"} & set(got)
    assert got == want, "the same container as the Deployment's, without ports, probes and PORT"
    assert cj_pod["securityContext"] == dep["securityContext"] and cj_pod["volumes"] == dep["volumes"]
    assert cj_pod["restartPolicy"] == "Never"
    env_names = [e["name"] for e in got["env"]]
    assert "OTEL_SERVICE_NAME" in env_names and "DATABASE_URL" in env_names and any(n.startswith("EVENTS_JOBS_") for n in env_names)


def test_command_replaces_the_entrypoint_ac_258_1(tmp_path):  # AC-258.1
    g = ok(tmp_path, sched(comps={"report": job(command=["python", "-m", "report", "--all"])}))
    assert pod_of(cronjob(g))["containers"][0]["command"] == ["python", "-m", "report", "--all"]


def test_without_command_the_image_entrypoint_stays_ac_258_1(tmp_path):  # AC-258.1
    assert "command" not in pod_of(cronjob(ok(tmp_path, sched())))["containers"][0]


def test_only_the_environments_with_an_instance_get_a_cronjob_ac_258_1(tmp_path):  # AC-258.1
    g = ok(tmp_path, sched(comps={"report": job(envs=("dev", "prod"))}))
    assert names(g, "dev", "report") == ["cronjob.yaml", "kustomization.yaml"] and names(g, "prod", "report") == ["cronjob.yaml", "kustomization.yaml"]
    assert names(g, "staging", "report") == []


def test_a_component_that_becomes_scheduled_loses_its_deployment_files_ac_258_1(tmp_path):  # AC-258.1
    plain = tiny()
    assert render5(tmp_path, plain).returncode == 0
    assert "deployment.yaml" in names(tree(tmp_path), "dev", "api")
    doc = sched(comps={"api": job("api", envs=("dev",))})
    g = ok(tmp_path, doc)
    assert names(g, "dev", "api") == ["cronjob.yaml", "kustomization.yaml"]


def _rules(policy: dict) -> list[dict]:
    return policy["spec"]["matchConstraints"]["resourceRules"]


def test_the_policy_of_an_environment_with_a_scheduled_instance_covers_cronjobs_ac_258_1(tmp_path):  # AC-258.1
    doc = sched(comps={"report": job(envs=("dev",)), "api": comp("api", envs=("staging",), resources=RES)},
                environments={"dev": {"host": "{component}.{system}-dev.localhost", "policy": "enforce"}, "staging": {"policy": "enforce"}, "prod": {}})
    g = ok(tmp_path, doc)
    dev, staging = yaml.safe_load(g[f"{APP}/policies/dev/policy.yaml"]), yaml.safe_load(g[f"{APP}/policies/staging/policy.yaml"])
    assert {"apiGroups": ["batch"], "apiVersions": ["v1"], "operations": ["CREATE", "UPDATE"], "resources": ["cronjobs"]} in _rules(dev)
    assert any(r["resources"] == ["deployments"] for r in _rules(dev))
    pod = next(v for v in dev["spec"]["variables"] if v["name"] == "pod")["expression"]
    assert pod == "object.kind == 'CronJob' ? object.spec.jobTemplate.spec.template.spec : object.spec.template.spec"
    assert all(r["resources"] == ["deployments"] for r in _rules(staging)), "an environment without a scheduled instance keeps today's policy"
    assert next(v for v in staging["spec"]["variables"] if v["name"] == "pod")["expression"] == "object.spec.template.spec"


# ---------------- AC-258.2: a time and a pause per environment ----------------

def test_an_instance_schedule_replaces_the_components_ac_258_2(tmp_path):  # AC-258.2
    c = job(envs=("dev", "staging", "prod"))
    c["instances"]["staging"] = {"schedule": "0 * * * *"}
    g = ok(tmp_path, sched(comps={"report": c}))
    assert [cronjob(g, e)["spec"]["schedule"] for e in ("dev", "staging", "prod")] == [CRON, "0 * * * *", CRON]


def test_a_suspended_instance_renders_a_suspended_cronjob_and_the_others_run_ac_258_2(tmp_path):  # AC-258.2
    c = job()
    c["instances"]["prod"] = {"suspend": True}
    g = ok(tmp_path, sched(comps={"report": c}))
    assert [cronjob(g, e)["spec"]["suspend"] for e in ("dev", "staging", "prod")] == [False, False, True]


def test_removing_suspend_writes_suspend_false_so_that_the_job_resumes_ac_258_2(tmp_path):  # AC-258.2
    c = job()
    c["instances"]["prod"] = {"suspend": True}
    assert cronjob(ok(tmp_path, sched(comps={"report": c})), "prod")["spec"]["suspend"] is True
    del c["instances"]["prod"]["suspend"]
    assert cronjob(ok(tmp_path, sched(comps={"report": c})), "prod")["spec"]["suspend"] is False
    c["instances"]["prod"] = {"suspend": False}
    assert cronjob(ok(tmp_path, sched(comps={"report": c})), "prod")["spec"]["suspend"] is False


# ---------------- AC-258.3: the refusals, one line each ----------------

def refused(tmp_path, doc, line: str) -> None:
    err = fails(tmp_path, doc, P + line)
    assert len([ln for ln in err.splitlines() if ln.strip()]) == 1, err


OTHER_VALUES = {"port": 8080, "probes": {"liveness": "/health", "readiness": "/ready"}, "expose": True, "replicas": 2,
                "scale": {"max": 3, "on": {"cpu": 70}}, "metrics": "/metrics"}


@pytest.mark.parametrize("key", EXCLUDED)
def test_schedule_with_an_http_or_scaling_key_is_refused_ac_258_3(tmp_path, key):  # AC-258.3
    refused(tmp_path, sched(comps={"report": job(**{key: OTHER_VALUES[key]})}), f"components.report: {key} cannot be combined with schedule {WHY}")


def test_the_excluded_keys_are_named_in_the_order_port_first_ac_258_3(tmp_path):  # AC-258.3
    refused(tmp_path, sched(comps={"report": job(replicas=2, port=8080)}), f"components.report: port cannot be combined with schedule {WHY}")


@pytest.mark.parametrize("key", ["replicas", "scale"])
def test_an_instance_replicas_or_scale_on_a_scheduled_component_is_refused_ac_258_3(tmp_path, key):  # AC-258.3
    c = job()
    c["instances"]["dev"] = {key: OTHER_VALUES[key]}
    refused(tmp_path, sched(comps={"report": c}), f"components.report.instances.dev: {key} cannot be combined with schedule {WHY}")


def test_schedule_with_provides_is_refused_ac_258_3(tmp_path):  # AC-258.3
    doc = sched(comps={"report": job(provides=["feed"])}, apis={"feed": {"type": "openapi"}})
    refused(tmp_path, doc, "components.report: provides cannot be combined with schedule (a scheduled component runs to completion and serves no API)")


def test_schedule_on_a_website_is_refused_ac_258_3(tmp_path):  # AC-258.3
    refused(tmp_path, sched(comps={"report": job(type="website", lang="typescript")}), "components.report: schedule needs type service (a website serves HTTP)")


@pytest.mark.parametrize("bad", ["every day", "0 3 * *", "0 3 * * * *", "61 * * * *", "*/0 * * * *", "", 5])
def test_a_schedule_that_is_not_five_cron_fields_is_refused_ac_258_3(tmp_path, bad):  # AC-258.3
    refused(tmp_path, sched(comps={"report": job(schedule=bad)}), f"components.report.schedule '{bad}' {CRON_TEXT}")


def test_a_bad_instance_schedule_is_refused_ac_258_3(tmp_path):  # AC-258.3
    c = job()
    c["instances"]["staging"] = {"schedule": "hourly"}
    refused(tmp_path, sched(comps={"report": c}), f"components.report.instances.staging.schedule 'hourly' {CRON_TEXT}")


def test_command_without_schedule_is_refused_ac_258_3(tmp_path):  # AC-258.3
    c = comp("api", resources=RES, command=["run"])
    refused(tmp_path, sched(comps={"api": c}), "components.api: command needs schedule (only a scheduled component replaces the image's entrypoint)")


@pytest.mark.parametrize("bad", ["python -m report", [], ["ok", 3], "", None])
def test_a_command_that_is_not_a_list_of_strings_is_refused_ac_258_3(tmp_path, bad):  # AC-258.3
    refused(tmp_path, sched(comps={"report": job(command=bad)}), "components.report.command must be a non-empty list of strings (arguments, never one shell string)")


def test_an_instance_schedule_without_a_component_schedule_is_refused_ac_258_3(tmp_path):  # AC-258.3
    c = comp("api", resources=RES)
    c["instances"]["dev"] = {"schedule": CRON}
    refused(tmp_path, sched(comps={"api": c}),
            "components.api.instances.dev: schedule needs schedule on the component (a component is scheduled in every environment or in none)")


@pytest.mark.parametrize("value", [True, False])
def test_suspend_without_a_schedule_is_refused_ac_258_3(tmp_path, value):  # AC-258.3
    c = comp("api", resources=RES)
    c["instances"]["dev"] = {"suspend": value}
    refused(tmp_path, sched(comps={"api": c}),
            "components.api.instances.dev: suspend needs schedule on the component (only a scheduled component can be suspended)")


@pytest.mark.parametrize("bad", ["yes", 1, None])
def test_suspend_must_be_a_boolean_ac_258_3(tmp_path, bad):  # AC-258.3
    c = job()
    c["instances"]["dev"] = {"suspend": bad}
    refused(tmp_path, sched(comps={"report": c}), "components.report.instances.dev.suspend must be true or false")


def test_a_scheduled_component_still_needs_an_image_ac_258_3(tmp_path):  # AC-258.3
    c = job()
    del c["image"]
    fails(tmp_path, sched(comps={"report": c}), P + "components.report: missing 'image'")


def test_a_refused_schedule_leaves_an_existing_render_untouched_ac_258_3(tmp_path):  # AC-258.3
    g = ok(tmp_path, sched())
    bad = sched(comps={"report": job(port=8080)})
    write_system(tmp_path, bad)
    assert render(tmp_path).returncode == 1
    assert tree(tmp_path) == g


# ---------------- AC-258.8 (guard): systems without the keys render as before ----------------

def _frozen_render(tmp_path, doc) -> dict[str, str]:
    """The renderer of the commit before spec 258 (8866281b) on the same system; skips when the history is not available."""
    got = subprocess.run(["git", "show", "8866281b:templates/gitops-app/scripts/render.py"], cwd=ROOT, capture_output=True, text=True)
    if got.returncode != 0:
        if os.environ.get("CI"):
            pytest.fail("commit 8866281b is not available in this CI checkout: fetch full history, the guard cannot pass without it")
        pytest.skip("commit 8866281b is not available in this checkout")
    script = tmp_path / "render_before_258.py"
    script.write_text(got.stdout)
    root = tmp_path / "before"
    root.mkdir()
    write_system(root, doc, pins=PINS)
    p = render(root, script=script)
    assert p.returncode == 0, p.stderr
    return generated(root)


SPEC_249_LABEL = ("app.kubernetes.io/managed-by", "gitops-app")


def _without_249(text: str) -> str:
    """Spec 249's two render changes taken out (approved by the person 2026-12-20): the namespace label in
    `syncPolicy.managedNamespaceMetadata` and the `{name, namespace}` list elements with `destination.namespace: '{{namespace}}'`.
    A text that is not YAML is kept as it is; nothing else is left out."""
    try:
        docs = list(yaml.safe_load_all(text))
    except yaml.YAMLError:
        return text
    for d in docs:
        if not isinstance(d, dict) or d.get("kind") not in ("Application", "ApplicationSet"):
            continue
        spec = d.get("spec") or {}
        app = (spec.get("template") or {}).get("spec") or {} if d["kind"] == "ApplicationSet" else spec
        sync = app.get("syncPolicy") or {}
        labels = (sync.get("managedNamespaceMetadata") or {}).get("labels") or {}
        if labels.get(SPEC_249_LABEL[0]) == SPEC_249_LABEL[1]:
            del labels[SPEC_249_LABEL[0]]
            if not labels:
                sync["managedNamespaceMetadata"].pop("labels")
            if not sync["managedNamespaceMetadata"]:
                del sync["managedNamespaceMetadata"]
        dest = app.get("destination") or {}
        if d["kind"] == "ApplicationSet" and dest.get("namespace") == "{{namespace}}":
            elements = [e for g in spec.get("generators") or [] for e in (g.get("list") or {}).get("elements") or []]
            spaces = {e.get("namespace") for e in elements}
            if len(spaces) == 1 and None not in spaces:
                dest["namespace"] = spaces.pop()
                for e in elements:
                    del e["namespace"]
    return yaml.safe_dump_all(docs, sort_keys=False)


@pytest.mark.parametrize("make", [full5, rich5], ids=["full", "rich"])
def test_a_system_without_the_new_keys_renders_the_same_files_ac_258_8(tmp_path, make):  # AC-258.8  (guard)
    doc = make()
    before = {k: _without_249(v) for k, v in _frozen_render(tmp_path, doc).items()}
    root = tmp_path / "after"
    root.mkdir()
    write_system(root, doc, pins=PINS)
    p = render(root)
    assert p.returncode == 0, p.stderr
    after = {k: _without_249(v) for k, v in generated(root).items()}
    assert sorted(after) == sorted(before)
    changed = [k for k in before if before[k] != after[k]]
    assert not changed, changed


def test_no_cronjob_and_no_cronjob_policy_rule_appear_without_a_schedule_ac_258_8(tmp_path):  # AC-258.8  (guard)
    write_system(tmp_path, rich5(), pins=PINS)
    assert render(tmp_path).returncode == 0
    g = generated(tmp_path)
    assert not [k for k in g if k.endswith("cronjob.yaml")]
    for path, text in g.items():
        if path.endswith("/policy.yaml") and "/policies/" in path:
            assert "cronjobs" not in text and "CronJob" not in text, path
