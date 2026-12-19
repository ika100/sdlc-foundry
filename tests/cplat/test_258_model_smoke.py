"""Spec 258 acceptance tests, the cplat side of a scheduled component: the model (the inputs of AC-258.4 and AC-258.5) and the smoke skip
(AC-258.5) in `cplat instance verify`, the ship deploy step, the system ship and the staging step.

Contract: design.md, sections "cplat model", "Smoke skip". The smoke seams are the ones the existing smoke tests use (`smoke._slug`,
`smoke._app_dirs`, `smoke._read`); nothing touches the network or a cluster. A test names its criterion in a `# AC-258.n` comment."""
import json

import pytest
import yaml

import cplat
import smoke
from support258 import CRON, LINE, built, doc_with_job, need
from system_fixtures import write_system


# ---------------- the model ----------------

def test_a_component_with_a_schedule_is_scheduled_and_has_no_url_ac_258_5():  # AC-258.5
    m = built()
    no_url_reason = need(m, "no_url_reason")
    assert no_url_reason("report") == "scheduled"
    assert no_url_reason("api") is None


def test_the_component_carries_its_schedule_ac_258_4():  # AC-258.4
    m = built()
    assert need(m.find_component("acme/report", "report"), "schedule") == CRON
    assert need(m.find_component("acme/api", "api"), "schedule") is None


def test_an_instance_carries_the_effective_schedule_and_suspend_ac_258_4():  # AC-258.4
    m = built(doc_with_job(staging={"schedule": "0 * * * *"}, prod={"suspend": True}))
    got = {env: (need(m.instance("report", env), "schedule"), need(m.instance("report", env), "suspended")) for env in ("dev", "staging", "prod")}
    assert got == {"dev": (CRON, False), "staging": ("0 * * * *", False), "prod": (CRON, True)}


def test_an_instance_of_a_component_without_a_schedule_has_none_ac_258_4():  # AC-258.4
    m = built()
    inst = m.instance("api", "dev")
    assert (need(inst, "schedule"), need(inst, "suspended")) == (None, False)


def test_the_model_ignores_a_malformed_schedule_the_renderer_is_the_validator_ac_258_4():  # AC-258.4
    doc = doc_with_job(prod={"suspend": "yes"})
    doc["components"]["report"]["schedule"] = 5
    m = built(doc)
    assert need(m, "no_url_reason")("report") is None
    assert need(m.instance("report", "prod"), "suspended") is False


def test_the_models_json_does_not_change_ac_258_8():  # AC-258.8  (guard: the new fields live on the dataclasses only)
    text = json.dumps(built().to_dict())
    assert "schedule" not in text and "suspend" not in text and "command" not in text


# ---------------- the smoke skip line and result ----------------

def test_the_skip_line_names_the_component_and_the_reason_ac_258_5():  # AC-258.5
    assert smoke.skip_line("report", "scheduled") == LINE


def test_is_skip_recognises_only_the_skip_line_ac_258_5():  # AC-258.5
    assert smoke.is_skip(LINE) is True
    assert smoke.is_skip("shop-api has no dev URL (not exposed in dev)") is False
    assert smoke.is_skip(None) is False and smoke.is_skip("") is False


def test_a_skipped_result_is_a_not_run_result_with_the_line_ac_258_5():  # AC-258.5
    res = smoke.skipped("dev", LINE, ["AC-1.1"])
    assert (res.env, res.outcome, res.reason, res.skip) == ("dev", "not-run", LINE, True)
    assert res.ok is False
    assert res.lines() == [LINE]
    assert res.row() == "skipped (no URL)"
    sec = res.section()
    assert sec["outcome"] == "not-run" and sec["reason"] == LINE


def test_an_ordinary_not_run_is_not_a_skip_ac_258_5():  # AC-258.5
    res = smoke.not_run("dev", "no URL", [])
    assert need(res, "skip") is False and res.lines()[0] == "smoke not run: no URL"


# ---------------- the seams of the smoke callers ----------------

@pytest.fixture()
def linked(tmp_path, monkeypatch):
    """A gitops-app whose system has the scheduled component `report`, linked as the component's repo `acme/report`."""
    write_system(tmp_path, doc_with_job())
    monkeypatch.setattr(smoke, "_slug", lambda repo: "acme/report")
    monkeypatch.setattr(smoke, "_app_dirs", lambda slug, repo, **kw: (["shop"], ""))
    monkeypatch.setattr(smoke, "_read", lambda slug, path, repo: yaml.safe_load((tmp_path / path).read_text()) if (tmp_path / path).is_file() else None)
    return tmp_path


def test_dev_url_of_a_scheduled_component_is_the_skip_line_ac_258_5(linked):  # AC-258.5
    assert smoke.dev_url(linked, ["acme/shop-gitops"], "report") == (None, LINE)
    assert smoke.dev_url(linked, ["acme/shop-gitops"], "report", env="staging") == (None, LINE)


