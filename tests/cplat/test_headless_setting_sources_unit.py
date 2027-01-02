"""Spec 291 (AC-291.4): `headless --setting-sources` keeps user-level settings out of a session."""
import json

import pytest

import headless
import shapecmd


@pytest.fixture()
def home(tmp_path, monkeypatch):
    h = tmp_path / "claude-home"
    h.mkdir()
    (h / "settings.json").write_text(json.dumps({"enabledPlugins": {"user-only@elsewhere": True}}))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(h))
    monkeypatch.delenv("CPLAT_SETTING_SOURCES", raising=False)
    monkeypatch.setattr(shapecmd, "route", lambda repo: {"shape": "platform", "plugin": "svc", "agents": {}})
    return h


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text(json.dumps({"enabledPlugins": {
        "component@sdlc-foundry": True, "shared@sdlc-foundry": True, "svc@sdlc-foundry": True, "other@sdlc-foundry": True}}))
    plugin = tmp_path / "plugins" / "component"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "component"}))
    return repo, str(plugin)


def test_the_command_line_has_the_option_and_the_off_switch(home, tmp_path, monkeypatch):
    repo, plugin = make_repo(tmp_path)
    monkeypatch.setenv("CPLAT_SETTING_SOURCES", "project")
    cmd = headless.claude_cmd("/component:plan 3", "sonnet", plugin_dirs=[plugin], repo=repo)
    assert cmd[cmd.index("--setting-sources") + 1] == "project"
    assert json.loads(cmd[cmd.index("--settings") + 1])["enabledPlugins"]["component@sdlc-foundry"] is False


def test_neither_without_the_option(home, tmp_path):
    repo, plugin = make_repo(tmp_path)
    cmd = headless.claude_cmd("/component:plan 3", "sonnet", plugin_dirs=[plugin], repo=repo)
    assert "--setting-sources" not in cmd
    assert "component@sdlc-foundry" not in json.loads(cmd[cmd.index("--settings") + 1]).get("enabledPlugins", {})


def test_the_option_sets_the_variable_and_the_dry_run_shows_it(home, tmp_path, monkeypatch, capsys):
    repo, plugin = make_repo(tmp_path)
    monkeypatch.setattr(headless.os, "environ", dict(headless.os.environ))
    assert headless.main(["/component:plan 3", "--repo", str(repo), "--plugin-dir", plugin,
                          "--setting-sources", "project", "--dry-run"]) == 0
    assert headless.os.environ["CPLAT_SETTING_SOURCES"] == "project"
    assert "--setting-sources project" in capsys.readouterr().out
