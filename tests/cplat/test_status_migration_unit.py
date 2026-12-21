"""Unit tests for status._migration_of and the migration text cell (spec 259), from canned kubectl output."""
import json

import pytest

import status


def canned(monkeypatch, out):
    calls = []
    monkeypatch.setattr(status, "sh", lambda cmd: calls.append(cmd) or out)
    return calls


def job_json(*conds) -> str:
    return json.dumps({"status": {"conditions": [{"type": t, "status": s} for t, s in conds]}})


@pytest.mark.parametrize("out, state", [
    (job_json(("Failed", "True")), "failed"),
    (job_json(("Complete", "True")), "succeeded"),
    (job_json(("Failed", "False")), "running"),
    (json.dumps({"status": {}}), "running"),
    ("", "none"),
    (None, "unknown"),
    ("not json", "unknown"),
    ("[]", "unknown"),
])
def test_state_from_the_job(monkeypatch, out, state):
    canned(monkeypatch, out)
    assert status._migration_of("ns", "orders-migrate", "ctx") == {"job": "orders-migrate", "state": state}


def test_reads_the_job_by_name_in_the_namespace(monkeypatch):
    calls = canned(monkeypatch, job_json())
    status._migration_of("ns", "orders-migrate", "ctx")
    assert calls[0][:9] == ["kubectl", "--context", "ctx", "-n", "ns", "get", "job", "orders-migrate", "-o"]


def test_no_context_is_unknown_and_reads_nothing(monkeypatch):
    calls = canned(monkeypatch, job_json(("Failed", "True")))
    assert status._migration_of("ns", "orders-migrate", None) == {"job": "orders-migrate", "state": "unknown"}
    assert calls == []


def cell(**extra) -> dict:
    return {"tag": "1.2.3", "ci": "ok", "argo": "Synced/Healthy", "state": "healthy", "pin_pr": None, **extra}


@pytest.mark.parametrize("state, shown", [("failed", True), ("succeeded", False), ("running", False), ("none", False), ("unknown", False)])
def test_text_cell_names_the_job_only_when_failed(state, shown):
    text = status._cell(cell(migration={"job": "orders-migrate", "state": state}))
    assert ("  migration failed (orders-migrate)" in text) is shown


def test_worker_row_with_scale_shows_replicas_as_today():
    text = status._cell(cell(scale={"replicas": 2, "min": 1, "max": 4}))
    assert text.endswith("  replicas 2 (1–4)") and "migration" not in text


def test_output_unchanged_without_migrate():
    assert status._cell(cell()) == "healthy 1.2.3 ci ok argo Synced/Healthy"
