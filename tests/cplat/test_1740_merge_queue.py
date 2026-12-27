"""#1740: merges that wait for the merge lock get it in the order they started to wait; a dead waiter never blocks the queue."""
import json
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
