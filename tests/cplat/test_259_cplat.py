"""Spec 259 acceptance tests, the cplat side: the model (AC-259.4, .5, .9), the smoke skip of a worker (AC-259.4), the waits that end red
on a failed migration (AC-259.6) and `cplat system status` (AC-259.4, AC-259.6).

Contract: design.md, sections "cplat model", "Smoke", "Waits", "/system:status". Argo CD, kubectl and the clock are faked; nothing touches
a cluster. A test names its criterion in a `# AC-259.n` comment."""
import json
import subprocess

import pytest
import yaml

import cplat
import envwait
import ship
import smoke
import status
from support258 import need
from system_fixtures import mod, tiny, write_system
from test_commands_114 import APP, commit, promote_repo, run, sysdoc  # noqa: F401  (promote_repo is a fixture)

CTX = "ctx-good"
LINE = "worker: no URL (worker), smoke skipped"
MIGRATE = ["alembic", "upgrade", "head"]
NS = "shop-dev"


def doc_with(migrate=True) -> dict:
    """`api` (plain), `worker` (port none) and `orders` (migrates) in dev."""
    doc = tiny()
    doc["secretStore"] = {"name": "platform-secrets", "kind": "ClusterSecretStore"}
    doc["resources"] = {"orders-db": {"type": "database"}}
    doc["components"]["worker"] = {"type": "service", "lang": "python", "repo": "acme/worker", "image": "ghcr.io/acme/worker", "port": "none",
                                   "instances": {"dev": {}}}
    orders = {"type": "service", "lang": "python", "repo": "acme/orders", "image": "ghcr.io/acme/orders", "port": 8080,
              "probes": {"liveness": "/health", "readiness": "/ready"}, "uses": ["orders-db"], "instances": {"dev": {}}}
    if migrate:
        orders["migrate"] = list(MIGRATE)
    doc["components"]["orders"] = orders
    return doc


def built(doc=None):
    return mod("model").build(doc or doc_with(), "shop")


# ---------------- the model ----------------

def test_a_port_none_component_is_a_worker_with_no_url_ac_259_4():  # AC-259.4
    m = built()
    assert need(m, "no_url_reason")("worker") == "worker"
    assert m.no_url_reason("api") is None and m.no_url_reason("orders") is None
    assert need(m.find_component("acme/worker", "worker"), "worker") is True
    assert need(m.find_component("acme/api", "api"), "worker") is False


def test_the_component_carries_its_migrate_list_ac_259_5():  # AC-259.5
    m = built()
    assert need(m.find_component("acme/orders", "orders"), "migrate") == tuple(MIGRATE)
    assert m.find_component("acme/api", "api").migrate == ()


def test_a_malformed_migrate_gives_an_empty_tuple_ac_259_5():  # AC-259.5  (the model stays lenient)
    d = doc_with()
    d["components"]["orders"]["migrate"] = "alembic upgrade head"
    assert need(built(d).find_component("acme/orders", "orders"), "migrate") == ()


def test_the_models_json_does_not_change_ac_259_9():  # AC-259.9  (guard: the new fields live on the dataclasses only)
    text = json.dumps(built().to_dict())
    assert '"migrate"' not in text and "alembic" not in text


# ---------------- AC-259.4: the smoke skip of a worker ----------------

@pytest.fixture()
def linked(tmp_path, monkeypatch):
    write_system(tmp_path, doc_with())
    monkeypatch.setattr(smoke, "_slug", lambda repo: "acme/worker")
    monkeypatch.setattr(smoke, "_app_dirs", lambda slug, repo, **kw: (["shop"], ""))
    monkeypatch.setattr(smoke, "_read", lambda slug, path, repo: yaml.safe_load((tmp_path / path).read_text()) if (tmp_path / path).is_file() else None)
    return tmp_path


def test_dev_url_of_a_worker_is_the_skip_line_ac_259_4(linked):  # AC-259.4
    assert smoke.dev_url(linked, ["acme/shop-gitops"], "worker") == (None, LINE)


