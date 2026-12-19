"""Spec 258 acceptance tests, delivery of a scheduled component (AC-258.4): the waits follow the pin in the CronJob's pod template and
ignore the CronJob's own health, and `cplat system status` shows the last run, its result and `suspended` instead of replicas.

Contract: design.md, sections "Waits" and "/system:status". Argo CD, kubectl and the clock are faked; nothing touches a cluster.
A test names its criterion in a `# AC-258.n` comment."""
import json
import re
import subprocess

import pytest

import cplat
import envwait
import ship
import status
from support258 import CRON, built, doc_with_job
from system_fixtures import write_system

CTX = "ctx-good"
NEW, OLD = "ghcr.io/acme/report:1.2.3", "ghcr.io/acme/report:1.0.0"
JSONPATH = "jsonpath={.spec.jobTemplate.spec.template.spec.containers[*].image}"


def cronjob_res(health=None, name="report", ns="shop-dev") -> dict:
    res = {"group": "batch", "version": "v1", "kind": "CronJob", "name": name, "namespace": ns}
    return {**res, "health": {"status": health}} if health else res


def other(kind="Secret", health=None, group="") -> dict:
    res = {"group": group, "version": "v1", "kind": kind, "name": f"x-{kind.lower()}", "namespace": "shop-dev"}
    return {**res, "health": {"status": health}} if health else res


def app_status(app_health="Suspended", resources=None, images=(OLD,), rev="abc1234") -> dict:
    return {"sync": {"status": "Synced", "revision": rev}, "health": {"status": app_health}, "summary": {"images": list(images)},
            "resources": resources if resources is not None else [cronjob_res(app_health), other()]}


class Kube:
    """`ship.run` for `kubectl`: answers `get cronjob` with the image of the CronJob's pod template and records every call."""

    def __init__(self, template_images=(NEW,), app=None):
        self.template, self.calls, self.app = list(template_images), [], app

    def __call__(self, cmd, **kw):
        self.calls.append(list(cmd))
        if "cronjob" in cmd:
            return subprocess.CompletedProcess(cmd, 0, " ".join(self.template), "")
        if "application" in cmd and "get" in cmd:
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": self.app}), "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def cronjob_calls(self) -> list[list[str]]:
        return [c for c in self.calls if "cronjob" in c]


@pytest.fixture()
def kube(monkeypatch):
    k = Kube()
    monkeypatch.setattr(ship, "run", k)
    return k


def judge(st, tag="1.2.3"):
    target = envwait.Target(app="shop-report-dev", tag=tag, component=True, name="report", env="dev")
    return envwait.judge(target, st, "abc1234", lambda rev: True, CTX)


# ---------------- AC-258.4: the waits follow the pin in the pod template ----------------

def test_cronjob_images_reads_the_pod_template_of_each_cronjob_ac_258_4(kube):  # AC-258.4
    got = ship.cronjob_images(CTX, app_status(resources=[cronjob_res(), other()]))
    assert got == [NEW]
    [call] = kube.cronjob_calls()
    assert ["get", "cronjob", "report"] == call[call.index("get"):call.index("get") + 3]
    assert call[call.index("-n") + 1] == "shop-dev" and JSONPATH in call and call[call.index("--context") + 1] == CTX


def test_cronjob_images_makes_no_kubectl_call_without_a_cronjob_ac_258_4(kube):  # AC-258.4
    dep = {"group": "apps", "version": "v1", "kind": "Deployment", "name": "api", "namespace": "shop-dev"}
    assert ship.cronjob_images(CTX, app_status(resources=[dep, other()])) == []
    assert ship.cronjob_images(CTX, {"resources": None}) == [] and ship.cronjob_images(CTX, {}) == []
    assert kube.calls == []


def test_a_kind_cronjob_of_another_group_is_not_a_batch_cronjob_ac_258_4(kube):  # AC-258.4
    assert ship.cronjob_images(CTX, app_status(resources=[{**cronjob_res(), "group": "example.com"}])) == []
    assert kube.calls == []


@pytest.mark.parametrize("own", ["Suspended", "Degraded", "Healthy", "Progressing"])
def test_the_cronjobs_own_health_is_ignored_ac_258_4(own):  # AC-258.4
    st = app_status(app_health=own, resources=[cronjob_res(own), other(health="Healthy")])
    assert envwait.effective_health(st) == "Healthy"


