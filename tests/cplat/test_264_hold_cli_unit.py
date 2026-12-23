"""Spec 264 task t5: the verb `cplat dispatch hold` and `resume <item>` clearing a caller hold, through `dispatch.main`."""
import datetime as dt

import pytest

import dispatch
import dispatch_items
import dispatch_policy
import dispatch_state as ds
import notify
import shapecmd
from core import PlatformError

SLUG = "o/n"
REASON = "worker lost twice"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    repo = tmp_path / "repo"
    (repo / "docs" / "specs" / "042-some-slug").mkdir(parents=True)
    monkeypatch.setattr(shapecmd, "resolve", lambda r: "platform")
    monkeypatch.setattr(ds, "slug_of", lambda r: SLUG)
    monkeypatch.setattr(notify, "now", lambda: dt.datetime(2026, 12, 21, 12, 0))
    monkeypatch.setattr(notify, "desktop_send", lambda title, text: "ref")
    monkeypatch.setattr(notify, "desktop_withdraw", lambda ref: None)
    monkeypatch.setattr(notify, "gh", lambda args: "")
    monkeypatch.setattr(dispatch_policy, "load", lambda *a, **k: None)      # `resume` reads a policy; `hold` must not need one
    monkeypatch.setattr(dispatch, "_lift_label", lambda repo, slug, key: ([], []))
    cfg = tmp_path / "config" / "sdlc-foundry" / "notify.yaml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("events:\n  hold: {github: off, slack: off, email: off, desktop: instant}\n")
    return repo


def run(repo, *argv):
    return dispatch.main([*argv, "--repo", str(repo)])


def holds():
    return ds.load(SLUG)["steering"].get("caller_holds") or {}


def test_raise_twice_then_clear_twice(world, capsys):
    assert run(world, "hold", "#42", "--reason", REASON) == 0
    first = capsys.readouterr().out
    assert f"held: #42 (reason: {REASON})" in first
    assert "Undo: cplat dispatch hold issue-42 --clear" in first
    since = holds()["issue-42"]["since"]
    assert run(world, "hold", "issue-42", "--reason", REASON) == 0
    assert "already notified" in capsys.readouterr().out
    assert holds()["issue-42"]["since"] == since
    assert run(world, "hold", "#42", "--clear") == 0
    assert capsys.readouterr().out.strip() == "cleared: #42"
    assert holds() == {}
    assert run(world, "hold", "#42", "--clear") == 0
    assert capsys.readouterr().out.strip() == "no caller hold on #42"


def test_a_spec_hold_needs_no_policy_file(world, capsys):
    assert run(world, "hold", "042-some-slug", "--reason", REASON) == 0
    assert holds()["spec-042"]["spec"] == "042-some-slug"
    assert f"held: spec-042 (reason: {REASON})" in capsys.readouterr().out


@pytest.mark.parametrize(("argv", "line"), [
    (["hold", "banana", "--reason", REASON], "'banana' is not an item"),
    (["hold", "42", "--reason", REASON], "42 is a bare number: write spec-42 or #42"),
    (["hold", "spec-999", "--reason", REASON], "spec 999 does not exist in"),
    (["hold", "#1", "--reason", "   "], "the reason is empty"),
    (["hold", "#1", "--reason", "a\nb"], "the reason must be one line"),
    (["hold", "#1", "--reason", "x" * 501], "the reason is 501 characters long; at most 500 are allowed"),
])
def test_a_refusal_writes_no_state(world, argv, line):
    with pytest.raises(PlatformError, match=line.replace("(", r"\(")):
        run(world, *argv)
    assert holds() == {}


def test_a_usage_error_exits_1(world):
    assert run(world, "hold", "#1") == 1
    assert run(world, "hold", "#1", "--reason", "x", "--clear") == 1
    assert holds() == {}


def test_resume_of_an_item_clears_its_caller_hold(world, monkeypatch, capsys):
    run(world, "hold", "#42", "--reason", REASON)
    capsys.readouterr()
    monkeypatch.setattr(dispatch_items, "resolve", lambda repo, slug, item: dispatch_items.Item("issue-42", "issue #42"))
    assert run(world, "resume", "#42") == 0
    assert "resumed: issue #42" in capsys.readouterr().out
    assert holds() == {}


def test_the_verb_is_listed():
    ns = dispatch.build_parser().parse_args(["hold", "#1", "--clear"])
    assert (ns.verb, ns.item, ns.clear, ns.reason) == ("hold", "#1", True, None)
    assert "hold" in dispatch.INBOX_KINDS
