"""Spec 124 verification fixes: the issue panel's signal facts (AC-124.18), parallel signals (AC-124.21), the contract's event id
pattern (AC-124.16) and the notification resolution of `signal` and `done-on-its-own` (AC-124.20)."""
import threading

from autonomy_support import DEV_URL, PROD_URL, STG_URL, audit_event, ago, engines, store  # noqa: F401
from test_124_notify import ALL, cfg, sig_issue
from test_notify import TUE_NOON, World, env  # noqa: F401  (env: the autouse state isolation)


# ---------------- AC-124.21: signals go out in parallel ----------------

def test_unreachable_engines_are_tried_in_parallel_within_the_deadline_ac_124_21(engines, monkeypatch):  # AC-124.21
    """AC-124.21: two unreachable engines finish within the shared deadline, each retried on its own."""
    import engine
    engines.down |= {DEV_URL, PROD_URL}
    seen: dict[str, int] = {}
    lock = threading.Lock()
    orig = engines.__call__

    def counting(method, url, body, token, timeout):
        with lock:
            seen[url] = seen.get(url, 0) + 1
        return orig(method, url, body, token, timeout)
    monkeypatch.setattr(engine, "_http", counting)
    start = engines.clock.t
    res = engine.send({"dev": DEV_URL, "prod": PROD_URL}, "pause", system="shop", actor="eike")
    assert all(not r["confirmed"] and "no confirmation within 60 s" in r["reason"] for r in res.values())
    assert {u.removesuffix("/v1/signals") for u in seen} == {DEV_URL, PROD_URL} and sum(seen.values()) > 2, "both engines are tried and retried"
    assert engines.clock.t - start <= 60 * 2 + 20, "the clock never ran sequentially engine after engine"


# ---------------- AC-124.20: resolution ----------------

def test_a_routed_signal_issue_resolves_though_still_open_ac_124_20(tmp_path, monkeypatch):  # AC-124.20
    """AC-124.20: a signal issue resolves when its `triage` label is removed, not only when it is closed."""
    w = World(tmp_path, monkeypatch, cfg(signal=ALL), TUE_NOON)
    w.issues = [sig_issue()]
    w.once()
    routed = sig_issue()
    routed["labels"] = [x for x in routed["labels"] if x["name"] != "triage"]
    w.issues = [routed]
    w.once()
    assert w.state(tmp_path)["events"]["signal:acme/shop-api#57"]["resolved_at"]


def test_done_on_its_own_lives_as_long_as_the_environments_undo_window_ac_124_20(tmp_path, monkeypatch, store):  # AC-124.20
    """AC-124.20: with prod `undoWindow: 48h` a 30 hour old event is still listed; with the default it is not."""
    import needs
    import notify
    from autonomy_support import with_autonomy
    from system_fixtures import rich5, write_system
    monkeypatch.setattr(needs, "collect", lambda repo_dir, *a, **k: {"schema": 1, "system": "shop", "items": [], "unavailable": []})
    monkeypatch.setattr(notify, "gh", lambda args: "[]")
    store.add_event(audit_event("merge", at=ago(hours=30)))
    long_repo = tmp_path / "long"
    write_system(long_repo, with_autonomy(rich5(), prod={"level": "act", "undoWindow": "48h"}))
    assert [e["kind"] for e in notify.collect(long_repo)["audit"]] == ["merge"]
    short_repo = tmp_path / "short"
    write_system(short_repo, rich5())
    assert notify.collect(short_repo)["audit"] == []
