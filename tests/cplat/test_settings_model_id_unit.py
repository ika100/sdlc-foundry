"""Unit tests for settings.coordinator_model with a full model ID (spec 281, AC-281.7)."""
import pytest

import settings
from core import PlatformError

FULL = "claude-sonnet-4-5"


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path / "config" / "sdlc-foundry"


@pytest.fixture()
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    return path


def test_a_full_id_from_the_flag_is_accepted(repo, cfg):
    assert settings.coordinator_model(repo, "/svc:build 1", FULL) == (FULL, "flag")


def test_a_full_id_from_the_project_file_is_accepted(repo, cfg):
    (repo / ".platform-settings.yml").write_text(f"coordinator_model: {FULL}\n")
    assert settings.coordinator_model(repo, "/svc:build 1", None) == (FULL, "project")


def test_a_full_id_in_the_user_map_is_accepted(repo, cfg):
    cfg.mkdir(parents=True)
    (cfg / "settings.yml").write_text(f"coordinator_model:\n  default: claude-opus-4-5\n  build: {FULL}\n")
    assert settings.coordinator_model(repo, "/svc:build 1", None) == (FULL, "user")
    assert settings.coordinator_model(repo, "/svc:spec 1", None) == ("claude-opus-4-5", "user")


@pytest.mark.parametrize("value", ["claude-4", "claude-sonet-4", "Claude-Sonnet-4", "gpt-5"])
def test_any_other_value_is_refused_from_the_flag_and_both_files(repo, cfg, value):
    with pytest.raises(PlatformError, match="claude-<…>"):
        settings.coordinator_model(repo, "/svc:build 1", value)
    (repo / ".platform-settings.yml").write_text(f"coordinator_model: {value}\n")
    with pytest.raises(PlatformError, match="claude-<…>"):
        settings.coordinator_model(repo, "/svc:build 1", None)
    (repo / ".platform-settings.yml").unlink()
    cfg.mkdir(parents=True)
    (cfg / "settings.yml").write_text(f"coordinator_model:\n  build: {value}\n")
    with pytest.raises(PlatformError, match="claude-<…>"):
        settings.coordinator_model(repo, "/svc:build 1", None)
