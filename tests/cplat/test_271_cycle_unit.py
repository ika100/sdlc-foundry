"""Spec 271, task t4: the watchdog wired into the dispatcher cycle (needs file, notify pass, digest)."""
from __future__ import annotations

import datetime as dt
import time

import pytest

import dispatch_notify as dn
import dispatch_state as ds
import notify

SLUG = "o/n"


def _item(kind, name="x"):
    return {"id": f"{kind}:{SLUG}:{name}", "kind": kind, "stage": "Build", "since": "2026-12-21T09:00:00Z",
            "object": {"type": "dispatch", "repo": SLUG}, "reason": f"{kind}: {name}", "command": "cplat dispatch status",
            "cwd_repo": SLUG}


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    now = dt.datetime(2026, 12, 21, 12, 0)
    monkeypatch.setattr(ds, "now", lambda: now)
    monkeypatch.setattr(notify, "now", lambda: now)
    yield tmp_path
    monkeypatch.undo()
    time.tzset()


def test_write_needs_keeps_the_watchdog_items_when_none_are_given(home):
    dn.write_needs(SLUG, [], watchdog=[_item("idle"), _item("slow", "u1")])
    ids = lambda: sorted(i["id"] for i in dn.ds.read_json(ds.needs_path(SLUG))["items"])  # noqa: E731
    dn.write_needs(SLUG, [])                                  # a call from dispatch_units: leaves them alone
    assert ids() == [f"idle:{SLUG}:x", f"slow:{SLUG}:u1"]


def test_write_needs_replaces_the_watchdog_items_with_a_list(home):
    dn.write_needs(SLUG, [], watchdog=[_item("idle"), _item("slow", "u1")])
    dn.write_needs(SLUG, [], watchdog=[_item("slow", "u1")])
    assert [i["id"] for i in ds.read_json(ds.needs_path(SLUG))["items"]] == [f"slow:{SLUG}:u1"]
    dn.write_needs(SLUG, [], watchdog=[])
    assert not (ds.read_json(ds.needs_path(SLUG)) or {}).get("items")


def test_the_dispatcher_notifies_the_new_kinds_in_every_repo(home):
    assert {"idle", "slow", "reminder"} <= set(dn.KINDS) and {"idle", "slow", "reminder"} <= set(dn.SYSTEM_KINDS)


def test_the_digest_shows_the_watchdog_section_after_queue(home):
    ds.update(SLUG, lambda st: st.update(
        last_cycle={"queue": [{"item": "spec-1", "kind": "ship", "mode": "single"}], "held": []},
        watchdog={"idle": {}, "slow": {}, "reminders": {}, "spans": [],
                  "log": [{"kind": "slow", "item": "u1", "start": "2026-12-21T08:00:00", "end": "2026-12-21T10:00:00"}]}))
    body, _ = dn.digest_text(SLUG, None)
    lines = (body or "").splitlines()
    assert lines.index("Watchdog:") > lines.index("Queue:")
    assert "- slow u1: 2026-12-21 08:00 to 2026-12-21 10:00 (2.0 h)" in lines
