"""Spec 259 acceptance tests, `cplat component set --migrate` and the slash commands (AC-259.8).

Contract: design.md, section "cplat component add / set". The world is the one of the spec 114 command tests: a hand-built gitops-app
checkout with the real renderer and `gh` faked. A test names its criterion in a `# AC-259.n` comment."""
import re
import subprocess

import pytest
import yaml

import compose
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


# ---------------- add: a repo created with migrations ----------------

PY_ANSWERS = "_src_path: gh:ika100/sdlc-foundry/templates/service-python\nport: 8000\nneeds_migrations: true\nneeds_database: postgres\n"
MIGRATE = ["alembic", "upgrade", "head"]
CRON = "0 3 * * *"


@pytest.fixture()
def migrating_repo(gitops5, capsys):
    """The component repo acme/todo-api was created with `needs_migrations: true` (its `.copier-answers.yml`), and the system has a database."""
    compose.gh.files[("acme/todo-api", ".copier-answers.yml")] = PY_ANSWERS
    assert call("resource", "add", "postgres", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    commit(gitops5)
    return gitops5


def test_add_with_a_database_in_uses_writes_migrate_and_renders_the_job_ac_259_8(migrating_repo, capsys):  # AC-259.8
    code, _, err = call("component", "add", "todo-api", "--uses", "postgres", "--repo-dir", migrating_repo, capsys=capsys)
    assert code == 0, err
    c = sysdoc(migrating_repo)["components"]["todo-api"]
    assert c["uses"] == ["postgres"] and c.get("migrate") == MIGRATE
    assert (migrating_repo / APP / "overlays/dev/todo-api/migrate-job.yaml").is_file()


def test_add_without_a_database_writes_no_migrate_and_says_what_to_do_next_ac_259_8(migrating_repo, capsys):  # AC-259.8
    code, out, err = call("component", "add", "todo-api", "--repo-dir", migrating_repo, capsys=capsys)
    assert code == 0, err
    c = sysdoc(migrating_repo)["components"]["todo-api"]
    assert "migrate" not in c
    assert 'todo-api has migrations: once it uses a database run component set todo-api --uses <db> --migrate "alembic upgrade head"' in out + err


def test_add_for_a_repo_without_migrations_writes_no_migrate_and_no_hint_ac_259_8(gitops5, capsys):  # AC-259.8  (the old answers file has no needs_migrations)
    assert call("resource", "add", "postgres", "--repo-dir", gitops5, capsys=capsys)[0] == 0
    commit(gitops5)
    code, out, err = call("component", "add", "todo-api", "--uses", "postgres", "--repo-dir", gitops5, capsys=capsys)
    assert code == 0, err
    assert "migrate" not in sysdoc(gitops5)["components"]["todo-api"] and "has migrations" not in out + err
    commit(gitops5)
    code, _, err = call("component", "set", "todo-api", "--migrate", "alembic upgrade head", "--repo-dir", gitops5, capsys=capsys)
    assert code == 0, f"set --migrate works for any component that uses a database: {err}"
    assert sysdoc(gitops5)["components"]["todo-api"]["migrate"] == MIGRATE


def test_add_with_a_schedule_never_writes_migrate_ac_259_8(migrating_repo, capsys):  # AC-259.8
    code, out, err = call("component", "add", "todo-api", "--schedule", CRON, "--uses", "postgres", "--repo-dir", migrating_repo, capsys=capsys)
    assert code == 0, err
    c = sysdoc(migrating_repo)["components"]["todo-api"]
    assert c["schedule"] == CRON and "migrate" not in c
    commit(migrating_repo)
    assert call("component", "set", "todo-api", "--migrate", "alembic upgrade head", "--repo-dir", migrating_repo, capsys=capsys)[0] == 1, "set refuses it too (a scheduled component has no rollout)"


def test_add_dry_run_names_the_migrate_command_in_the_plan_ac_259_8(migrating_repo, capsys):  # AC-259.8
    before = files(migrating_repo)
    code, out, err = call("component", "add", "todo-api", "--uses", "postgres", "--dry-run", "--repo-dir", migrating_repo, capsys=capsys)
    assert code == 0, err
    line = next((ln for ln in out.splitlines() if "add todo-api (service/python)" in ln), "")
    assert line, f"the plan has an add line: {out}"
    assert ', migrate "alembic upgrade head"' in line
    assert files(migrating_repo) == before


def test_an_old_renderer_gets_the_update_hint_and_the_tree_is_restored_ac_259_8(migrating_repo, capsys):  # AC-259.8
    got = subprocess.run(["git", "show", "158fbdc1:templates/gitops-app/scripts/render.py"], cwd=ROOT, capture_output=True, text=True)
    if got.returncode != 0:
        pytest.fail(f"commit 158fbdc1 is not available in this checkout ({got.stderr.strip()}): fetch the full history")
    (migrating_repo / "scripts" / "render.py").write_text(got.stdout)
    commit(migrating_repo)
    before = files(migrating_repo)
    code, _, err = call("component", "add", "todo-api", "--uses", "postgres", "--repo-dir", migrating_repo, capsys=capsys)
    assert code == 1
    assert "the repo's render.py predates migrations before rollout: run /platform:update first" in err
    assert files(migrating_repo) == before, "a failed render restores the tree"


# ---------------- the slash commands (structure: the flag is listed) ----------------

def test_the_set_command_lists_the_migrate_flag_ac_259_8():  # AC-259.8
    body = (ROOT / "plugins/component/commands/set.md").read_text()
    description = re.search(r'(?m)^description:.*$', body).group(0)
    assert "--migrate" in description
