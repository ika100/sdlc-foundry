"""Unit tests of the Python template's migration support (spec 259, t3): rendered Dockerfile, ci.yml, CLAUDE.md and pyproject.toml."""
from pathlib import Path

from system_fixtures import copier_render

TPL = Path(__file__).resolve().parents[2] / "templates" / "service-python"
_CACHE: dict[tuple[bool, str], Path] = {}


def repo(migrations: bool, database: str, tmp_path_factory) -> Path:
    key = (migrations, database)
    if key not in _CACHE:
        _CACHE[key] = copier_render(TPL, tmp_path_factory.mktemp(f"u-{migrations}-{database}") / "todo-api", project_name="todo-api", module_name="todo_api",
                                    description="d", github_org="acme", needs_migrations=str(migrations).lower(), needs_database=database)
    return _CACHE[key]


def text(migrations: bool, database: str, name: str, tmp_path_factory) -> str:
    return (repo(migrations, database, tmp_path_factory) / name).read_text()


def test_the_dockerfile_copies_the_migration_files_after_the_sources(tmp_path_factory):
    docker = text(True, "postgres", "Dockerfile", tmp_path_factory)
    assert ("COPY --from=builder --chown=app:app /app/src /app/src\n"
            "COPY --chown=app:app alembic.ini ./\n"
            "COPY --chown=app:app migrations ./migrations\n\nENV PATH=") in docker


def test_without_migrations_the_files_keep_their_layout(tmp_path_factory):
    docker = text(False, "postgres", "Dockerfile", tmp_path_factory)
    assert "COPY --from=builder --chown=app:app /app/src /app/src\n\nENV PATH=" in docker
    assert "alembic" not in docker and "migrations" not in docker
    ci = text(False, "postgres", ".github/workflows/ci.yml", tmp_path_factory)
    assert "retention-days: 1\n\n  main-ci:" in ci
    assert "    needs: [quality, test, security, ci-extra, docker]\n" in ci
    assert "migrate" not in ci
    claude = text(False, "postgres", "CLAUDE.md", tmp_path_factory)
    assert "alembic upgrade head" not in claude


def test_the_migrate_image_job_runs_the_image_once_and_publish_waits_for_it(tmp_path_factory):
    ci = text(True, "postgres", ".github/workflows/ci.yml", tmp_path_factory)
    assert "retention-days: 1\n\n  migrate-image:" in ci
    assert "migrate-image:ci alembic upgrade head" in ci
    assert ci.count("docker run") == 1
    assert "postgresql://postgres@127.0.0.1:5432/postgres" in ci
    assert "    needs: [quality, test, security, ci-extra, docker, migrate-image]\n" in ci
    assert "postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325" in ci


def test_mysql_gets_no_job_and_no_publish_dependency(tmp_path_factory):
    ci = text(True, "mysql", ".github/workflows/ci.yml", tmp_path_factory)
    assert "migrate-image" not in ci
    assert "    needs: [quality, test, security, ci-extra, docker]\n" in ci


def test_the_claude_md_explains_the_cluster_migration_only_with_migrations(tmp_path_factory):
    claude = text(True, "postgres", "CLAUDE.md", tmp_path_factory)
    assert "runs `alembic upgrade head` in the cluster before each rollout" in claude


def test_psycopg2_binary_is_a_dependency_for_migrations_without_a_database(tmp_path_factory):
    assert "psycopg2-binary>=2.9" in text(True, "none", "pyproject.toml", tmp_path_factory)
    assert "psycopg2-binary" not in text(False, "none", "pyproject.toml", tmp_path_factory)
