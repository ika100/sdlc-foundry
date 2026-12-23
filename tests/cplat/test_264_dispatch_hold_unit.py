"""Unit tests of the caller hold library: state, validation, need items, notification and digest (spec 264, task t4)."""
import datetime as dt

import pytest

import dispatch_hold as dh
import dispatch_notify as dn
import dispatch_state as ds
import notify
import shapecmd
from core import PlatformError

SLUG = "o/n"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    repo = tmp_path / "repo"
    (repo / "docs" / "specs" / "042-some-slug").mkdir(parents=True)
    monkeypatch.setattr(shapecmd, "resolve", lambda r: "platform")
    monkeypatch.setattr(ds, "slug_of", lambda r: SLUG)
    monkeypatch.setattr(notify, "now", lambda: dt.datetime(2026, 12, 21, 12, 0))
    clock = {"n": 0}

    def stamp():
        clock["n"] += 1
        return f"2026-12-21T10:00:{clock['n']:02d}Z"

    monkeypatch.setattr(ds, "utc_stamp", stamp)
    box = {"desktop": [], "fail": None}

    def desktop(title, text):
        if box["fail"]:
            raise RuntimeError(box["fail"] + "\nsecond line")
        box["desktop"].append((title, text))
        return f"d{len(box['desktop'])}"

    monkeypatch.setattr(notify, "desktop_send", desktop)
    monkeypatch.setattr(notify, "desktop_withdraw", lambda ref: None)
    monkeypatch.setattr(notify, "gh", lambda args: "")
    box["repo"] = repo
    box["config"] = tmp_path / "config" / "sdlc-foundry" / "notify.yaml"
    box["config"].parent.mkdir(parents=True)
    box["config"].write_text("events:\n  hold: {github: off, slack: off, email: off, desktop: instant}\n")
    return box


def raise_(w, item="#42", reason="worker lost twice"):
    return dh.raise_hold(w["repo"], item, reason)


@pytest.mark.parametrize("item, reason, line", [
    ("banana", "r", "'banana' is not an item: write #<N> or issue-<N> for an issue, or spec-<N>, <NNN> or <NNN>-<slug> for a spec"),
    ("42", "r", "42 is a bare number: write spec-42 or #42"),
    ("spec-999", "r", "spec 999 does not exist in {repo}"),
    ("#42", "", "the reason is empty"),
    ("#42", "  ", "the reason is empty"),
    ("#42", "a\nb", "the reason must be one line"),
    ("#42", "x" * 501, "the reason is 501 characters long; at most 500 are allowed"),
])
def test_each_refusal_is_one_line_without_hint_and_writes_nothing(world, item, reason, line):
    with pytest.raises(PlatformError) as e:
        dh.validate(world["repo"], item, reason)
    assert str(e.value) == line.format(repo=world["repo"]) and e.value.hint is None
    assert ds.load(SLUG)["steering"]["caller_holds"] == {} and world["desktop"] == []


def test_no_shape_is_refused_first(world, monkeypatch):
    monkeypatch.setattr(shapecmd, "resolve", lambda r: None)
    with pytest.raises(PlatformError, match="is no platform repo"):
        dh.validate(world["repo"], "banana", "")


def test_a_clear_checks_neither_reason_nor_spec(world):
    assert dh.validate(world["repo"], "spec-999", None) == ("spec-999", None)
    assert dh.validate(world["repo"], "042-some-slug", "r") == ("spec-042", "042-some-slug")
    assert dh.validate(world["repo"], "issue-7", "x" * 500) == ("issue-7", None)


def test_a_raise_reports_the_channel_and_the_undo_and_builds_the_need(world):
    out = raise_(world)
    assert out == ["held: #42 (reason: worker lost twice)", "notified: desktop", "Undo: cplat dispatch hold issue-42 --clear"]
    [item] = dh.items(SLUG)
    assert item["kind"] == "hold" and item["object"]["issue"] == 42 and item["object"]["spec"] is None
    assert item["command"] == "cplat dispatch hold issue-42 --clear" and item["since"] == "2026-12-21T10:00:01Z"
    assert item["id"].startswith(f"hold:{SLUG}:issue-42:") and len(item["id"].rsplit(":", 1)[1]) == 12
    assert dh.has_holds(SLUG) and dh.items_for([SLUG, "x/y"]) == [item]
    raise_(world, "spec-042", "r")
    assert [i["object"]["spec"] for i in dh.items(SLUG) if i["object"]["type"] == "spec"] == ["042-some-slug"]


