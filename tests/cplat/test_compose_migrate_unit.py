"""Unit tests for `component add` writing `migrate` and `component set --migrate` (spec 259 t8): the branches around the acceptance tests."""
import pytest
import yaml

import compose
import cplat
from system_fixtures import files
from test_commands_114 import APP, commit, gitops5, sysdoc  # noqa: F401  (gitops5 is a fixture)

ANSWERS = "_src_path: gh:ika100/sdlc-foundry/templates/service-python\nport: 8000\nneeds_migrations: {flag}\n"


def call(*argv, capsys):
    try:
        code = cplat.main([*map(str, argv)])
    except SystemExit as e:
        code = e.code
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def with_database(repo, capsys):
    assert call("resource", "add", "postgres", "--repo-dir", repo, capsys=capsys)[0] == 0
    commit(repo)


def test_add_with_a_database_writes_migrate(gitops5, capsys):
    compose.gh.files[("acme/todo-api", ".copier-answers.yml")] = ANSWERS.format(flag="true")
    with_database(gitops5, capsys)
    assert call("component", "add", "todo-api", "--uses", "postgres", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    assert sysdoc(gitops5)["components"]["todo-api"]["migrate"] == ["alembic", "upgrade", "head"]


def test_add_without_a_database_hints_the_next_step(gitops5, capsys):
    compose.gh.files[("acme/todo-api", ".copier-answers.yml")] = ANSWERS.format(flag="true")
    code, out, err = call("component", "add", "todo-api", "--repo-dir", gitops5, capsys=capsys)
    assert code == 0, err
    assert "migrate" not in sysdoc(gitops5)["components"]["todo-api"]
    assert "todo-api has migrations" in out + err


def test_add_with_needs_migrations_false_writes_nothing(gitops5, capsys):
    compose.gh.files[("acme/todo-api", ".copier-answers.yml")] = ANSWERS.format(flag="false")
    with_database(gitops5, capsys)
    code, out, err = call("component", "add", "todo-api", "--uses", "postgres", "--repo-dir", gitops5, capsys=capsys)
    assert code == 0, err
    assert "migrate" not in sysdoc(gitops5)["components"]["todo-api"] and "has migrations" not in out + err


def test_set_migrate_then_off(gitops5, capsys):
    with_database(gitops5, capsys)
    assert call("component", "add", "todo-api", "--uses", "postgres", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    commit(gitops5)
    assert call("component", "set", "todo-api", "--migrate", "flyway  migrate", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    assert sysdoc(gitops5)["components"]["todo-api"]["migrate"] == ["flyway", "migrate"]
    commit(gitops5)
    assert call("component", "set", "todo-api", "--migrate", "off", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    assert "migrate" not in sysdoc(gitops5)["components"]["todo-api"]


@pytest.mark.parametrize("argv, message", [
    (["add", "todo-api", "--migrate", "x y"], "--migrate applies to component set only"),
    (["remove", "todo-api", "--migrate", "x y"], "--migrate applies to component set only"),
    (["set", "todo-api", "--migrate", " "], "--migrate needs a command, or off"),
    (["set", "todo-api", "--instance", "dev", "--migrate", "x y"], "--instance takes exactly one of"),
])
def test_refusals_leave_the_tree_untouched(gitops5, capsys, argv, message):
    before = files(gitops5)
    code, _, err = call("component", *argv, "--repo-dir", gitops5, capsys=capsys)
    assert code != 0 and message in err, err
    assert files(gitops5) == before


def test_a_failed_render_restores_the_tree(gitops5, capsys):
    assert call("component", "add", "todo-api", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    commit(gitops5)
    before = files(gitops5)
    code, _, err = call("component", "set", "todo-api", "--migrate", "alembic upgrade head", "--repo-dir", gitops5, capsys=capsys)
    assert code == 1 and "database" in err
    assert files(gitops5) == before


def test_an_old_renderer_error_gets_the_update_hint(gitops5, capsys, monkeypatch):
    def old_render(repo):
        raise compose.PlatformError("render failed: unknown key 'migrate'")
    assert call("component", "add", "todo-api", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    commit(gitops5)
    monkeypatch.setattr(compose.gitops, "render", old_render)
    code, _, err = call("component", "set", "todo-api", "--migrate", "alembic upgrade head", "--repo-dir", gitops5, capsys=capsys)
    assert code == 1 and "run /platform:update first" in err
    assert yaml.safe_load((gitops5 / APP / "system.yaml").read_text())["components"]["todo-api"].get("migrate") is None