@pytest.mark.parametrize("healths, worst", [
    (["Healthy", "Degraded", "Progressing"], "Degraded"), (["Missing", "Progressing"], "Missing"), (["Progressing", "Unknown"], "Progressing"),
    (["Unknown", "Healthy"], "Unknown"), (["Healthy", None], "Healthy"), (["Degraded", "Missing"], "Degraded")])
def test_the_health_of_a_cronjob_application_is_the_worst_of_the_other_resources_ac_258_4(healths, worst):  # AC-258.4
    res = [cronjob_res("Degraded"), *[other(kind=f"K{i}", health=h) for i, h in enumerate(healths)]]
    assert envwait.effective_health(app_status("Degraded", resources=res)) == worst


def test_a_resource_without_health_counts_as_healthy_ac_258_4():  # AC-258.4
    assert envwait.effective_health(app_status("Suspended", resources=[cronjob_res("Suspended")])) == "Healthy"


def test_an_application_without_a_cronjob_keeps_its_own_health_ac_258_4():  # AC-258.4
    dep = {"group": "apps", "version": "v1", "kind": "Deployment", "name": "api", "namespace": "shop-dev", "health": {"status": "Healthy"}}
    assert envwait.effective_health(app_status("Progressing", resources=[dep])) == "Progressing"
    assert envwait.effective_health(app_status("Degraded", resources=[dep, other(health="Healthy")])) == "Degraded"


@pytest.mark.parametrize("own", ["Suspended", "Degraded"])
def test_the_pin_has_landed_when_the_template_has_the_tag_whatever_the_last_run_did_ac_258_4(kube, own):  # AC-258.4
    kind, line, why = judge(app_status(own, images=(OLD,)))
    assert (kind, why) == ("reached", ""), (line, why)


def test_old_job_pods_in_the_summary_do_not_hide_the_new_template_ac_258_4(kube):  # AC-258.4
    kind, *_ = judge(app_status("Healthy", images=(OLD,)))
    assert kind == "reached"


def test_the_old_tag_in_the_template_keeps_waiting_for_the_image_ac_258_4(monkeypatch):  # AC-258.4
    k = Kube(template_images=(OLD,))
    monkeypatch.setattr(ship, "run", k)
    kind, _line, why = judge(app_status("Suspended", images=(OLD,)))
    assert kind == "behind" and "waiting for image" in why
    assert k.cronjob_calls(), "the answer comes from the CronJob's pod template"


def test_another_resource_that_is_degraded_is_red_ac_258_4(kube):  # AC-258.4
    st = app_status("Degraded", resources=[cronjob_res("Suspended"), other(kind="Pod", health="Degraded")])
    assert envwait.effective_health(st) == "Degraded"
    kind, _line, why = judge(st)
    assert kind == "red" and "Degraded" in why


def test_a_deployment_application_is_judged_as_before_ac_258_4(monkeypatch):  # AC-258.4
    calls = []
    monkeypatch.setattr(ship, "run", lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "ghcr.io/acme/api:1.2.3", ""))
    dep = {"group": "apps", "version": "v1", "kind": "Deployment", "name": "api", "namespace": "shop-dev", "health": {"status": "Degraded"}}
    st = {"sync": {"status": "Synced", "revision": "abc1234"}, "health": {"status": "Degraded"}, "summary": {"images": []}, "resources": [dep]}
    assert ship.cronjob_images(CTX, st) == [], "no CronJob among the resources"
    kind, _line, why = judge(st)
    assert kind == "red" and why.startswith("health Degraded")
    assert not [c for c in calls if "cronjob" in c], "a Deployment application reads no CronJob"


def _clock(monkeypatch):
    t = {"now": 0.0}
    monkeypatch.setattr(ship, "now", lambda: t["now"])
    monkeypatch.setattr(ship, "sleep", lambda s: t.__setitem__("now", t["now"] + s))


@pytest.mark.parametrize("own", ["Suspended", "Degraded"])
def test_ship_deploy_waits_for_the_tag_in_the_cronjob_and_not_for_its_health_ac_258_4(monkeypatch, own):  # AC-258.4
    _clock(monkeypatch)
    monkeypatch.setattr(ship, "run", Kube(app=app_status(own, images=(OLD,))))
    assert ship.argo_health("lan", "shop-report-dev", 40, 20, images={"1.2.3"}) == "Synced/Healthy"


