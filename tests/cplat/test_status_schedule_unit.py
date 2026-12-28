"""Unit tests for status._job_of (spec 258): the last finished Job of a scheduled component, from canned kubectl output."""
import json

import pytest

import status

T1, T2, T3 = "2026-12-18T03:00:02Z", "2026-12-19T03:00:04Z", "2026-12-19T04:00:01Z"


def job(start, cond=None, truth="True") -> dict:
    st: dict = {"startTime": start}
    if cond:
        st["conditions"] = [{"type": cond, "status": truth}]
    return {"status": st}


def canned(monkeypatch, out):
    calls = []
    monkeypatch.setattr(status, "sh", lambda cmd: calls.append(cmd) or out)
    return calls


def items(*jobs) -> str:
    return json.dumps({"items": list(jobs)})


def test_newest_succeeded(monkeypatch):
    calls = canned(monkeypatch, items(job(T1, "Failed"), job(T2, "Complete")))
    assert status._job_of("ns", "report", "ctx") == {"last_run": T2, "result": "succeeded"}
    assert calls == [["kubectl", "--context", "ctx", "-n", "ns", "get", "jobs", "-l", "app.kubernetes.io/name=report", "-o", "json"]]


def test_newest_failed(monkeypatch):
    canned(monkeypatch, items(job(T1, "Complete"), job(T2, "Failed")))
    assert status._job_of("ns", "report", "ctx") == {"last_run": T2, "result": "failed"}


def test_running_newest_leaves_older_result(monkeypatch):
    canned(monkeypatch, items(job(T1, "Complete"), job(T3)))
    assert status._job_of("ns", "report", "ctx") == {"last_run": T1, "result": "succeeded"}


@pytest.mark.parametrize("out", [items(), items(job(T3)), items(job(T2, "Complete", "False"))])
def test_none_finished_never_ran(monkeypatch, out):
    canned(monkeypatch, out)
    assert status._job_of("ns", "report", "ctx") == {"last_run": None, "result": "never ran"}


@pytest.mark.parametrize("out", [None, "not json", "[1]", json.dumps({"items": [1]})])
def test_unreadable_is_unknown(monkeypatch, out):
    canned(monkeypatch, out)
    assert status._job_of("ns", "report", "ctx") == {"last_run": None, "result": "unknown"}


def test_no_context_reads_nothing(monkeypatch):
    calls = canned(monkeypatch, items(job(T1, "Complete")))
    assert status._job_of("ns", "report", None) == {"last_run": None, "result": "unknown"}
    assert calls == []
