"""#1740: merges that wait for the merge lock get it in the order they started to wait; a dead waiter never blocks the queue."""
import json
import os
import threading
import time

import pytest

import merge_lock
import release_hold
from dispatch_world import world  # noqa: F401  (fixture)
from waiting import wait_for

SLUG = "acme/shop-api"


@pytest.fixture(autouse=True)
def quick_sleep(monkeypatch):
    monkeypatch.setattr(merge_lock, "sleep", lambda s: wait_for(lambda: True))   # the polls spin; the order is what is tested


def _waiter(name, order, release_event):
    def run():
        with merge_lock.held(SLUG, name, 30, 0.01):
            order.append(name)
            release_event.wait(5)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def _queued(n):
    return lambda: len(list(merge_lock.queue_dir(SLUG).glob("*.json"))) >= n


def _until(cond, what):
    wait_for(cond, what=what)


def test_waiters_get_the_lock_in_the_order_they_started(world):  # noqa: F811
    order: list[str] = []
    gate = threading.Event()
    with merge_lock.held(SLUG, "holder", 30, 0.01):
        threads = []
        for i, name in enumerate("ABC", start=2):
            threads.append(_waiter(name, order, gate))
            _until(_queued(i), f"{name} queued")
    gate.set()
    for t in threads:
        t.join(10)
    assert order == ["A", "B", "C"]
    assert not list(merge_lock.queue_dir(SLUG).glob("*.json"))


def test_a_waiter_whose_process_is_gone_is_dropped(world, monkeypatch):  # noqa: F811
    order: list[str] = []
    gate = threading.Event()
    gate.set()
    qd = merge_lock.queue_dir(SLUG)
    with merge_lock.held(SLUG, "holder", 30, 0.01):
        qd.mkdir(parents=True, exist_ok=True)
        (qd / f"{time.time_ns() + 1:020d}-999999-0.json").write_text(json.dumps({"pid": 999999}))   # A: started first, then died
        monkeypatch.setattr(release_hold, "alive", lambda pid: pid != 999999)
        threads = []
        for i, name in enumerate("BC", start=3):
            threads.append(_waiter(name, order, gate))
            _until(_queued(i), f"{name} queued")
    for t in threads:
        t.join(10)
    assert order == ["B", "C"]


def _entry_ahead_of(slug, pid):
    qd = merge_lock.queue_dir(slug)
    qd.mkdir(parents=True, exist_ok=True)
    entry = qd / f"{1:020d}-{pid}-1.json"
    entry.write_text(json.dumps({"pid": pid}))
    return entry


def test_the_release_that_holds_main_goes_before_merges_waiting_for_its_hold(world):  # noqa: F811
    """A merge that waits for the release hold keeps its place; the release must not queue behind it, or both wait forever."""
    entry = _entry_ahead_of(SLUG, os.getppid())
    merge_lock.set_release_hold(SLUG, "6.2.0", 30, 0.01)
    order: list[str] = []
    gate = threading.Event()
    gate.set()
    _waiter("release", order, gate).join(10)
    assert order == ["release"]
    assert entry.exists()       # the waiting merge still has its place
    assert release_hold.release(SLUG)


def test_a_merge_waits_its_turn_when_another_process_holds_main(world, monkeypatch):  # noqa: F811
    """Only the release itself skips the queue: the hold of another process gives nobody else a place."""
    entry = _entry_ahead_of(SLUG, os.getppid())
    monkeypatch.setattr(release_hold, "read", lambda slug: release_hold.Hold(slug, "6.2.0", "2026-12-27T10:00:00", os.getppid()))
    order: list[str] = []
    gate = threading.Event()
    gate.set()
    t = _waiter("merge", order, gate)
    t.join(0.3)
    assert t.is_alive() and order == []
    monkeypatch.undo()
    entry.unlink()
    t.join(10)
    assert order == ["merge"]


def test_a_ticket_is_written_whole_before_it_is_visible(world):  # noqa: F811
    """#1818: a placer that read an empty ticket took it for a dead waiter's and deleted it, so that waiter lost its place."""
    ticket = merge_lock._enter_queue(SLUG)
    assert json.loads(ticket.read_text()) == {"pid": os.getpid()}
    assert [p.name for p in merge_lock.queue_dir(SLUG).iterdir()] == [ticket.name]