def test_ship_deploy_keeps_waiting_while_the_template_has_the_old_tag_ac_258_4(monkeypatch):  # AC-258.4
    _clock(monkeypatch)
    k = Kube(template_images=(OLD,), app=app_status("Suspended", images=(OLD,)))
    monkeypatch.setattr(ship, "run", k)
    assert ship.argo_health("lan", "shop-report-dev", 40, 20, images={"1.2.3"}).startswith("waiting for")
    assert k.cronjob_calls(), "the wait reads the CronJob's pod template"


def test_ship_deploy_returns_the_degraded_state_of_another_resource_ac_258_4(monkeypatch):  # AC-258.4
    _clock(monkeypatch)
    st = app_status("Degraded", resources=[cronjob_res("Suspended"), other(kind="Pod", health="Degraded")])
    monkeypatch.setattr(ship, "run", Kube(app=st))
    assert ship.argo_health("lan", "shop-report-dev", 40, 20, images={"1.2.3"}) == "Synced/Degraded"


# ---------------- AC-258.4: /system:status ----------------

T1, T2, T3 = "2026-12-18T03:00:02Z", "2026-12-19T03:00:04Z", "2026-12-19T04:00:01Z"


def job(name, start, cond=None) -> dict:
    st: dict = {"startTime": start}
    if cond:
        st["conditions"] = [{"type": cond, "status": "True"}]
    return {"metadata": {"name": name, "labels": {"app.kubernetes.io/name": "report"}}, "status": st}


class Cluster:
    """`status.sh`: every Argo CD application Synced/Healthy and the Jobs the test lists (per namespace); anything else fails."""

    def __init__(self, apps, jobs=None, good=(CTX,), unreadable=False):
        self.apps, self.jobs, self.good, self.unreadable, self.calls = apps, jobs or {}, set(good), unreadable, []

    def __call__(self, cmd):
        self.calls.append(list(cmd))
        if cmd[0] != "kubectl" or cmd[cmd.index("--context") + 1] not in self.good:
            return None
        if "jobs" in cmd:
            if self.unreadable:
                return "not json"
            ns = cmd[cmd.index("-n") + 1]
            return json.dumps({"items": self.jobs.get(ns, [])})
        if "applications" in cmd:
            return json.dumps({"items": [{"metadata": {"name": a}, "status": {"sync": {"status": "Synced"}, "health": {"status": "Healthy"}}} for a in self.apps]})
        return None

    def job_calls(self) -> list[list[str]]:
        return [c for c in self.calls if "jobs" in c]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    write_system(tmp_path, doc_with_job(prod={"suspend": True}), pins={("dev", "report"): "1.2.3", ("staging", "report"): "1.2.3", ("prod", "report"): "1.0.0",
                                                                     ("dev", "api"): "1.2.3"})
    m = built(doc_with_job(prod={"suspend": True}))
    cluster = Cluster([i.argo_application for i in m.instances])
    monkeypatch.setattr(status, "sh", cluster)
    return type("World", (), {"repo": tmp_path, "cluster": cluster})


def status_json(w, capsys, *extra) -> dict:
    assert cplat.main(["system", "status", "--json", "--repo-dir", str(w.repo), *extra]) == 0
    return json.loads(capsys.readouterr().out)


def status_text(w, capsys, *extra) -> str:
    assert cplat.main(["system", "status", "--repo-dir", str(w.repo), *extra]) == 0
    return capsys.readouterr().out


class Cell(dict):
    """A status cell; asking for a key it lacks is a failed assertion (the behaviour is missing), not a KeyError in the test."""

    def __missing__(self, key):
        raise AssertionError(f"the status cell has no {key!r}: it has {sorted(self)}")


def cell(doc, component, env):
    return Cell(next(r for r in doc["rows"] if r["component"] == component)["cells"][env])


def test_a_succeeded_last_run_shows_its_start_and_result_ac_258_4(world, capsys):  # AC-258.4
    world.cluster.jobs["shop-dev"] = [job("report-1", T1, "Failed"), job("report-2", T2, "Complete")]
    c = cell(status_json(world, capsys, "--context", CTX), "report", "dev")
    assert c["job"] == {"schedule": CRON, "last_run": T2, "result": "succeeded", "suspended": False}
    assert list(c["job"]) == ["schedule", "last_run", "result", "suspended"]
    assert "scale" not in c
    assert c["tag"] == "1.2.3", "the pinned version is shown as for a Deployment"


