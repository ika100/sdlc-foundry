"""Spec 259 acceptance tests, `cplat component set --migrate` and the slash commands (AC-259.8).

Contract: design.md, section "cplat component add / set". The world is the one of the spec 114 command tests: a hand-built gitops-app
checkout with the real renderer and `gh` faked. A test names its criterion in a `# AC-259.n` comment."""
import re

import pytest
import yaml

import cplat
from system_fixtures import ROOT, files
from test_commands_114 import APP, commit, gitops5, sysdoc  # noqa: F401  (gitops5 is a fixture)

STORE = {"name": "platform-secrets", "kind": "ClusterSecretStore"}


def call(*argv, capsys):
    try:
        code = cplat.main([*map(str, argv)])
    except SystemExit as e:
        code = e.code
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def write_doc(repo, doc) -> None:
    (repo / APP / "system.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    commit(repo)


@pytest.fixture()
def with_db(gitops5, capsys):
    """todo-api uses a database, so that a migration can render."""
    assert call("component", "add", "todo-api", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    doc = sysdoc(gitops5)
    doc.setdefault("secretStore", dict(STORE))
    doc["resources"] = {**(doc.get("resources") or {}), "todo-db": {"type": "database"}}
    doc["components"]["todo-api"]["uses"] = ["todo-db"]
    write_doc(gitops5, doc)
    return gitops5


def test_set_migrate_writes_the_split_command_and_renders_the_job_ac_259_8(with_db, capsys):  # AC-259.8
    code, _, err = call("component", "set", "todo-api", "--migrate", 'alembic -x "two words" upgrade head', "--repo-dir", with_db, capsys=capsys)
    assert code == 0, err
    assert sysdoc(with_db)["components"]["todo-api"]["migrate"] == ["alembic", "-x", "two words", "upgrade", "head"]
    assert (with_db / APP / "overlays/dev/todo-api/migrate-job.yaml").is_file()


def test_set_migrate_replaces_the_old_command_ac_259_8(with_db, capsys):  # AC-259.8
    assert call("component", "set", "todo-api", "--migrate", "alembic upgrade head", "--repo-dir", with_db, capsys=capsys)[0] == 0
    commit(with_db)
    assert call("component", "set", "todo-api", "--migrate", "flyway migrate", "--repo-dir", with_db, capsys=capsys)[0] == 0
    assert sysdoc(with_db)["components"]["todo-api"]["migrate"] == ["flyway", "migrate"]


def test_set_migrate_off_removes_the_key_and_the_job_ac_259_8(with_db, capsys):  # AC-259.8
    assert call("component", "set", "todo-api", "--migrate", "alembic upgrade head", "--repo-dir", with_db, capsys=capsys)[0] == 0
    commit(with_db)
    code, _, err = call("component", "set", "todo-api", "--migrate", "off", "--repo-dir", with_db, capsys=capsys)
    assert code == 0, err
    assert "migrate" not in sysdoc(with_db)["components"]["todo-api"]
    assert not (with_db / APP / "overlays/dev/todo-api/migrate-job.yaml").exists()


def test_set_migrate_dry_run_names_the_change_ac_259_8(with_db, capsys):  # AC-259.8
    before = files(with_db)
    code, out, err = call("component", "set", "todo-api", "--migrate", "alembic upgrade head", "--dry-run", "--repo-dir", with_db, capsys=capsys)
    assert code == 0, err
    assert 'set todo-api: migrate "alembic upgrade head"' in out
    assert files(with_db) == before


def test_an_empty_migrate_is_refused_ac_259_8(with_db, capsys):  # AC-259.8
    before = files(with_db)
    code, _, err = call("component", "set", "todo-api", "--migrate", "", "--repo-dir", with_db, capsys=capsys)
    assert code == 1 and "--migrate needs a command, or off" in err, err
    assert files(with_db) == before


def test_migrate_without_a_database_restores_the_tree_ac_259_8(gitops5, capsys):  # AC-259.8
    assert call("component", "add", "todo-api", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    commit(gitops5)
    before = files(gitops5)
    code, _, err = call("component", "set", "todo-api", "--migrate", "alembic upgrade head", "--repo-dir", gitops5, capsys=capsys)
    assert code == 1 and "migrate needs a database resource in uses" in err, err
    assert files(gitops5) == before


def test_migrate_with_an_instance_is_refused_ac_259_8(with_db, capsys):  # AC-259.8
    before = files(with_db)
    code, _, err = call("component", "set", "todo-api", "--instance", "dev", "--migrate", "alembic upgrade head", "--repo-dir", with_db, capsys=capsys)
    assert code == 1 and "--instance" in err, err
    assert files(with_db) == before


def test_migrate_is_a_flag_of_set_only_ac_259_8(gitops5, capsys):  # AC-259.8
    before = files(gitops5)
    code, _, err = call("component", "add", "todo-api", "--migrate", "alembic upgrade head", "--repo-dir", gitops5, capsys=capsys)
    assert code != 0 and "--migrate applies to component set only" in err, err
    assert files(gitops5) == before


# ---------------- the slash commands ----------------

def text(path: str) -> str:
    return (ROOT / path).read_text()


def test_the_set_command_passes_the_migrate_flag_ac_259_8():  # AC-259.8
    body = text("plugins/component/commands/set.md")
    assert "--migrate" in re.search(r'(?m)^description:.*$', body).group(0) and "--migrate off" in body


def test_the_add_command_writes_the_migrate_value_for_a_migrating_repo_ac_259_8():  # AC-259.8
    body = text("plugins/component/commands/add.md")
    assert "needs_migrations" in body and "migrate: [alembic, upgrade, head]" in body
