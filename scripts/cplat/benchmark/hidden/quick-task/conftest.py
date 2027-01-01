"""Fixtures of the hidden tests (spec 286): the sample's app over HTTP in this process, on a real and empty Postgres per test.

Self-contained on purpose: a benchmark session may change the sample's own test fixtures, so nothing is taken from them."""
from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """TEST_DATABASE_URL, else a throwaway Postgres container, as the sample's CI and its own tests do it."""
    given = os.environ.get("TEST_DATABASE_URL")
    if given:
        yield given
        return
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgres:17-alpine", driver=None) as container:
        yield container.get_connection_url()


@pytest.fixture()
def client(database_url: str) -> Iterator[TestClient]:
    from todo_api.main import create_app

    with psycopg.connect(database_url, autocommit=True, connect_timeout=5) as conn:
        conn.execute("DROP TABLE IF EXISTS todos")
    with TestClient(create_app(database_url=database_url)) as c:
        yield c
