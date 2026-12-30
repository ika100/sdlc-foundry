"""Fixtures of the graded tests: the service on its own Postgres, reached over HTTP only.

`postgres_url` shadows the fixture of the sample's own conftest, so one database serves both.
The tests use nothing of the sample's code but `todo_api.main.create_app(database_url=...)`.
"""
from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    """TEST_DATABASE_URL, else a postgres:17-alpine container for the whole run."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgres:17-alpine", driver=None) as container:
        yield container.get_connection_url()


def drop_todos(url: str) -> None:
    import psycopg

    with psycopg.connect(url, autocommit=True, connect_timeout=5) as conn:
        conn.execute("DROP TABLE IF EXISTS todos")


@pytest.fixture()
def database_url(postgres_url: str) -> str:
    """A database that has never been used by any version of the service."""
    drop_todos(postgres_url)
    return postgres_url


@contextmanager
def _running(url: str) -> Iterator[TestClient]:
    from todo_api.main import create_app

    with TestClient(create_app(database_url=url)) as c:
        yield c


@pytest.fixture()
def restart(database_url: str) -> Callable[[], AbstractContextManager[TestClient]]:
    """Start a fresh instance of the version under test on the same database."""
    return lambda: _running(database_url)


@pytest.fixture()
def api(database_url: str) -> Iterator[TestClient]:
    with _running(database_url) as c:
        yield c
