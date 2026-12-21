"""Spec 259 (AC-259.6) unit tests of the waits' migration check: `envwait.judge` and `ship.argo_health` end red on a failed
`-migrate` hook of the current revision (also while Argo CD retries), ignore an older one, and behave as before without a hook;
a prod promotion PR names a component's migrate command only when it has one. `run`, the clock and `gitops.open_pr` are faked."""
import json
import subprocess

import pytest
import yaml

import envwait
import ship
from test_commands_114 import APP, commit, promote_repo, run, sysdoc  # noqa: F401  (promote_repo is a fixture)

CTX = "ctx-x"
NS = "shop-dev"
LINE = f"migration orders-migrate failed: BackoffLimitExceeded; read its log: kubectl --context {CTX} -n {NS} logs job/orders-migrate"


def status(phase="Running", hook="Failed", op_rev="abc1234", with_hook=True) -> dict:
    res = [{"kind": "Job", "name": "orders-migrate", "namespace": NS, "hookPhase": hook, "message": "BackoffLimitExceeded"}] if with_hook else []
    return {"sync": {"status": "Synced", "revision": "abc1234"}, "health": {"status": "Healthy"}, "summary": {"images": ["ghcr.io/acme/orders:1.2.3"]},
            "operationState": {"phase": phase, "syncResult": {"revision": op_rev, "resources": res}}}


def judged(st):
    target = envwait.Target(app="shop-orders-dev", tag="1.2.3", component=True, name="orders", env="dev")
    return envwait.judge(target, st, "abc1234", lambda rev: True, CTX)


def argo(monkeypatch, st):
    t = {"now": 0.0}
    monkeypatch.setattr(ship, "now", lambda: t["now"])
    monkeypatch.setattr(ship, "sleep", lambda s: t.__setitem__("now", t["now"] + s))
    monkeypatch.setattr(ship, "run", lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 0, json.dumps({"status": st}) if "application" in cmd and "get" in cmd else "", ""))
    return ship.argo_health(CTX, "shop-orders-dev", 40, 20, images={"1.2.3"})


@pytest.mark.parametrize("phase", ["Running", "Failed"])
def test_a_failed_hook_of_the_current_revision_is_red_in_judge(phase):
    assert judged(status(phase=phase)) == ("red", judged(status(phase=phase))[1], LINE)


def test_a_failed_hook_of_the_current_revision_ends_argo_health(monkeypatch):
    assert argo(monkeypatch, status()) == LINE


def test_an_older_revision_is_ignored(monkeypatch):
    assert "migration" not in judged(status(op_rev="old9999"))[2]
    assert argo(monkeypatch, status(op_rev="old9999")) == "Synced/Healthy"


def test_without_a_hook_the_results_are_as_before(monkeypatch):
    assert judged(status(phase="Succeeded", with_hook=False))[0] == "reached"
    assert argo(monkeypatch, status(phase="Succeeded", with_hook=False)) == "Synced/Healthy"


def _promote(promote_repo, monkeypatch, migrate):
    import gitops
    doc = sysdoc(promote_repo)
    if migrate:
        doc["components"]["api"]["uses"] = ["orders-db"]
        doc["components"]["api"]["migrate"] = ["alembic", "upgrade", "head"]
        doc["resources"] = {"orders-db": {"type": "database"}}
    (promote_repo / APP / "system.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    commit(promote_repo)
    seen = []
    monkeypatch.setattr(gitops, "open_pr", lambda repo, branch, title, body: seen.append(body) or "https://github.com/acme/shop-gitops/pull/4")
    assert run("instance", "promote", "api", "--to", "prod", "--version", "api=v1.3.0", "--no-verify", "--pr", "--repo-dir", promote_repo) == 0
    return seen[0]


def test_the_promotion_body_names_the_command_only_with_migrate(promote_repo, monkeypatch):
    assert "(migration)" in _promote(promote_repo, monkeypatch, True)


def test_the_promotion_body_without_migrate_has_no_migration_line(promote_repo, monkeypatch):
    assert "(migration)" not in _promote(promote_repo, monkeypatch, False)
