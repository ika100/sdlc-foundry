"""Spec 259 acceptance tests, the Python template (AC-259.8): the image holds the migration files and the configuration, and the repo's CI
starts the image once with `alembic upgrade head` against a test database.

Contract: design.md, section "Python template". The template's `Dockerfile` and `.github/workflows/ci.yml` are Jinja files
(`_templates_suffix: ""`): each test renders them with the answers of a repo (`needs_migrations`, `needs_database`) and checks the
rendered file, so that the condition is tested and not the wording of the source. A test names its criterion in a `# AC-259.n` comment."""
import re
from pathlib import Path

import yaml

from system_fixtures import copier_render

TPL = Path(__file__).resolve().parents[2] / "templates" / "service-python"
SHA256 = re.compile(r"@sha256:[0-9a-f]{64}$")
_CACHE: dict[tuple[bool, str], Path] = {}


def repo(migrations: bool, database: str, tmp_path_factory) -> Path:
    """The template rendered by copier with the answers of a repo (once per combination and process)."""
    key = (migrations, database)
    if key not in _CACHE:
        _CACHE[key] = copier_render(TPL, tmp_path_factory.mktemp(f"py-{migrations}-{database}") / "todo-api", project_name="todo-api", module_name="todo_api",
                                    description="d", github_org="acme", needs_migrations=str(migrations).lower(), needs_database=database)
    return _CACHE[key]


def ci(migrations: bool, database: str, tmp_path_factory) -> dict:
    return yaml.safe_load((repo(migrations, database, tmp_path_factory) / ".github" / "workflows" / "ci.yml").read_text())


def runtime_copies(migrations: bool, tmp_path_factory) -> list[str]:
    docker = (repo(migrations, "postgres", tmp_path_factory) / "Dockerfile").read_text().split("AS runtime", 1)[1]
    return [ln for ln in docker.splitlines() if ln.startswith("COPY ")]


# ---------------- the image ----------------

def test_the_image_copies_the_migrations_and_alembic_ini_only_with_needs_migrations_ac_259_8(tmp_path_factory):  # AC-259.8
    with_m, without = runtime_copies(True, tmp_path_factory), runtime_copies(False, tmp_path_factory)
    assert any(re.match(r"COPY\s+(--chown=app:app\s+)?alembic\.ini\s+\./?$", ln) for ln in with_m), with_m
    assert any(re.match(r"COPY\s+(--chown=app:app\s+)?migrations\s+\./migrations/?$", ln) for ln in with_m), with_m
    assert not [ln for ln in without if "alembic.ini" in ln or "migrations" in ln], without


# ---------------- the CI job ----------------

COMBOS = [(True, "postgres", True), (True, "none", True), (True, "mysql", False), (False, "postgres", False)]


def test_the_migrate_image_job_and_its_gate_exist_only_for_postgres_compatible_migrations_ac_259_8(tmp_path_factory):  # AC-259.8
    """Every combination in one test: the repos without the job keep their workflow, the repos with it publish only after it passed."""
    for migrations, database, expected in COMBOS:
        workflow = ci(migrations, database, tmp_path_factory)
        assert ("migrate-image" in workflow["jobs"]) is expected, (migrations, database)
        needs = workflow["jobs"]["docker-publish"]["needs"]
        needs = [needs] if isinstance(needs, str) else needs
        assert ("migrate-image" in needs) is expected, (migrations, database, needs)
        assert {"quality", "test", "security", "docker"} <= set(needs), "the publish gate keeps its needs"


def test_the_migrate_image_job_runs_the_built_image_against_postgres_ac_259_8(tmp_path_factory):  # AC-259.8
    job = ci(True, "postgres", tmp_path_factory)["jobs"].get("migrate-image")
    assert job, "the job exists for a repo with migrations on postgres"
    services = job["services"]
    pg = [s for name, s in services.items() if "postgres" in name or "postgres" in s["image"]]
    assert pg, "a postgres service container"
    assert SHA256.search(pg[0]["image"]) and ":" in pg[0]["image"].split("@")[0].rsplit("/", 1)[-1], "a pinned tag@sha256 image"
    assert "--health-cmd" in pg[0].get("options", ""), "health-checked, so the job waits for the database"
    steps = job["steps"]
    build = [s for s in steps if str(s.get("uses", "")).startswith("docker/build-push-action")]
    assert build and build[0]["with"].get("load") in (True, "true") and build[0]["with"].get("push") in (False, "false"), "builds the image into the runner, no push"
    run = [s for s in steps if "alembic upgrade head" in str(s.get("run", ""))]
    assert len(run) == 1, "the job starts the image once with the migration command"
    assert "DATABASE_URL" in run[0]["run"] and "docker run" in run[0]["run"]
    assert "|| true" not in run[0]["run"] and not run[0].get("continue-on-error") and not job.get("continue-on-error"), "a non-zero exit fails the job"
