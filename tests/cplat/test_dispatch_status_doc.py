"""Module-level tests of `dispatch_view.status_doc` (spec 272, t4): the added keys with and without a cycle record, the needs merge,
and that a read-only document writes no file."""
import datetime as dt
import json
import subprocess

import pytest
import yaml

import dispatch_hold
import dispatch_policy
import dispatch_state as ds
import dispatch_view as dv
import runs

SLUG = "acme/shop-api"
NOW = dt.datetime(2026, 11, 10, 12, 0, 0)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(ds, "now", lambda: NOW)
    monkeypatch.setattr(runs, "_safe_buffer", lambda: [])
    return tmp_path


def _policy(tmp_path, **raw):
    (tmp_path / ".platform").mkdir(exist_ok=True)
    (tmp_path / ".platform" / "dispatch.yml").write_text(yaml.safe_dump(raw))
    return dispatch_policy.load(tmp_path)


def _unit(key, slot=1, **fields):
    wt = ds.worktree_path(SLUG, key)
    wt.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(wt)], check=True)
    unit = {"unit": f"{key}.1", "item": ds.item_of(key), "key": key, "kind": "fix", "mode": "single", "branch": f"fix/{key}",
            "worktree": str(wt), "slot": slot, "pid": 4242, "log": "/tmp/none.log", "status": "running", "pr": None,
            "started_at": "2026-11-10T09:05:00", **fields}
    ds.write_unit(wt, unit)
    return unit


def _record(**cycle):
    ds.update(SLUG, lambda st: st.update(last_cycle={"at": "2026-11-10T11:59:00", "queue": [], "held": [], **cycle}))


def _files(root):
    return {str(p.relative_to(root)): (p.stat().st_mtime_ns, p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def test_without_a_record_the_new_keys_are_empty(home):
    doc = dv.status_doc(home, SLUG, _policy(home, slots=2))
    assert doc["schema"] == 1 and doc["last_cycle"] is None
    assert doc["starts"] == {"allowed": True, "why_not": None, "text": None}
    assert doc["waiting"] == [] and doc["needs_you"] == [] and doc["today"] == {"delivered": 0, "escalated": 0}
    assert doc["idle"]["free"] == 2 and doc["idle"]["total"] == 2 and doc["idle"]["reason"] == "nothing-ready"


def test_idle_is_null_without_a_free_slot(home):
    _unit("issue-1")
    assert dv.status_doc(home, SLUG, _policy(home, slots=1))["idle"] is None


def test_the_record_gives_waiting_unit_facts_and_today(home):
    _unit("issue-1")
    _record(waiting=[{"item": "#4", "key": "issue-4", "kind": "fix", "title": "Four", "mode": "single",
                      "waits_for": {"group": "slots", "reason": "no-free-slot", "text": "no free slot"}}],
            titles={"#1": "One"})
    ds.update(SLUG, lambda st: st["history"].extend([
        {"unit": "issue-9.1", "item": "#9", "outcome": "done", "ended_at": "2026-11-10T08:00:00"},
        {"unit": "issue-8.1", "item": "#8", "outcome": "done", "ended_at": "2026-11-09T08:00:00"}]))
    doc = dv.status_doc(home, SLUG, _policy(home, slots=1))
    assert doc["waiting"][0]["position"] == 1 and doc["waiting"][0]["waits_for"]["reason"] == "no-free-slot"
    u = doc["slots"]["units"][0]
    assert (u["title"], u["tasks"], u["quiet_minutes"], u["wait"]) == ("One", None, None, None)
    assert doc["today"] == {"delivered": 1, "escalated": 0} and doc["last_cycle"] == "2026-11-10T11:59:00"


def test_a_unit_title_wins_over_the_recorded_one(home):
    _unit("issue-1", title="Own title")
    _record(titles={"#1": "Recorded"})
    assert dv.status_doc(home, SLUG, _policy(home, slots=1))["slots"]["units"][0]["title"] == "Own title"


def test_needs_merge_replaces_fresh_kinds_and_removes_duplicates(home):
    _record(needs=[{"item": "spec-009", "kind": "approve", "since": "2026-11-10T08:30:00", "reason": "draft", "command": "c1"},
                   {"item": "-", "kind": "budget", "since": "2026-11-09T01:00:00", "reason": "old budget", "command": "c2"},
                   {"item": "#1", "kind": "hold", "since": "2026-11-09T02:00:00", "reason": "old hold", "command": "c3"}],
            held=[{"item": "#7", "reason": "needs-decision", "detail": "which db"},
                  {"item": "spec-009", "reason": "needs-approval", "detail": "draft"},
                  {"item": "#3", "reason": "stuck", "detail": "looped"}])
    ds.write_json(ds.needs_path(SLUG), {"items": [{"id": "budget:x", "kind": "budget", "since": "2026-11-10T07:00:00",
                                                    "reason": "new budget", "command": "raise it",
                                                    "object": {"issue": None, "spec": None}}]})
    ds.set_caller_hold(SLUG, "issue-1", "vendor fix", None)
    doc = dv.status_doc(home, SLUG, _policy(home, slots=2))
    rows = {(n["item"], n["kind"]): n for n in doc["needs_you"]}
    assert set(rows) == {("spec-009", "approve"), ("-", "budget"), ("#1", "hold"), ("#7", "answer"), ("#3", "stuck")}
    assert rows[("-", "budget")]["reason"] == "new budget" and rows[("#1", "hold")]["reason"] == "vendor fix"
    assert rows[("#7", "answer")]["command"] == 'cplat dispatch answer #7 --answer "<text>"'
    assert rows[("#3", "stuck")]["command"] == "cplat dispatch resume #3"
    assert rows[("#7", "answer")]["since"] == "2026-11-10T11:59:00"
    assert [n["since"] for n in doc["needs_you"]] == sorted(n["since"] for n in doc["needs_you"])
    assert dispatch_hold.items(SLUG)


def test_a_read_only_document_writes_no_file(home):
    _unit("issue-1")
    _record(waiting=[], needs=[])
    policy = _policy(home, slots=2, budget={"usd_per_day": 5})
    root = ds.base(SLUG).parent
    before = _files(root)
    dv.status_doc(home, SLUG, policy, readonly=True)
    assert _files(root) == before
    json.dumps(dv.status_doc(home, SLUG, policy, readonly=True))
