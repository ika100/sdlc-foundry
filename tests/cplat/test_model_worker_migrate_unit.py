"""Unit tests of the model's worker and migrate fields (spec 259, task t2): parsing edges and the worker smoke skip."""
import pytest
import yaml

import smoke
from support258 import built, doc_with_job
from system_fixtures import mod, write_system

model = mod("model")


def doc_with_worker(**entry) -> dict:
    doc = doc_with_job()
    doc["components"]["jobs"] = {"type": "service", "lang": "python", "repo": "acme/jobs", "image": "ghcr.io/acme/jobs",
                                 "port": "none", "instances": {"dev": {}}, **entry}
    return doc


def test_no_url_reason_of_a_worker_scheduled_and_http_component():
    m = built(doc_with_worker())
    assert m.no_url_reason("jobs") == "worker"
    assert m.no_url_reason("report") == "scheduled"
    assert m.no_url_reason("api") is None
    assert m.component("jobs").worker is True
    assert m.component("api").worker is False


def test_a_numeric_port_is_not_a_worker():
    assert built(doc_with_worker(port=8080)).component("jobs").worker is False


def test_migrate_parses_a_list_of_strings():
    assert built(doc_with_worker(migrate=["alembic", "upgrade", "head"])).component("jobs").migrate == ("alembic", "upgrade", "head")


@pytest.mark.parametrize("value", ["alembic upgrade head", [], ["a", 1], 5, None])
def test_a_malformed_migrate_is_empty(value):
    assert built(doc_with_worker(migrate=value)).component("jobs").migrate == ()


def test_a_missing_migrate_is_empty():
    assert built(doc_with_worker()).component("jobs").migrate == ()


def test_migrate_job_name():
    assert model.migrate_job_name("api") == "api-migrate"
    long = "a" * 54 + "-" + "b" * 20
    assert model.migrate_job_name(long) == "a" * 54 + "-migrate"
    assert len(model.migrate_job_name("x" * 100)) == 55 + len("-migrate")


def test_dev_url_of_a_worker_is_the_skip_line(tmp_path, monkeypatch):
    write_system(tmp_path, doc_with_worker())
    monkeypatch.setattr(smoke, "_slug", lambda repo: "acme/jobs")
    monkeypatch.setattr(smoke, "_app_dirs", lambda slug, repo, **kw: (["shop"], ""))
    monkeypatch.setattr(smoke, "_read", lambda slug, path, repo: yaml.safe_load((tmp_path / path).read_text()) if (tmp_path / path).is_file() else None)
    assert smoke.dev_url(tmp_path, ["acme/shop-gitops"], "jobs") == (None, "jobs: no URL (worker), smoke skipped")
