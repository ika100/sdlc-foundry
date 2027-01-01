"""Hidden tests of the benchmark task `quick-task` (spec 286): `GET /todos` answers with `Cache-Control: no-store`, nothing else changes."""
from __future__ import annotations


def test_the_empty_list_is_sent_with_no_store(client):
    r = client.get("/todos")
    assert r.status_code == 200
    assert r.headers.get("Cache-Control") == "no-store"


def test_a_list_with_todos_is_sent_with_no_store(client):
    assert client.post("/todos", json={"title": "Buy milk"}).status_code == 201
    r = client.get("/todos")
    assert r.status_code == 200
    assert r.headers.get("Cache-Control") == "no-store"


def test_status_type_and_body_of_the_list_are_as_before(client):
    r = client.get("/todos")
    assert (r.status_code, r.json()) == (200, [])
    created = [client.post("/todos", json={"title": t}).json() for t in ("one", "two")]
    r = client.get("/todos")
    assert r.status_code == 200
    assert r.headers["Content-Type"].startswith("application/json")
    assert r.json() == created
    assert [set(t) for t in r.json()] == [{"id", "title", "done", "created_at"}] * 2
