"""Unit tests of `unattended.env_missing` (spec 265): the environment alone counts, a stored login never does."""
import pytest

import unattended

NAMES = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "GH_TOKEN", "GITHUB_TOKEN")


@pytest.fixture()
def env(monkeypatch):
    for k in NAMES:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(unattended, "stored_claude_login", lambda: True)
    monkeypatch.setattr(unattended, "stored_gh_login", lambda: True)


def test_stored_logins_do_not_count(env):
    assert [name for name, _ in unattended.env_missing()] == ["CLAUDE_CODE_OAUTH_TOKEN", "GH_TOKEN"]
    assert unattended.start_missing() == []


@pytest.mark.parametrize("claude", ["CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"])
@pytest.mark.parametrize("github", ["GH_TOKEN", "GITHUB_TOKEN"])
def test_variables_satisfy_it(env, monkeypatch, claude, github):
    monkeypatch.setenv(claude, "x")
    monkeypatch.setenv(github, "y")
    assert unattended.env_missing() == []


def test_one_missing_variable_is_named_with_the_start_wording(env, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "y")
    assert unattended.env_missing() == [("CLAUDE_CODE_OAUTH_TOKEN", "no Claude credential in the environment and no stored login")]
    monkeypatch.delenv("GH_TOKEN")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert unattended.env_missing() == [("GH_TOKEN", "no GitHub credential in the environment and no gh login")]