def test_the_same_reason_keeps_its_id_and_is_not_sent_again(world):
    raise_(world)
    first = dh.items(SLUG)[0]["id"]
    out = raise_(world)
    assert "already notified: desktop" in out and not any(ln.startswith("notified") for ln in out)
    assert dh.items(SLUG)[0]["id"] == first and len(world["desktop"]) == 1


def test_a_new_reason_gets_a_new_id_one_send_and_the_old_record_is_resolved(world):
    raise_(world)
    first = dh.items(SLUG)[0]["id"]
    out = raise_(world, reason="another")
    second = dh.items(SLUG)[0]["id"]
    assert second != first and "notified: desktop" in out and len(world["desktop"]) == 2
    events = notify.load_state(dn.notify_path(SLUG))["events"]
    assert events[first]["resolved_at"] and not events[second]["resolved_at"]


def test_a_clear_resolves_and_the_same_reason_is_sent_again(world):
    raise_(world)
    first = dh.items(SLUG)[0]["id"]
    assert dh.clear(world["repo"], SLUG, "issue-42") == ["cleared: #42"]
    assert dh.clear(world["repo"], SLUG, "issue-42") == ["no caller hold on #42"]
    assert dh.items(SLUG) == [] and not dh.has_holds(SLUG)
    assert notify.load_state(dn.notify_path(SLUG))["events"][first]["resolved_at"] and len(world["desktop"]) == 1
    assert "notified: desktop" in raise_(world) and len(world["desktop"]) == 2


def test_a_failed_channel_exits_normally_and_is_retried_on_the_next_raise(world):
    world["fail"] = "no bus"
    out = raise_(world)
    assert out[1] == "failed: desktop: no bus" and out[-1].startswith("Undo")
    world["fail"] = None
    assert "notified: desktop" in raise_(world) and len(world["desktop"]) == 1


def test_quiet_hours_hold_the_notification_for_the_digest(world):
    world["config"].write_text("quiet_hours: '00:00-23:59'\n" + world["config"].read_text())
    assert raise_(world)[1] == "quiet hours: desktop wait for the digest" and world["desktop"] == []


def test_no_channel_says_nothing_sent(world):
    world["config"].write_text("events:\n  hold: {github: off, slack: off, email: off, desktop: off}\n")
    assert raise_(world)[1] == "nothing sent: no channel is configured for hold"


def test_the_digest_lists_caller_holds_first_without_duplicates_and_drops_them_on_clear(world):
    raise_(world)
    ds.update(SLUG, lambda st: st.update(last_cycle={"held": [
        {"item": "#42", "reason": "hold", "detail": "worker lost twice"},
        {"item": "#43", "reason": "hold", "detail": "x"},
        {"item": "#44", "reason": "budget", "detail": None}]}))
    body, _ = dn.digest_text(SLUG, dt.datetime(2099, 1, 1))
    assert body.splitlines()[:3] == ["Held:", "- #42: worker lost twice", "- #44: budget"]
    assert body.count("worker lost twice") == 1
    dh.clear(world["repo"], SLUG, "issue-42")
    body, _ = dn.digest_text(SLUG, None)
    assert "worker lost twice" not in body and "#44: budget" in body


def test_resume_lifts_a_caller_hold_and_clear_drops_the_held_line(world):
    raise_(world)
    ds.update(SLUG, lambda st: st.update(last_cycle={"held": [{"item": "#42", "reason": "hold"}]}))
    ds.resume_item(SLUG, "issue-42")
    assert ds.load(SLUG)["steering"]["caller_holds"] == {}
    raise_(world)
    ds.clear_caller_hold(SLUG, "issue-42")
    assert ds.load(SLUG)["last_cycle"]["held"] == []


def test_an_old_state_file_gets_the_empty_map(world):
    ds.write_json(ds.state_file(SLUG), {"steering": {"paused": None}})
    assert ds.load(SLUG)["steering"]["caller_holds"] == {}
