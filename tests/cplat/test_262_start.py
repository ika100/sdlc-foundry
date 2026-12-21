"""Spec 262 acceptance tests: `cplat dispatch start` without a person (AC-262.6) and the record of the real container run (AC-262.7).

Contract: design.md "`cplat dispatch start` credentials". The model calls are the fake headless and the fake `claude` of the dispatch
world; GitHub is the fake `gh`; the credentials are environment variables only (the stored-login probes are replaced by seams that
say "no login"). A terminal is made impossible: any `input()` fails the test. No subscription, no network.
"""
import re

import pytest
import yaml

from dispatch_world import world  # noqa: F401  (fixture)
from waiting import wait_for

WEBHOOK = "https://hooks.slack.test/services/T/B/X"


@pytest.fixture()
def headless_box(world, monkeypatch):
    """No terminal, credentials only from the environment: no stored Claude or GitHub login, `input()` refused."""
    def no_input(*a, **k):
        raise AssertionError("the dispatcher waited for input")
    monkeypatch.setattr("builtins.input", no_input)
    for k in ("ANTHROPIC_API_KEY", "GITHUB_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    return world


def _no_logins(monkeypatch):
    """The seams of `unattended`: no stored Claude login and no `gh` login on this machine (imported here, so a missing module fails the test)."""
    import unattended
    monkeypatch.setattr(unattended, "stored_claude_login", lambda: False)
    monkeypatch.setattr(unattended, "stored_gh_login", lambda: False)
    return unattended


def _ready_issue(w):
    w.policy(slots=1)
    w.issue(1, labels=["triaged", "bug"])
    w.behave("issue-1.1", mode="now", then="done", tokens=100)


def _notify(w, monkeypatch):
    p = w.tmp / "config" / "sdlc-foundry" / "notify.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    off = {"github": "off", "slack": "off", "email": "off", "desktop": "off"}
    p.write_text(yaml.safe_dump({"events": {"budget": {**off, "slack": "instant"}}, "slack": {"channels": ["#shop-dev"]}}))
    monkeypatch.setenv("CPLAT_SLACK_WEBHOOK_SHOP_DEV", WEBHOOK)


# ---------------- AC-262.6: a missing credential stops the start ----------------

def test_a_missing_claude_credential_exits_1_naming_the_variable_and_starts_nothing_ac_262_6(headless_box, monkeypatch):  # AC-262.6
    _no_logins(monkeypatch)
    _ready_issue(headless_box)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    r = headless_box.run("start", "--once")
    assert r.rc == 1 and "CLAUDE_CODE_OAUTH_TOKEN" in r.err, r
    assert headless_box.calls() == [] and headless_box.claude_calls() == [] and headless_box.gh_writes() == []


def test_a_missing_github_credential_exits_1_naming_the_variable_ac_262_6(headless_box, monkeypatch):  # AC-262.6
    _no_logins(monkeypatch)
    _ready_issue(headless_box)
    monkeypatch.delenv("GH_TOKEN")
    r = headless_box.run("start", "--once")
    assert r.rc == 1 and "GH_TOKEN" in r.err and "CLAUDE_CODE_OAUTH_TOKEN" not in r.err, r
    assert headless_box.calls() == []


def test_both_missing_are_both_named_in_one_message_ac_262_6(headless_box, monkeypatch):  # AC-262.6
    unattended = _no_logins(monkeypatch)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    monkeypatch.delenv("GH_TOKEN")
    assert [v for v, _why in unattended.start_missing()] == ["CLAUDE_CODE_OAUTH_TOKEN", "GH_TOKEN"]
    r = headless_box.run("start", "--once")
    assert r.rc == 1 and "missing credential: CLAUDE_CODE_OAUTH_TOKEN (" in r.err and "; GH_TOKEN (" in r.err, r


def test_an_api_key_or_a_stored_login_counts_as_a_credential_ac_262_6(headless_box, monkeypatch):  # AC-262.6
    unattended = _no_logins(monkeypatch)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-key")
    assert unattended.start_missing() == []
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert [v for v, _ in unattended.start_missing()] == ["CLAUDE_CODE_OAUTH_TOKEN"]
    monkeypatch.setattr(unattended, "stored_claude_login", lambda: True)        # a laptop that logged in interactively
    monkeypatch.setattr(unattended, "stored_gh_login", lambda: True)
    monkeypatch.delenv("GH_TOKEN")
    assert unattended.start_missing() == []


def test_the_stored_login_probes_look_at_the_files_of_the_login_ac_262_6(tmp_path, monkeypatch):  # AC-262.6
    import sys

    import unattended
    claude_dir, gh_dir = tmp_path / "claude", tmp_path / "gh"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    monkeypatch.setenv("GH_CONFIG_DIR", str(gh_dir))
    if sys.platform != "darwin":                                                 # on macOS a set CLAUDE_CONFIG_DIR is never stopped
        assert unattended.stored_claude_login() is False
    assert unattended.stored_gh_login() is False
    claude_dir.mkdir()
    gh_dir.mkdir()
    (claude_dir / ".credentials.json").write_text("{}")
    (gh_dir / "hosts.yml").write_text("github.com:\n  user: octo\n  oauth_token: x\n")
    assert unattended.stored_claude_login() is True and unattended.stored_gh_login() is True
    (gh_dir / "hosts.yml").write_text("")
    assert unattended.stored_gh_login() is False


# ---------------- AC-262.6: and with them, the unit ships ----------------

def test_with_credentials_only_from_the_environment_a_unit_is_carried_to_a_merged_pr_without_input_ac_262_6(headless_box, monkeypatch):  # AC-262.6
    unattended = _no_logins(monkeypatch)
    assert unattended.start_missing() == []
    w = headless_box
    _ready_issue(w)
    assert w.run("start", "--once").rc == 0 and w.calls_of("issue-1.1")
    w.wait_ended("issue-1.1")
    seen = []

    def finished():
        seen.append(w.run("start", "--once"))
        assert seen[-1].rc == 0, seen[-1]
        return re.search(r"^done issue-1\.1: .*pull/\d+", seen[-1].out, re.M)

    wait_for(finished, what="the unit to land without input")
    assert [e["green"] for e in w.events() if e["ev"] == "merged"] == [True]
    assert "in-progress" not in w.labels_of(1)


def test_the_needs_of_the_dispatcher_go_to_the_configured_channel_not_the_desktop_ac_262_6(headless_box, monkeypatch):  # AC-262.6
    unattended = _no_logins(monkeypatch)
    assert unattended.start_missing() == []
    w = headless_box
    _notify(w, monkeypatch)
    w.policy(slots=1)
    w.issue(1)
    w.write_state(ledger={"2026-11-10": {"units": {}, "agent": 20_000_000}}, counted={})
    assert w.run("start", "--once").rc == 0
    assert w.run("start", "--once").rc == 0
    assert len(w.posts) == 1 and "budget" in str(w.posts[0][1]).lower()
    assert w.desktop == [] and w.calls() == []


# AC-262.7 (the real container run, recorded in docs/PERFORMANCE.md) is a done-condition made by a person on the release candidate,
# not a CI job (plan.md, task 6): it has no automated test.
