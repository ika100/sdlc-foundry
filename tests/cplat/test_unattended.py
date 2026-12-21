"""Unit tests of `unattended` (spec 262): the rows, the stored-login probes, `start_missing`."""
import subprocess
import sys

import pytest

import ghapp
import unattended

SECRET = "ghp_unit_secret_value"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    for k in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "GH_TOKEN", "GITHUB_TOKEN", "PLATFORM_APP_ID",
              "PLATFORM_APP_PRIVATE_KEY", "CLAUDE_CONFIG_DIR", "GH_CONFIG_DIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    started = []
    real = subprocess.run

    def spy(argv, *a, **k):
        started.append(argv[0] if isinstance(argv, list) else argv)
        return real(argv, *a, **k)
    monkeypatch.setattr(subprocess, "run", spy)
    monkeypatch.setattr(ghapp, "stored", lambda owner: None)
    monkeypatch.setattr(ghapp, "api", lambda m, p, *, bearer, body=None: (200, {"login": "octo"}) if bearer == SECRET else (401, {}))
    return tmp_path, started


def test_claude_row_ok_and_fail(env, monkeypatch):
    assert unattended._claude_row()["status"] == "fail"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")
    r = unattended._claude_row()
    assert r["status"] == "ok" and "sk-x" not in r["detail"]


def test_github_row_ok_and_fail_never_show_the_value(env, monkeypatch, tmp_path):
    assert unattended._github_row(tmp_path)["status"] == "fail"
    monkeypatch.setenv("GH_TOKEN", SECRET + "-bad")
    r = unattended._github_row(tmp_path)
    assert r["status"] == "fail" and SECRET not in r["detail"] and "GH_TOKEN" in r["detail"]
    monkeypatch.setenv("GH_TOKEN", SECRET)
    r = unattended._github_row(tmp_path)
    assert r["status"] == "ok" and SECRET not in r["detail"]


def test_state_row_ok_fail_and_leaves_no_file(env, monkeypatch, tmp_path):
    assert unattended._state_row()["status"] == "ok"
    assert not list((tmp_path / "state" / "sdlc-foundry").glob(".doctor-unattended-*"))
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))
    assert unattended._state_row()["status"] == "fail"


def test_notify_row_ok_with_the_default_and_fail_for_a_broken_file(env, tmp_path):
    assert unattended._notify_row()["status"] == "ok"
    p = tmp_path / "config" / "sdlc-foundry" / "notify.yaml"
    p.parent.mkdir(parents=True)
    p.write_text("events: [unclosed\n")
    assert unattended._notify_row()["status"] == "fail"


def test_budget_row_ok_and_fail(env, monkeypatch, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".platform").mkdir(parents=True)
    assert unattended._budget_row(repo)["status"] == "fail"
    (repo / ".platform" / "dispatch.yml").write_text("slots: 1\nbudget:\n  mode: cost\n  usd_per_day: 5\n")
    assert unattended._budget_row(repo)["status"] == "ok"
    (repo / ".platform" / "dispatch.yml").write_text("slots: 1\nbudget:\n  mode: plan\n")
    assert unattended._budget_row(repo)["status"] == "fail"
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "t")
    assert unattended._budget_row(repo)["status"] == "ok"


def test_rows_are_five_and_start_no_claude_or_gh(env, tmp_path):
    _, started = env
    found = unattended.rows(tmp_path)
    assert len(found) == 5 and {r["status"] for r in found} <= {"ok", "fail"}
    assert "claude" not in started and "gh" not in started


def test_stored_logins(env, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    assert not unattended.stored_claude_login() and not unattended.stored_gh_login()
    (tmp_path / "home" / ".claude").mkdir(parents=True)
    (tmp_path / "home" / ".claude" / ".credentials.json").write_text("{}")
    assert unattended.stored_claude_login()
    (tmp_path / "config" / "gh").mkdir(parents=True)
    (tmp_path / "config" / "gh" / "hosts.yml").write_text("github.com:\n  user: x\n")
    assert unattended.stored_gh_login()


def test_start_missing_names_each_variable(env, monkeypatch):
    monkeypatch.setattr(unattended, "stored_claude_login", lambda: False)
    monkeypatch.setattr(unattended, "stored_gh_login", lambda: False)
    assert [v for v, _ in unattended.start_missing()] == ["CLAUDE_CODE_OAUTH_TOKEN", "GH_TOKEN"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    assert unattended.start_missing() == []
