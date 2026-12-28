"""Unit tests for headless_stream.Renderer (spec 262, t2)."""
import io
import json

import pytest

import headless_stream
import usage_headless

NOW = 1_800_000_000.0
RATE = {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {
    "five_hour": {"utilization": 0.42, "resetsAt": NOW + 3600}}}}


@pytest.fixture()
def seen(monkeypatch):
    calls = []
    monkeypatch.setattr(usage_headless, "record_event", lambda obj, now=None: calls.append(obj) or True)
    return calls


def render(lines):
    out = io.StringIO()
    r = headless_stream.Renderer(out)
    for ln in lines:
        r.feed(ln if ln.endswith("\n") else ln + "\n")
    return out.getvalue()


def test_stream_renders_the_result_only_and_records_one_reading(seen):
    lines = [json.dumps({"type": "system", "subtype": "init"}), json.dumps({"type": "assistant", "message": {}}),
             json.dumps(RATE), json.dumps({"type": "result", "result": "all done"})]
    assert render(lines) == "all done\n"
    assert seen == [RATE]


def test_plain_text_and_untyped_json_pass_through(seen):
    assert render(["hello", '{"a": 1}', "[1, 2]"]) == 'hello\n{"a": 1}\n[1, 2]\n'
    assert seen == []


def test_malformed_event_line_is_dropped_silently(seen):
    assert render(['{"type": "rate_limit_event", "rate_limit_info": ']) == ""
    assert seen == []


def test_invalid_event_object_writes_nothing(seen):
    assert render([json.dumps({"type": "rate_limit_event", "rate_limit_info": 3})]) == ""


def test_result_without_text_writes_nothing(seen):
    assert render([json.dumps({"type": "result"}), json.dumps({"type": "result", "result": 5})]) == ""


def test_failing_record_never_reaches_the_session(monkeypatch):
    def boom(obj, now=None):
        raise RuntimeError("disk")
    monkeypatch.setattr(usage_headless, "record_event", boom)
    assert render([json.dumps(RATE), json.dumps({"type": "result", "result": "ok"})]) == "ok\n"