def test_instance_verify_prints_the_line_records_nothing_and_exits_0_ac_258_5(linked, monkeypatch, capsys):  # AC-258.5
    import ship
    monkeypatch.setattr(ship, "gitops_apps", lambda repo: ["acme/shop-gitops"])
    monkeypatch.setattr(ship, "service_name", lambda repo: "report")
    monkeypatch.setattr(smoke, "env_context_for", lambda *a, **kw: None)
    monkeypatch.setattr(smoke, "record", lambda *a, **kw: pytest.fail("a skipped smoke is no evidence: nothing is recorded"))
    monkeypatch.setattr(smoke, "follow_staging", lambda *a, **kw: pytest.fail("a skip follows no staging promotion"))
    monkeypatch.setattr(smoke, "run_smoke", lambda *a, **kw: pytest.fail("a scheduled component has nothing to run against"))
    assert smoke.main(["run", "--repo", str(linked)]) == 0
    assert LINE in capsys.readouterr().out.splitlines()


def test_instance_verify_json_says_not_run_with_the_line_ac_258_5(linked, monkeypatch, capsys):  # AC-258.5
    import ship
    monkeypatch.setattr(ship, "gitops_apps", lambda repo: ["acme/shop-gitops"])
    monkeypatch.setattr(ship, "service_name", lambda repo: "report")
    monkeypatch.setattr(smoke, "env_context_for", lambda *a, **kw: None)
    monkeypatch.setattr(smoke, "record", lambda *a, **kw: pytest.fail("nothing is recorded"))
    assert smoke.main(["run", "--repo", str(linked), "--json"]) == 0
    sec = json.loads(capsys.readouterr().out)["smoke"]
    assert sec["outcome"] == "not-run" and sec["reason"] == LINE


def test_the_ship_smoke_step_adds_the_line_and_finishes_as_not_run_ac_258_5(linked, monkeypatch):  # AC-258.5
    import ship
    monkeypatch.setattr(smoke, "dev_url", lambda repo, apps, svc, **kw: (None, LINE))
    monkeypatch.setattr(ship, "_smoke_spec", lambda repo, st: None)
    seen = {}

    def finish(repo, st, result, lines, *a, **kw):
        seen.update(result=result, lines=list(lines))
        return True, [*lines, "Smoke (dev): finished"]

    monkeypatch.setattr(ship, "_smoke_finish", finish)
    ok, lines = ship._smoke_step(linked, {"spec": "258-x"}, ["acme/shop-gitops"], "report", ["Argo CD: Synced/Healthy"], None)
    assert ok is True
    assert seen["result"].outcome == "not-run" and seen["result"].reason == LINE and need(seen["result"], "skip")
    assert LINE in seen["lines"], "the bare line is in the run's lines, as the design's example shows"
    assert "Argo CD: Synced/Healthy" in lines, "the run continues with what it had"


def test_the_system_ship_smoke_asks_for_no_url_and_no_digest_ac_258_5(linked, monkeypatch):  # AC-258.5
    import appship_joint
    import cluster
    monkeypatch.setattr(cluster, "running_digest", lambda *a, **kw: pytest.fail("no digest lookup for a scheduled component"))
    monkeypatch.setattr(smoke, "run_smoke", lambda *a, **kw: pytest.fail("no smoke run for a scheduled component"))
    monkeypatch.setattr(smoke, "record", lambda *a, **kw: pytest.fail("nothing is recorded"))
    m = built()
    res = appship_joint._smoke(linked, {"context": "ctx"}, "rid", {"component": "report", "pinned": "1.0.0"}, m, "dev")
    assert need(res, "skip") is True and res.outcome == "not-run" and res.reason == LINE


def test_the_staging_smoke_step_skips_with_the_line_and_goes_on_ac_258_5(linked, monkeypatch):  # AC-258.5
    import ship
    import staging_deploy
    monkeypatch.setattr(smoke, "dev_url", lambda repo, apps, svc, **kw: (None, LINE))
    monkeypatch.setattr(smoke, "run_smoke", lambda *a, **kw: pytest.fail("no smoke run for a scheduled component"))
    monkeypatch.setattr(ship, "_smoke_spec", lambda repo, st: None)
    monkeypatch.setattr(ship, "save_state", lambda repo, st: None)
    monkeypatch.setattr(ship, "service_slug", lambda repo: "acme/report")
    monkeypatch.setattr(staging_deploy, "_record", lambda *a, **kw: None)
    st = {"spec": "258-x", "staging": {"tag": "1.0.0", "app": "acme/shop-gitops", "previous": None, "pr": "https://example.test/pr/1"}}
    ok, lines = staging_deploy._smoke(linked, st, "report", [], None)
    assert ok is True
    assert LINE in lines
    assert not any("no staging URL" in ln for ln in lines)
    assert st["staging"]["smoke"]["outcome"] == "not-run"


def test_cplat_routes_instance_verify_to_the_same_main_ac_258_5(linked, monkeypatch, capsys):  # AC-258.5
    import ship
    monkeypatch.setattr(ship, "gitops_apps", lambda repo: ["acme/shop-gitops"])
    monkeypatch.setattr(ship, "service_name", lambda repo: "report")
    monkeypatch.setattr(smoke, "env_context_for", lambda *a, **kw: None)
    monkeypatch.setattr(smoke, "record", lambda *a, **kw: pytest.fail("nothing is recorded"))
    try:
        code = cplat.main(["instance", "verify", "--repo", str(linked)])
    except SystemExit as e:
        code = e.code
    assert code == 0
    assert LINE in capsys.readouterr().out
