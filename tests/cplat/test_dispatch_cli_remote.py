"""The verbs claim, build-claim, report-claim and land-claim of `cplat dispatch` (spec 265, t17): argument handling and routing.

The round trip through all of them is the acceptance test `test_265_remote_flow.py`.
"""
from __future__ import annotations

import json

import dispatch
import dispatch_build_claim
import dispatch_claim
import dispatch_remote
import dispatch_report_claim
import dispatch_state as ds
import pytest
import unattended


@pytest.fixture
def routed(monkeypatch, tmp_path):
    calls: dict[str, tuple] = {}
    monkeypatch.setattr(unattended, "start_missing", lambda: [])
    monkeypatch.setattr(dispatch.dispatch_policy, "load", lambda *a, **k: object())
    monkeypatch.setattr(dispatch_claim, "claim", lambda repo, lease, admit: calls.setdefault("claim", (lease, admit)) and {"schema": 1, "claim": None, "reason": "x"})
    monkeypatch.setattr(dispatch_build_claim, "build", lambda *a: calls.setdefault("build", a) and 0)
    monkeypatch.setattr(dispatch_report_claim, "report", lambda repo, f: calls.setdefault("report", (str(f),)) and 3)
    monkeypatch.setattr(dispatch_remote, "land", lambda repo, slug, cid: calls.setdefault("land", (cid,)) and 0)
    monkeypatch.setattr(ds, "slug_of", lambda repo: "slug")
    return calls


def test_claim_defaults_to_six_hours_and_prints_the_document(routed, capsys):
    assert dispatch.main(["claim", "--admit", "cmd"]) == 0
    assert routed["claim"] == (360, "cmd")
    assert json.loads(capsys.readouterr().out)["claim"] is None


@pytest.mark.parametrize("lease", ["29", "1441", "abc", "0"])
def test_claim_refuses_a_lease_out_of_range(routed, capsys, lease):
    assert dispatch.main(["claim", "--lease", lease]) == 2
    assert f"ERROR: lease {lease} is not allowed (allowed: 30..1440 minutes)" in capsys.readouterr().err
    assert "claim" not in routed


def test_claim_names_a_missing_credential_before_anything_else(routed, monkeypatch):
    monkeypatch.setattr(unattended, "start_missing", lambda: [("GH_TOKEN", "not set")])
    with pytest.raises(dispatch.PlatformError, match="missing credential: GH_TOKEN"):
        dispatch.main(["claim"])


def test_build_claim_passes_its_options_and_needs_no_repo(routed):
    assert dispatch.main(["build-claim", "c.json", "--out", "o.json", "--workdir", "w", "--keep"]) == 0
    assert routed["build"] == ("c.json", "o.json", "w", True)


def test_report_claim_returns_the_code_of_the_module(routed):
    assert dispatch.main(["report-claim", "o.json"]) == 3
    assert routed["report"] == ("o.json",)


def test_land_claim_is_hidden_but_runs(routed, capsys):
    assert dispatch.main(["land-claim", "issue-1.1-abcdef12"]) == 0
    assert routed["land"] == ("issue-1.1-abcdef12",)
    dispatch.main(["-h"])


@pytest.mark.parametrize("verb", ["plan", "status"])
def test_plan_and_status_expire_leases_first(routed, monkeypatch, verb):
    order: list[str] = []
    monkeypatch.setattr(dispatch_remote, "expire", lambda repo, slug: order.append("expire"))
    monkeypatch.setattr(dispatch.dispatch_cycle, "evaluate", lambda *a, **k: order.append("view") or {})
    monkeypatch.setattr(dispatch.dispatch_view, "status_doc", lambda *a: order.append("view") or {})
    monkeypatch.setattr(dispatch.dispatch_view, "render_plan", lambda doc: "")
    monkeypatch.setattr(dispatch.dispatch_view, "render_status", lambda doc: "")
    assert dispatch.main([verb]) == 0
    assert order == ["expire", "view"]
