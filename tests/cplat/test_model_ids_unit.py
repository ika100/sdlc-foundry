"""Unit tests of the pure `model_ids` helpers (spec 281, task t1)."""
import datetime as dt
from types import SimpleNamespace

import pytest

import model_ids

START = dt.datetime(2026, 10, 19, tzinfo=dt.timezone.utc)
END = dt.datetime(2026, 10, 26, tzinfo=dt.timezone.utc)


@pytest.mark.parametrize("value,family", [
    ("claude-3-5-haiku-20241022", "haiku"), ("claude-opus-4-5", "opus"), ("claude-sonnet-4-5-20250929", "sonnet"),
    ("sonnet", None), ("unknown", None), ("claude-sonet-4", None), (None, None)])
def test_family_of(value, family):
    assert model_ids.family_of(value) == family


def _item(model, role="main", failed=False, share=1.0):
    return (SimpleNamespace(model=model, failed=failed), share, "p", role)


def test_from_items_mixed_and_failed():
    items = [_item("claude-sonnet-4-5"), _item("claude-sonnet-4-5"), _item("claude-sonnet-4-6", failed=True),
             _item("claude-sonnet-4-6", role="main (shared)", share=0.5), _item("unknown", role="svc:coder"),
             _item("claude-haiku-4-5", role="svc:tester"), _item("claude-opus-4-5", role="svc:x", failed=True)]
    assert model_ids.from_items(items) == {
        "coordinator": "claude-sonnet-4-5", "subagents": {"svc:coder": None, "svc:tester": "claude-haiku-4-5", "svc:x": None}}
    assert model_ids.from_items([]) == {"coordinator": None, "subagents": {}}


def _rec(run_id, ended, coordinator, **subs):
    return {"run_id": run_id, "ended_at": ended, "usage": {"model_ids": {"coordinator": coordinator, "subagents": subs}}}


def test_record_ids_over_both_sources():
    rec = {"benchmark": {"model_ids": {"coordinator": "claude-sonnet-4-5", "subagents": {}}},
           "usage": {"model_ids": {"coordinator": "sonnet", "subagents": {"a": "claude-sonnet-4-6", "b": None}}}}
    assert model_ids.record_ids(rec) == {"sonnet": "claude-sonnet-4-6"}
    assert model_ids.record_ids({}) == {}


def test_changes_without_before_id_has_no_event():
    assert model_ids.changes([_rec("a", "2026-10-21T10:00:00Z", "claude-sonnet-4-6")], START, END) == []


def test_changes_a_change_and_a_second_mid_week_change():
    recs = [_rec("a", "2026-10-14T10:00:00Z", "claude-sonnet-4-5"), _rec("b", "2026-10-21T10:00:00Z", "claude-sonnet-4-6"),
            _rec("c", "2026-10-23T10:00:00Z", "claude-sonnet-4-7")]
    assert model_ids.changes(recs, START, END) == [
        {"family": "sonnet", "old": "claude-sonnet-4-5", "new": "claude-sonnet-4-6", "date": "2026-10-21", "run_id": "b"}]
