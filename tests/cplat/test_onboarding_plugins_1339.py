"""#1339, #1340, #1341, #1342, #1345: which plugins a repo needs, whether they are installed for it, the clean-tree pre-flight."""
import json
import subprocess
from pathlib import Path

import pytest

import doctor
import newsvc
import plugincheck
import ship

SETTINGS = {"$schema": "x", "enabledPlugins": {"svc-java@sdlc-foundry": True, "svc@sdlc-foundry": True,
                                               "shared@sdlc-foundry": True, "api@sdlc-foundry": True}}


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def config(tmp_path, monkeypatch):
    """A Claude config dir with an install record; `install(key, scope, project)` adds an entry."""
    base = tmp_path / "claude-config"
    (base / "plugins").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(base))
    monkeypatch.delenv("CPLAT_PLUGIN_CHECK", raising=False)
    monkeypatch.delenv("CPLAT_PLUGIN_DIRS", raising=False)
    plugins: dict = {}

    def install(key, scope="user", project=None):
        path = base / "cache" / key.replace("@", "-")
        path.mkdir(parents=True, exist_ok=True)
        plugins.setdefault(key, []).append({"scope": scope, "projectPath": str(project) if project else None,
                                            "installPath": str(path), "version": "1.0.0"})
        (base / "plugins" / "installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": plugins}))
    install.base = base
    return install


@pytest.fixture
def repo(tmp_path):
    """A committed library-java repo whose .claude/settings.json enables four plugins."""
    r = tmp_path / "lib"
    (r / ".claude").mkdir(parents=True)
    (r / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/library-java\n")
    (r / ".claude" / "settings.json").write_text(json.dumps(SETTINGS, indent=2) + "\n\n")
    git(r, "init", "-q", "-b", "main")
    git(r, "add", "-A")
    git(r, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "init")
    return r


def test_agent_plugins_of_a_java_library_are_svc_java_svc_and_shared(repo):
    assert plugincheck.repo_agent_plugins(repo) == ["shared@sdlc-foundry", "svc@sdlc-foundry", "svc-java@sdlc-foundry"]


def test_a_user_scope_install_counts_everywhere(config, repo):
    for k in ("svc@sdlc-foundry", "svc-java@sdlc-foundry", "shared@sdlc-foundry"):
        config(k)
    assert plugincheck.missing(repo, plugincheck.repo_agent_plugins(repo)) == []


def test_a_project_install_for_a_parent_folder_does_not_count(config, repo):
    """#1345: installed for the parent folder only, the plugin was not loaded in the repo."""
    config("svc@sdlc-foundry", "project", repo.parent)
    config("shared@sdlc-foundry", "project", repo)
    config("svc-java@sdlc-foundry")
    assert plugincheck.missing(repo, plugincheck.repo_agent_plugins(repo)) == ["svc@sdlc-foundry"]


def test_a_project_install_of_the_main_checkout_counts_in_its_worktree(config, repo, tmp_path):
    git(repo, "worktree", "add", "-q", str(tmp_path / "wt"))
    config("svc@sdlc-foundry", "project", repo)
    assert plugincheck.missing(tmp_path / "wt", ["svc@sdlc-foundry"]) == []


def test_a_plugin_dir_counts(config, repo, tmp_path, monkeypatch):
    d = tmp_path / "pd"
    (d / ".claude-plugin").mkdir(parents=True)
    (d / ".claude-plugin" / "plugin.json").write_text('{"name": "svc"}')
    monkeypatch.setenv("CPLAT_PLUGIN_DIRS", str(d))
    config("shared@sdlc-foundry")
    assert plugincheck.missing(repo, ["svc@sdlc-foundry", "shared@sdlc-foundry"]) == []


def test_without_an_install_record_nothing_is_reported(tmp_path, monkeypatch, repo):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "none"))
    monkeypatch.delenv("CPLAT_PLUGIN_CHECK", raising=False)
    assert plugincheck.missing(repo, ["svc@sdlc-foundry"]) is None
    assert doctor.check_repo_plugins(repo) == []


def test_ready_names_the_missing_plugin_and_the_restart(config, repo):  # #1342
    config("svc@sdlc-foundry")
    config("shared@sdlc-foundry")
    ok, lines = plugincheck.ready(repo, clean=False)
    assert not ok
    text = "\n".join(lines)
    assert "svc-java@sdlc-foundry" in text and "claude plugin install svc-java@sdlc-foundry" in text
    assert "new Claude Code session" in text


def test_ship_start_refuses_before_any_state_when_an_agent_plugin_is_missing(config, repo):  # #1342
    config("svc@sdlc-foundry")
    with pytest.raises(ship.PlatformError) as e:
        ship._plugins_ready(repo)
    assert "svc-java@sdlc-foundry" in str(e.value) and "claude plugin install" in e.value.hint


