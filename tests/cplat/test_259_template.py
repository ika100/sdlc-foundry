"""Spec 259 acceptance tests, the Python template (AC-259.8): the image holds the migration files and the configuration, and the repo's CI
starts the image once with `alembic upgrade head` against a test database.

Contract: design.md, section "Python template". The template files are Jinja sources: the tests read their text and check that each
piece sits under the `needs_migrations` condition. A test names its criterion in a `# AC-259.n` comment."""
import re
from pathlib import Path

TPL = Path(__file__).resolve().parents[2] / "templates" / "service-python"


def conditional(text: str, needle: str) -> bool:
    """`needle` sits inside a `{% if ... needs_migrations ... %}` block (the nearest open `if` before it mentions needs_migrations)."""
    pos = text.find(needle)
    if pos < 0:
        return False
    depth, cond = [], None
    for m in re.finditer(r"\{%-?\s*(if|elif|else|endif)\b([^%]*)%\}", text[:pos]):
        kind = m.group(1)
        if kind == "if":
            depth.append(m.group(2))
        elif kind == "endif" and depth:
            depth.pop()
        elif kind == "elif" and depth:
            depth[-1] = m.group(2)
    return any("needs_migrations" in d for d in depth)


def test_the_image_copies_the_migrations_and_alembic_ini_only_with_needs_migrations_ac_259_8():  # AC-259.8
    text = (TPL / "Dockerfile").read_text()
    runtime = text.split("AS runtime", 1)[1]
    for line in ("COPY --chown=app:app alembic.ini ./", "COPY --chown=app:app migrations ./migrations"):
        assert line in runtime, line
        assert conditional(runtime, line), f"{line} must sit under needs_migrations"


def test_the_image_keeps_a_read_only_root_working_ac_259_8():  # AC-259.8  (guard: already true, must stay)
    text = (TPL / "Dockerfile").read_text()
    assert "PYTHONDONTWRITEBYTECODE=1" in text and "WORKDIR /app" in text.split("AS runtime", 1)[1]


def test_ci_has_a_migrate_image_job_against_postgres_ac_259_8():  # AC-259.8
    ci = (TPL / ".github" / "workflows" / "ci.yml").read_text()
    assert "migrate-image:" in ci
    job = ci.split("  migrate-image:", 1)[1].split("\n  docker-publish:", 1)[0]
    assert "needs: changes" in job and "postgres" in job and "POSTGRES_HOST_AUTH_METHOD: trust" in job
    assert "load: true" in job and "push: false" in job
    assert "docker run --rm --read-only --network host" in job
    assert "DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres" in job and "alembic upgrade head" in job


def test_the_migrate_image_job_renders_only_for_postgres_migrations_ac_259_8():  # AC-259.8
    ci = (TPL / ".github" / "workflows" / "ci.yml").read_text()
    assert "  migrate-image:" in ci, "the job exists"
    before = ci[:ci.index("  migrate-image:")]
    assert conditional(ci, "  migrate-image:"), "the job sits under a needs_migrations condition"
    opens = re.findall(r"\{%-?\s*if\b([^%]*)%\}", before)
    assert any("needs_migrations" in o and "mysql" in o for o in opens), "and not for mysql"


def test_docker_publish_waits_for_the_migrate_image_job_ac_259_8():  # AC-259.8
    ci = (TPL / ".github" / "workflows" / "ci.yml").read_text()
    publish = ci.split("\n  docker-publish:", 1)[1]
    needs = re.search(r"needs:.*?(?=\n    \w)", publish, re.S).group(0)
    assert "migrate-image" in needs
