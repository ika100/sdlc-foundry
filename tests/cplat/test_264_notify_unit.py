"""Unit tests of the notification event `hold` and the scoped notify pass (spec 264, task t1)."""
import datetime as dt
import threading

import pytest

import notify
import notify_config


def _item(key, reason="worker lost twice", issue=None, spec=None):
    return {"id": key, "kind": "hold", "stage": "Build", "since": "2026-12-21T10:00:00Z", "reason": reason,
            "object": {"type": "issue" if issue else "spec", "repo": "acme/shop-api", "spec": spec, "issue": issue},
            "cwd_repo": "acme/shop-api"}


@pytest.fixture()
def sent(monkeypatch):
    monkeypatch.setattr(notify, "now", lambda: dt.datetime(2026, 12, 21, 12, 0))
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


def test_hold_follows_stuck_without_a_hold_cell_and_takes_the_file_cells_when_set(tmp_path):
    assert _cfg(tmp_path, "events:\n  stuck: {desktop: off}\n").events["hold"] == {"github": "instant", "slack": "off",
                                                                                   "email": "off", "desktop": "off"}
    cfg = _cfg(tmp_path, "events:\n  hold: {github: off}\n")
    assert cfg.events["hold"]["github"] == "off" and cfg.events["hold"]["desktop"] == "instant"


def test_the_title_is_the_issue_or_the_spec_directory_and_the_text_the_reason():
    doc = {"needs": {"items": [_item("hold:a:issue-42:x", issue=42), _item("hold:a:spec-042:y", spec="042-some-slug")]}}
    events = notify.events_of(doc, ("hold",))
    assert events["hold:a:issue-42:x"]["title"] == "hold: #42" and events["hold:a:issue-42:x"]["event"] == "hold"
    assert events["hold:a:spec-042:y"]["title"] == "hold: 042-some-slug"
    assert events["hold:a:spec-042:y"]["text"] == "worker lost twice"


def test_a_scoped_pass_handles_only_its_prefix_sends_no_digest_and_reports_outcomes(tmp_path, sent):
    path = tmp_path / "state" / "n.json"
    doc = {"needs": {"items": [_item("hold:a:spec-042:x", spec="042-s"), _item("hold:a:spec-043:y", spec="043-s")]}}
    digests = []
    out = notify.process(_cfg(tmp_path), doc, path, kinds=("hold",), digest=lambda *a: digests.append(a), scope="hold:a:spec-042:")
    assert list(out) == ["hold:a:spec-042:x"] and out["hold:a:spec-042:x"]["sent"] == ["github", "desktop"]
    assert digests == [] and [e[0] for e in sent] == ["desktop"]
    again = notify.process(_cfg(tmp_path), doc, path, kinds=("hold",), scope="hold:a:spec-042:")
    assert again["hold:a:spec-042:x"]["already"] == ["github", "desktop"] and again["hold:a:spec-042:x"]["sent"] == []
    assert len(sent) == 1


def test_a_scoped_pass_leaves_other_records_alone_and_resolves_its_own(tmp_path, sent):
    path = tmp_path / "state" / "n.json"
    doc = {"needs": {"items": [_item("hold:a:spec-042:x", spec="042-s"), _item("hold:a:spec-043:y", spec="043-s")]}}
    notify.process(_cfg(tmp_path), doc, path, kinds=("hold",))
    notify.process(_cfg(tmp_path), {"needs": {"items": []}}, path, kinds=("hold",), scope="hold:a:spec-042:")
    events = notify.load_state(path)["events"]
    assert events["hold:a:spec-042:x"]["resolved_at"] and not events["hold:a:spec-043:y"]["resolved_at"]


def test_a_failed_channel_is_reported_and_retried_on_the_next_pass(tmp_path, monkeypatch, sent):
    path = tmp_path / "state" / "n.json"
    doc = {"needs": {"items": [_item("hold:a:spec-042:x", spec="042-s")]}}
    calls = {"n": 0}

    def flaky(args):
        if args[:2] != ["issue", "create"]:
            return "[]"
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom\nsecond line")
        return "https://github.test/acme/shop-api/issues/9\n"

    monkeypatch.setattr(notify, "gh", flaky)
    first = notify.process(_cfg(tmp_path), doc, path, kinds=("hold",))["hold:a:spec-042:x"]
    assert first["failed"] == {"github": "boom"} and first["sent"] == ["desktop"]
    second = notify.process(_cfg(tmp_path), doc, path, kinds=("hold",))["hold:a:spec-042:x"]
    assert second["sent"] == ["github"] and second["already"] == ["desktop"] and second["failed"] == {}


def test_a_channel_without_setup_is_unconfigured_and_quiet_hours_hold_the_rest(tmp_path, sent):
    path = tmp_path / "state" / "n.json"
    doc = {"needs": {"items": [_item("hold:a:spec-042:x", spec="042-s")]}}
    cfg = _cfg(tmp_path, "events:\n  hold: {slack: instant}\nslack:\n  channels: ['#none']\n")
    out = notify.process(cfg, doc, path, kinds=("hold",))["hold:a:spec-042:x"]
    assert out["unconfigured"] == ["slack"]
    quiet = _cfg(tmp_path, "quiet_hours: '00:00-23:59'\n")
    held = notify.process(quiet, {"needs": {"items": [_item("hold:a:spec-043:y", spec="043-s")]}}, path, kinds=("hold",))
    assert held["hold:a:spec-043:y"]["quiet"] == ["github", "desktop"]


def test_two_passes_at_once_send_an_event_once(tmp_path, monkeypatch):
    monkeypatch.setattr(notify, "now", lambda: dt.datetime(2026, 12, 21, 12, 0))
    log, started = [], threading.Event()

    def slow(title, text):
        log.append(title)
        started.set()
        threading.Event().wait(0.2)
        return "ref"

    monkeypatch.setattr(notify, "desktop_send", slow)
    monkeypatch.setattr(notify, "gh", lambda args: "https://github.test/x/issues/1\n")
    path = tmp_path / "state" / "n.json"
    doc = {"needs": {"items": [_item("hold:a:spec-042:x", spec="042-s")]}}
    cfg = _cfg(tmp_path)
    t = threading.Thread(target=lambda: notify.process(cfg, doc, path, kinds=("hold",)))
    t.start()
    started.wait(2)
    notify.process(cfg, doc, path, kinds=("hold",))
    t.join()
    assert len(log) == 1