def test_instance_verify_prints_the_line_and_exits_0_ac_259_4(linked, monkeypatch, capsys):  # AC-259.4
    monkeypatch.setattr(ship, "gitops_apps", lambda repo: ["acme/shop-gitops"])
    monkeypatch.setattr(ship, "service_name", lambda repo: "worker")
    monkeypatch.setattr(smoke, "env_context_for", lambda *a, **kw: None)
    monkeypatch.setattr(smoke, "record", lambda *a, **kw: pytest.fail("a skipped smoke is no evidence: nothing is recorded"))
    monkeypatch.setattr(smoke, "run_smoke", lambda *a, **kw: pytest.fail("a worker has nothing to run against"))
    assert smoke.main(["run", "--repo", str(linked)]) == 0
    assert LINE in capsys.readouterr().out.splitlines()


def test_the_ship_smoke_step_adds_the_line_and_finishes_as_not_run_ac_259_4(linked, monkeypatch):  # AC-259.4
    seen = {}

    def finish(repo, st, result, lines, *a, **kw):
        seen.update(result=result, lines=list(lines))
        return True, [*lines, "Smoke (dev): finished"]

    monkeypatch.setattr(ship, "_smoke_finish", finish)
    ok, _lines = ship._smoke_step(linked, {"spec": "259-x"}, ["acme/shop-gitops"], "worker", ["Argo CD: Synced/Healthy"], None)
    assert ok is True
    assert seen["result"].outcome == "not-run" and seen["result"].reason == LINE
    assert LINE in seen["lines"]


# ---------------- AC-259.6: the prod promotion PR names the migration (A4) ----------------

