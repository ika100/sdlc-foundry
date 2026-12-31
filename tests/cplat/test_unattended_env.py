"""Unit tests of `unattended.env_missing` (spec 265): the environment alone counts, a stored login never does; the slot's gh login in GH_CONFIG_DIR does."""
import pytest

import unattended

NAMES = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "GH_TOKEN", "GITHUB_TOKEN", "GH_CONFIG_DIR")


@pytest.fixture()
def env(monkeypatch):
    for k in NAMES:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(unattended, "stored_claude_login", lambda: True)
    monkeypatch.setattr(unattended, "stored_gh_login", lambda: True)


def folder(tmp_path, monkeypatch, text):
    d = tmp_path / "gh"
    d.mkdir(exist_ok=True)
    if text is not None:
        (d / "hosts.yml").write_text(text)
    monkeypatch.setenv("GH_CONFIG_DIR", str(d))
    return d


def test_stored_logins_do_not_count(env, tmp_path, monkeypatch):
    assert [name for name, _ in unattended.env_missing()] == ["CLAUDE_CODE_OAUTH_TOKEN", "GH_TOKEN"]
    assert unattended.start_missing() == []
    folder(tmp_path, monkeypatch, None)
    assert [name for name, _ in unattended.env_missing()] == ["CLAUDE_CODE_OAUTH_TOKEN", "GH_TOKEN"]


@pytest.mark.parametrize("claude", ["CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"])
@pytest.mark.parametrize("github", ["GH_TOKEN", "GITHUB_TOKEN"])
def test_variables_satisfy_it(env, monkeypatch, claude, github):
    monkeypatch.setenv(claude, "x")
    monkeypatch.setenv(github, "y")
    assert unattended.env_missing() == []


def test_one_missing_variable_is_named_with_the_start_wording(env, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "y")
    assert unattended.env_missing() == [("CLAUDE_CODE_OAUTH_TOKEN", "no Claude credential in the environment and no stored login")]


@pytest.mark.parametrize("text", [
    "github.com:\n    user: bot\n    oauth_token: t\n",
    "github.com:\n    user: bot\n    users:\n        bot:\n            oauth_token: t\n",
])
def test_a_token_in_the_folder_counts(env, tmp_path, monkeypatch, text):
    folder(tmp_path, monkeypatch, text)
    assert unattended.gh_config_login() is True
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x")
    assert unattended.env_missing() == []


@pytest.mark.parametrize("text", [
    None,
    "github.com: [unclosed\n  : :",
    "example.com:\n    oauth_token: t\n",
    "github.com:\n    oauth_token: ''\n",
    "github.com:\n    user: bot\n    users:\n        bot:\n            git_protocol: https\n",
    "- just\n- a list\n",
])
def test_no_usable_login_in_the_folder(env, tmp_path, monkeypatch, text):
    folder(tmp_path, monkeypatch, text)
    assert unattended.gh_config_login() is False


def test_the_default_folder_never_counts(env, tmp_path, monkeypatch):
    default = tmp_path / "home" / ".config" / "gh"
    default.mkdir(parents=True)
    (default / "hosts.yml").write_text("github.com:\n    oauth_token: t\n")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "home" / ".config"))
    assert unattended.gh_config_login() is False
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x")
    assert [name for name, _ in unattended.env_missing()] == ["GH_TOKEN"]


def test_the_two_reasons(env, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x")
    assert unattended.env_missing("h.example") == [("GH_TOKEN",
        "neither GH_TOKEN nor GITHUB_TOKEN is set and GH_CONFIG_DIR is not set; give one: export GH_TOKEN, "
        "or set GH_CONFIG_DIR to a folder with a gh login for h.example (a login in the default gh folder does not count)")]
    monkeypatch.setenv("GH_CONFIG_DIR", "rel/gh")
    assert unattended.env_missing() == [("GH_TOKEN",
        "neither GH_TOKEN nor GITHUB_TOKEN is set and GH_CONFIG_DIR (rel/gh) has no gh login with a token for github.com; "
        "give one: export GH_TOKEN, or a gh login in that folder that keeps its token there (gh auth login --insecure-storage)")]


def test_the_host_is_the_one_asked_for(env, tmp_path, monkeypatch):
    folder(tmp_path, monkeypatch, "ghe.example:\n    oauth_token: t\n")
    assert unattended.gh_config_login("ghe.example") is True
    assert unattended.gh_config_login("github.com") is False


def test_github_variable_order_and_empty_is_unset(env, monkeypatch):
    assert unattended.github_variable() is None
    monkeypatch.setenv("GH_TOKEN", "")
    monkeypatch.setenv("GITHUB_TOKEN", "b")
    assert unattended.github_variable() == "GITHUB_TOKEN"
    monkeypatch.setenv("GH_TOKEN", "a")
    assert unattended.github_variable() == "GH_TOKEN"


def test_the_notice_needs_a_variable_and_a_folder_login(env, tmp_path, monkeypatch):
    assert unattended.github_notice() is None
    folder(tmp_path, monkeypatch, "github.com:\n    oauth_token: t\n")
    assert unattended.github_notice() is None
    monkeypatch.setenv("GITHUB_TOKEN", "y")
    assert unattended.github_notice() == ("GITHUB_TOKEN is set, so the gh login in GH_CONFIG_DIR is not used "
                                          "and the token cannot be renewed during the build")
    monkeypatch.setenv("GH_TOKEN", "x")
    assert unattended.github_notice().startswith("GH_TOKEN is set")
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("GH_CONFIG_DIR", str(empty))
    assert unattended.github_notice() is None
