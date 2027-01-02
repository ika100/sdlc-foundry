"""Unit tests of the notify events idle, slow, reminder and deferred quiet-hour kinds (spec 271, task t1)."""
import datetime as dt

import pytest

import notify
import notify_config

KINDS = ("idle", "slow", "reminder")


def _item(kind="reminder", key="r1", repo="acme/shop-api", command="cplat run resume 7"):
    return {"id": key, "kind": kind, "stage": "Build", "since": "2026-12-21T10:00:00Z", "reason": "Run 7 waits",
            "detail": "No progress for 2 h", "command": command, "object": {"type": "run", "repo": repo, "run_id": "7"},
            "cwd_repo": "acme/other", "consequence": None, "way_back": None}


@pytest.fixture()
def clock(monkeypatch):
    state = {"t": dt.datetime(2026, 12, 21, 12, 0)}
    monkeypatch.setattr(notify, "now", lambda: state["t"])
    return state


@pytest.fixture()
def sent(monkeypatch, clock):
    log = []
    monkeypatch.setattr(notify, "desktop_send", lambda title, text: log.append(("desktop", title, text)) or "ref")
    monkeypatch.setattr(notify, "gh", lambda args: "https://github.test/acme/shop-api/issues/9\n")
    return log


def _cfg(tmp_path, text=None):
    if text is None:
        return notify_config.load(tmp_path / "none.yaml")
    p = tmp_path / "notify.yaml"
    p.write_text(text)
    return notify_config.load(p)


def test_the_preset_sends_idle_and_slow_to_desktop_and_github_and_a_reminder_to_the_desktop_only(tmp_path):  # AC-271.13
    cfg = _cfg(tmp_path)
    for e in ("idle", "slow"):
        assert cfg.events[e] == {"github": "instant", "slack": "off", "email": "off", "desktop": "instant"}, e
    assert cfg.events["reminder"] == {"github": "off", "slack": "off", "email": "off", "desktop": "instant"}


def test_a_platform_escalation_and_its_reminder_stay_desktop_only(tmp_path):  # AC-271.13
    cfg = _cfg(tmp_path)
    assert notify_config.cells_for(cfg, "escalation", "platform")["github"] == "off"
    assert notify_config.cells_for(cfg, "reminder", "platform")["github"] == "off"


def test_events_of_maps_the_item_fields():
    doc = {"needs": {"items": [_item(), _item("idle", "i1", command=None)]}}
    ev = notify.events_of(doc, KINDS)
    assert ev["r1"]["title"] == "Run 7 waits" and ev["r1"]["text"] == "No progress for 2 h\ncplat run resume 7"
    assert ev["r1"]["repo"] == "acme/shop-api" and ev["r1"]["event"] == "reminder"
    assert ev["i1"]["text"] == "No progress for 2 h" and ev["i1"]["event"] == "idle"
    no_repo = _item(key="x")
    no_repo["object"] = {}
    assert notify.events_of({"needs": {"items": [no_repo]}}, KINDS)["x"]["repo"] == "acme/other"


def test_a_deferred_event_in_quiet_hours_is_sent_after_the_window_and_others_stay_held(tmp_path, sent, clock):
    cfg = _cfg(tmp_path, "quiet_hours: '22:00-07:00'\n")
    clock["t"] = dt.datetime(2026, 12, 21, 23, 0)
    path = tmp_path / "state" / "n.json"
    doc = {"needs": {"items": [_item("reminder", "r1"), _item("idle", "i1")]}}
    out = notify.process(cfg, doc, path, kinds=KINDS, defer=("reminder",))
    assert out["r1"]["quiet"] == ["desktop"] and out["r1"]["sent"] == []
    assert out["i1"]["quiet"] == ["github", "desktop"]
    assert sent == []
    state = notify.load_state(path)
    assert state["events"]["r1"]["sent"] == {}
    assert all(c["ref"] == notify.HELD for c in state["events"]["i1"]["sent"].values())
    clock["t"] = dt.datetime(2026, 12, 22, 7, 1)
    out = notify.process(cfg, doc, path, kinds=KINDS, defer=("reminder",))
    assert out["r1"]["sent"] == ["desktop"]
    assert out["i1"]["sent"] == [] and out["i1"]["quiet"] == ["github", "desktop"]


def test_notify_yaml_can_turn_an_event_off(tmp_path):
    cfg = _cfg(tmp_path, "events:\n  idle: {github: off}\n")
    assert cfg.events["idle"]["github"] == "off" and cfg.events["idle"]["desktop"] == "instant"
