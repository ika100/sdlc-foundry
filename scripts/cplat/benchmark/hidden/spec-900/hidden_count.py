"""Hidden tests of the benchmark tasks `build` and `ship` (spec 286): the criteria of spec 900, `GET /todos/count`, over HTTP."""
from __future__ import annotations

import uuid

import pytest


def add(client, *titles):
    made = [client.post("/todos", json={"title": t}) for t in titles]
    assert [r.status_code for r in made] == [201] * len(titles)
    return [r.json() for r in made]


def test_count_is_three_for_three_todos(client):  # AC-900.1
    add(client, "one", "two", "three")
    r = client.get("/todos/count")
    assert r.status_code == 200
    assert r.json() == {"count": 3}
    assert r.headers["Content-Type"].split(";")[0] == "application/json"


def test_count_is_zero_without_todos(client):  # AC-900.2
    r = client.get("/todos/count")
    assert r.status_code == 200
    assert r.json() == {"count": 0}


def test_count_includes_done_todos_and_leaves_out_deleted_ones(client):  # AC-900.1: how many todos exist
    first, second, _ = add(client, "one", "two", "three")
    assert client.patch(f"/todos/{first['id']}", json={"done": True}).status_code == 200
    assert client.delete(f"/todos/{second['id']}").status_code == 204
    assert client.get("/todos/count").json() == {"count": 2}


@pytest.mark.parametrize(("method", "body"), [("PATCH", {"done": True}), ("DELETE", None)])
def test_count_is_an_unknown_id_for_patch_and_delete(client, method, body):  # AC-900.3
    r = client.request(method, "/todos/count", json=body)
    unknown = client.request(method, f"/todos/{uuid.uuid4()}", json=body)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "todo_not_found"
    assert (r.status_code, r.json()) == (unknown.status_code, unknown.json())


def test_the_existing_endpoints_are_as_before(client):  # AC-900.3
    (todo,) = add(client, "one")
    assert client.get("/todos").json() == [todo]
    r = client.patch(f"/todos/{todo['id']}", json={"done": True})
    assert (r.status_code, r.json()) == (200, {**todo, "done": True})
    assert client.delete(f"/todos/{todo['id']}").status_code == 204
    r = client.get("/todos")
    assert (r.status_code, r.json()) == (200, [])