def test_clean_restores_a_reformatted_settings_file(repo):  # #1341
    data = json.loads((repo / ".claude" / "settings.json").read_text())
    reordered = dict(reversed(list(data.items())))
    (repo / ".claude" / "settings.json").write_text(json.dumps(reordered))
    ok, lines = plugincheck.ready(repo, clean=True)
    assert ok, lines
    assert any(ln.startswith("restored .claude/settings.json") for ln in lines)
    assert subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True).stdout == ""


def test_clean_names_a_settings_file_whose_content_changed(repo):  # #1345
    data = json.loads((repo / ".claude" / "settings.json").read_text())
    data["enabledPlugins"]["web@sdlc-foundry"] = True
    (repo / ".claude" / "settings.json").write_text(json.dumps(data))
    (repo / "notes.txt").write_text("x")
    ok, lines = plugincheck.ready(repo, clean=True)
    assert not ok
    dirty = next(ln for ln in lines if ln.startswith("working tree not clean"))
    assert ".claude/settings.json" in dirty and "notes.txt" in dirty


def test_doctor_warns_about_enabled_plugins_not_installed_here(config, repo):  # #1345
    config("svc@sdlc-foundry")
    config("svc-java@sdlc-foundry")
    config("shared@sdlc-foundry", "project", repo.parent)
    rows = doctor.check_repo_plugins(repo)
    assert [r["status"] for r in rows] == [doctor.WARN]
    assert "api@sdlc-foundry" in rows[0]["detail"] and "shared@sdlc-foundry" in rows[0]["detail"]
    assert "claude plugin install api@sdlc-foundry" in rows[0]["fix"]


def test_component_new_lists_the_shape_plugins_and_marks_the_missing(config, tmp_path):  # #1339
    config("svc@sdlc-foundry")
    req = newsvc.resolve(["my-lib", "a lib", "--type", "library", "--lang", "java", "--no-github", "--system", "acme/x-gitops",
                          "--org", "acme", "--dir", str(tmp_path)])
    first = newsvc.plan(req).will_do[0]
    assert first.startswith("WARNING: plugins this shape needs:")
    assert "svc-java (NOT INSTALLED)" in first and "claude plugin install svc-java@sdlc-foundry" in first
    assert "svc (NOT INSTALLED)" not in first


def test_component_new_next_starts_with_a_new_session_in_the_repo(tmp_path):  # #1340
    req = newsvc.resolve(["my-lib", "a lib", "--type", "library", "--lang", "java", "--no-github", "--system", "acme/x-gitops",
                          "--org", "acme", "--dir", str(tmp_path)])
    newsvc.plan(req)
    steps = newsvc._next_steps(req)
    assert steps[0].startswith(f"open Claude Code in {req['target']}")


def test_shape_plugins_cover_template_and_agents():
    keys = plugincheck.shape_plugins("library-java")
    assert {"svc-java@sdlc-foundry", "svc@sdlc-foundry", "shared@sdlc-foundry", "component@sdlc-foundry"} <= set(keys)
    assert Path(plugincheck.PLATFORM_ROOT / "templates" / "library-java").is_dir()


def test_doctor_moves_what_this_repo_needs_out_of_the_not_installed_pass(config, repo, monkeypatch):  # #1339
    config("svc@sdlc-foundry")
    monkeypatch.setattr(doctor, "check_plugins", lambda: [doctor.check(doctor.OK, "plugins not installed",
                                                                         "svc-java, web (install the ones your shapes need)")])
    rows = {r["name"]: r for r in doctor.plugin_rows(repo)}
    assert rows["plugins for this repo"]["status"] == doctor.WARN
    assert rows["plugins not installed"]["detail"].startswith("web (")


def test_project_install_for_another_folder_is_named_1888(config, repo, tmp_path):
    """#1888: a missing plugin with a project install for another folder says so; the fix stays the user install."""
    config("svc-java@sdlc-foundry", "project", tmp_path / "work")
    config("svc@sdlc-foundry", "local", tmp_path / "work")
    gone = plugincheck.missing(repo, ["svc-java@sdlc-foundry", "svc@sdlc-foundry", "shared@sdlc-foundry"])
    note = plugincheck.elsewhere_note(repo, gone)
    assert "a project install does not count for other repos" in note
    assert str(tmp_path / "work") in note and "svc-java" in note and "shared" not in note
    assert "installed only for" in newsvc.plugins_line(["svc-java@sdlc-foundry"], ["svc-java@sdlc-foundry"], repo)
    assert "installed only for" in "; ".join(plugincheck.ready(repo, False)[1])
    assert "installed only for" in doctor.check_repo_plugins(repo)[0]["detail"]
    assert plugincheck.elsewhere_note(repo, ["shared@sdlc-foundry"]) == ""