def test_a_failed_last_run_is_failed_ac_258_4(world, capsys):  # AC-258.4
    world.cluster.jobs["shop-dev"] = [job("report-2", T2, "Failed"), job("report-1", T1, "Complete")]
    assert cell(status_json(world, capsys, "--context", CTX), "report", "dev")["job"]["result"] == "failed"


def test_a_run_that_is_still_going_leaves_the_previous_result_ac_258_4(world, capsys):  # AC-258.4
    world.cluster.jobs["shop-dev"] = [job("report-1", T1, "Complete"), job("report-3", T3)]
    j = cell(status_json(world, capsys, "--context", CTX), "report", "dev")["job"]
    assert (j["last_run"], j["result"]) == (T1, "succeeded")


def test_no_finished_job_is_never_ran_ac_258_4(world, capsys):  # AC-258.4
    world.cluster.jobs["shop-dev"] = [job("report-3", T3)]
    j = cell(status_json(world, capsys, "--context", CTX), "report", "dev")["job"]
    assert (j["last_run"], j["result"]) == (None, "never ran")
    world.cluster.jobs["shop-dev"] = []
    assert cell(status_json(world, capsys, "--context", CTX), "report", "dev")["job"]["result"] == "never ran"


def test_the_jobs_are_read_by_the_components_label_in_the_instances_namespace_ac_258_4(world, capsys):  # AC-258.4
    status_json(world, capsys, "--context", CTX)
    want = ["kubectl", "--context", CTX, "-n", "shop-dev", "get", "jobs", "-l", "app.kubernetes.io/name=report", "-o", "json"]
    assert want in world.cluster.job_calls()
    assert {c[c.index("-n") + 1] for c in world.cluster.job_calls()} == {"shop-dev", "shop-staging", "shop-prod"}
    assert all("api" not in " ".join(c) for c in world.cluster.job_calls()), "the Deployment component reads no Jobs"


def test_an_unreadable_cluster_or_answer_is_unknown_ac_258_4(world, capsys):  # AC-258.4
    j = cell(status_json(world, capsys, "--context", "ctx-bad"), "report", "dev")["job"]
    assert (j["last_run"], j["result"]) == (None, "unknown")
    world.cluster.unreadable = True
    j = cell(status_json(world, capsys, "--context", CTX), "report", "dev")["job"]
    assert (j["last_run"], j["result"]) == (None, "unknown")


def test_without_a_context_the_result_is_unknown_and_no_job_is_read_ac_258_4(world, capsys):  # AC-258.4
    j = cell(status_json(world, capsys), "report", "dev")["job"]
    assert (j["last_run"], j["result"]) == (None, "unknown")
    assert world.cluster.job_calls() == []


def test_a_suspended_instance_says_so_ac_258_4(world, capsys):  # AC-258.4
    doc = status_json(world, capsys, "--context", CTX)
    assert [cell(doc, "report", e)["job"]["suspended"] for e in ("dev", "staging", "prod")] == [False, False, True]


def test_a_component_without_a_schedule_has_no_job_cell_ac_258_4(world, capsys):  # AC-258.4
    doc = status_json(world, capsys, "--context", CTX)
    assert "job" in cell(doc, "report", "dev"), "the scheduled component has one"
    assert "job" not in cell(doc, "api", "dev")


def test_the_text_cell_ends_with_the_last_run_and_result_ac_258_4(world, capsys):  # AC-258.4
    world.cluster.jobs["shop-dev"] = [job("report-2", T2, "Complete")]
    out = status_text(world, capsys, "--context", CTX)
    assert f"argo Synced/Healthy  last run {T2} succeeded" in out
    assert not re.search(r"replicas \d", out.split("report", 1)[1].split("\n")[0])


def test_the_text_cell_says_never_ran_unknown_and_suspended_ac_258_4(world, capsys):  # AC-258.4
    out = status_text(world, capsys, "--context", CTX)
    assert "argo Synced/Healthy  never ran" in out
    assert re.search(r"never ran  suspended", out), "prod is suspended: `suspended` follows the last run"
    out = status_text(world, capsys)
    assert "  last run unknown" in out