def test_the_prod_promotion_pr_names_each_migrating_component_and_its_command_ac_259_6(promote_repo, monkeypatch):  # AC-259.6
    import gitops
    doc = sysdoc(promote_repo)
    doc["components"]["api"]["uses"] = ["orders-db"]
    doc["components"]["api"]["migrate"] = list(MIGRATE)
    doc["resources"] = {"orders-db": {"type": "database"}}
    doc["components"]["web"]["instances"] = {"dev": {}, "staging": {}}
    (promote_repo / APP / "system.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    commit(promote_repo)
    seen = []
    monkeypatch.setattr(gitops, "open_pr", lambda repo, branch, title, body: seen.append(body) or "https://github.com/acme/shop-gitops/pull/4")
    rc = run("instance", "promote", "api", "web", "--to", "prod", "--version", "api=v1.3.0,web=v1.3.0", "--no-verify", "--pr", "--repo-dir", promote_repo)
    assert rc == 0
    [body] = seen
    lines = [ln for ln in body.splitlines() if ln.endswith("(migration)")]
    assert lines == ["- api runs `alembic upgrade head` before its new version starts (migration)"], "one line, for the component with migrate"


# ---------------- AC-259.6: the waits end red on a failed migration ----------------

def migration_status(phase="Running", hook="Failed", rev="abc1234", op_rev="abc1234", message="BackoffLimitExceeded", name="orders-migrate", kind="Job") -> dict:
    res = {"group": "batch", "version": "v1", "kind": kind, "name": name, "namespace": NS, "hookPhase": hook}
    if message:
        res["message"] = message
    return {"sync": {"status": "OutOfSync", "revision": rev}, "health": {"status": "Progressing"}, "summary": {"images": ["ghcr.io/acme/orders:1.0.0"]},
            "resources": [], "operationState": {"phase": phase, "syncResult": {"revision": op_rev, "resources": [res]}}}


def test_a_failed_migrate_hook_of_this_revision_is_a_failure_ac_259_6():  # AC-259.6
    assert need(envwait, "migration_failure")(migration_status()) == ("orders-migrate", NS, "BackoffLimitExceeded")


@pytest.mark.parametrize("hook", ["Failed", "Error"])
def test_failed_and_error_hooks_count_ac_259_6(hook):  # AC-259.6
    assert need(envwait, "migration_failure")(migration_status(hook=hook, message="boom")) == ("orders-migrate", NS, "boom")


def test_a_failure_without_a_message_says_failed_ac_259_6():  # AC-259.6
    assert need(envwait, "migration_failure")(migration_status(message=None))[2] == "failed"


@pytest.mark.parametrize("st", [
    migration_status(hook="Succeeded"), migration_status(hook="Running"), migration_status(op_rev="old9999"),
    migration_status(name="orders-credentials"), migration_status(kind="Pod"), {}, {"operationState": {}}, {"sync": {"revision": "x"}}],
    ids=["succeeded", "running", "older-revision", "other-job", "other-kind", "empty", "no-result", "no-operation"])
def test_everything_else_is_no_failure_ac_259_6(st):  # AC-259.6
    assert need(envwait, "migration_failure")(st) is None


def test_the_line_names_the_job_and_the_command_to_read_its_log_ac_259_6():  # AC-259.6
    line = need(envwait, "migration_line")("ctx-x", ("orders-migrate", NS, "BackoffLimitExceeded"))
    assert line == "migration orders-migrate failed: BackoffLimitExceeded; read its log: kubectl --context ctx-x -n shop-dev logs job/orders-migrate"


def _judge(st, monkeypatch):
    monkeypatch.setattr(ship, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    target = envwait.Target(app="shop-orders-dev", tag="1.2.3", component=True, name="orders", env="dev")
    return envwait.judge(target, st, "abc1234", lambda rev: True, CTX)


@pytest.mark.parametrize("phase", ["Running", "Failed", "Error"])
def test_judge_is_red_with_the_migration_line_even_while_argo_retries_ac_259_6(monkeypatch, phase):  # AC-259.6
    kind, _line, why = _judge(migration_status(phase=phase), monkeypatch)
    assert kind == "red"
    assert why == envwait.migration_line(CTX, ("orders-migrate", NS, "BackoffLimitExceeded"))


def test_judge_ignores_a_migration_failure_of_an_older_revision_ac_259_6(monkeypatch):  # AC-259.6
    assert need(envwait, "migration_failure")(migration_status(op_rev="old9999")) is None
    _kind, _line, why = _judge(migration_status(op_rev="old9999"), monkeypatch)
    assert "migration" not in why


def _clock(monkeypatch):
    t = {"now": 0.0}
    monkeypatch.setattr(ship, "now", lambda: t["now"])
    monkeypatch.setattr(ship, "sleep", lambda s: t.__setitem__("now", t["now"] + s))


def test_ship_deploy_returns_the_migration_line_without_waiting_for_the_image_ac_259_6(monkeypatch):  # AC-259.6
    _clock(monkeypatch)
    st = migration_status()

    def run(cmd, **kw):
        out = json.dumps({"status": st}) if "application" in cmd and "get" in cmd else ""
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(ship, "run", run)
    got = ship.argo_health("lan", "shop-orders-dev", 40, 20, images={"1.2.3"})
    assert got == envwait.migration_line("lan", ("orders-migrate", NS, "BackoffLimitExceeded"))


# ---------------- /system:status ----------------

NOT_FOUND = 'Error from server (NotFound): jobs.batch "orders-migrate" not found'


def job_json(state) -> str:
    conds = {"failed": [{"type": "Failed", "status": "True"}], "succeeded": [{"type": "Complete", "status": "True"}], "running": []}[state]
    return json.dumps({"metadata": {"name": "orders-migrate"}, "status": {"conditions": conds}})


class Cluster:
    """The process runner of `status` (`status.run`, what `status.sh` wraps): every Argo CD application Synced/Healthy, and
    `kubectl get job orders-migrate` answers what the test sets. Like the real runner it reports a failed command as a nonzero
    return code with its stderr, so `sh` (stdout, or None on failure) cannot tell a missing Job from a cluster it cannot read:
    a missing Job is told by the NotFound line of kubectl's stderr (nonzero), or, when the command asks `--ignore-not-found`, by
    an empty stdout with return code 0. Any other failure (unknown context, forbidden, unparsable answer) is `unknown`.

    `job` is one of failed | succeeded | running | none (NotFound) | forbidden | garbage (not JSON)."""

    def __init__(self, apps, job="failed", good=(CTX,)):
        self.apps, self.job, self.good, self.calls = apps, job, set(good), []

    def __call__(self, cmd, **kw):
        self.calls.append(list(cmd))

        def done(rc, out="", err=""):
            return subprocess.CompletedProcess(cmd, rc, out, err)

        if cmd[0] != "kubectl" or "--context" not in cmd:
            return done(1, err="not available")
        if cmd[cmd.index("--context") + 1] not in self.good:
            return done(1, err=f'error: context "{cmd[cmd.index("--context") + 1]}" does not exist')
        if "get" in cmd and "job" in cmd:
            if self.job == "none":
                return done(0) if "--ignore-not-found" in cmd else done(1, err=NOT_FOUND)
            if self.job == "forbidden":
                return done(1, err='Error from server (Forbidden): jobs.batch "orders-migrate" is forbidden')
            return done(0, "not json" if self.job == "garbage" else job_json(self.job))
        if "applications" in cmd:
            return done(0, json.dumps({"items": [{"metadata": {"name": a}, "status": {"sync": {"status": "Synced"}, "health": {"status": "Healthy"}}} for a in self.apps]}))
        return done(1, err="not available")

    def job_calls(self):
        return [c for c in self.calls if "job" in c and "get" in c]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    write_system(tmp_path, doc_with(), pins={("dev", "orders"): "1.2.3", ("dev", "api"): "1.2.3", ("dev", "worker"): "1.2.3"})
    cluster = Cluster([i.argo_application for i in built().instances])
    monkeypatch.setattr(status, "run", cluster)
    return type("World", (), {"repo": tmp_path, "cluster": cluster})


def status_json(w, capsys, *extra) -> dict:
    assert cplat.main(["system", "status", "--json", "--repo-dir", str(w.repo), *extra]) == 0
    return json.loads(capsys.readouterr().out)


def cell(doc, component, env="dev") -> dict:
    return next(r for r in doc["rows"] if r["component"] == component)["cells"][env]


@pytest.mark.parametrize("state", ["failed", "succeeded", "running"])
def test_the_cell_shows_the_state_of_the_migration_job_ac_259_6(world, capsys, state):  # AC-259.6
    world.cluster.job = state
    c = cell(status_json(world, capsys, "--context", CTX), "orders")
    assert c.get("migration") == {"job": "orders-migrate", "state": state}, sorted(c)


def test_the_job_is_read_by_name_in_the_instances_namespace_ac_259_6(world, capsys):  # AC-259.6
    status_json(world, capsys, "--context", CTX)
    calls = world.cluster.job_calls()
    assert calls, "the Job is read"
    for c in calls:
        assert c[c.index("--context") + 1] == CTX and c[c.index("-n") + 1] == NS
        assert c[c.index("get"):c.index("get") + 3] == ["get", "job", "orders-migrate"]
        assert c[c.index("-o") + 1] == "json"


@pytest.mark.parametrize("job, context", [("failed", "ctx-bad"), ("garbage", CTX), ("forbidden", CTX)], ids=["unknown-context", "unparsable", "forbidden"])
def test_an_unreadable_cluster_or_answer_is_unknown_and_never_raises_ac_259_6(world, capsys, job, context):  # AC-259.6
    world.cluster.job = job
    assert cell(status_json(world, capsys, "--context", context), "orders").get("migration") == {"job": "orders-migrate", "state": "unknown"}


def test_without_a_context_the_state_is_unknown_and_no_job_is_read_ac_259_6(world, capsys):  # AC-259.6
    assert cell(status_json(world, capsys), "orders").get("migration") == {"job": "orders-migrate", "state": "unknown"}
    assert world.cluster.job_calls() == []


def test_a_missing_job_is_none_not_unknown_ac_259_6(world, capsys):  # AC-259.6  (NotFound is an answer, an unreadable cluster is not)
    world.cluster.job = "none"
    assert cell(status_json(world, capsys, "--context", CTX), "orders").get("migration") == {"job": "orders-migrate", "state": "none"}


def test_a_component_without_migrate_has_no_cell_and_no_call_ac_259_6(world, capsys):  # AC-259.6
    doc = status_json(world, capsys, "--context", CTX)
    assert "migration" not in cell(doc, "api") and "migration" not in cell(doc, "worker")
    assert all("orders-migrate" in " ".join(c) for c in world.cluster.job_calls()) and world.cluster.job_calls(), "only the migrating component is read"


def test_the_text_cell_says_migration_failed_with_the_job_name_ac_259_6(world, capsys):  # AC-259.6
    assert cplat.main(["system", "status", "--repo-dir", str(world.repo), "--context", CTX]) == 0
    assert "  migration failed (orders-migrate)" in capsys.readouterr().out
    world.cluster.job = "succeeded"
    assert cplat.main(["system", "status", "--repo-dir", str(world.repo), "--context", CTX]) == 0
    assert "migration failed" not in capsys.readouterr().out

