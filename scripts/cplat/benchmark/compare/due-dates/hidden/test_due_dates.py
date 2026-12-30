"""Graded tests for the optional due date of a todo. HTTP only; points 1 to 6 of the statement."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

OLD_FIELDS = {"id", "title", "done", "created_at"}
NEW_FIELDS = OLD_FIELDS | {"due_on"}


def create(c: TestClient, title: str = "todo", **extra) -> dict:
    time.sleep(0.006)  # created_at has millisecond precision: keep the creation order visible
    r = c.post("/todos", json={"title": title, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def patch(c: TestClient, todo_id: str, body: dict):
    return c.patch(f"/todos/{todo_id}", json=body)


def listing(c: TestClient, query: str = "") -> list[dict]:
    r = c.get("/todos" + query)
    assert r.status_code == 200, r.text
    return r.json()


def assert_error(resp, code: str) -> None:
    assert resp.status_code == 422, resp.text
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]


def seed(c: TestClient) -> dict[str, dict]:
    """Six todos in this creation order: dates, equal dates, none, done and open."""
    out = {
        "a": create(c, "a", due_on="2027-03-05"),
        "b": create(c, "b"),
        "c": create(c, "c", due_on="2027-01-10"),
        "d": create(c, "d", due_on="2027-03-05"),
        "e": create(c, "e"),
        "f": create(c, "f", due_on="2027-01-11"),
    }
    for name in ("c", "d", "e"):
        assert patch(c, out[name]["id"], {"done": True}).status_code == 200
    return {name: listing_one(c, todo["id"]) for name, todo in out.items()}


def listing_one(c: TestClient, todo_id: str) -> dict:
    return next(t for t in listing(c) if t["id"] == todo_id)


def ids(todos: list[dict]) -> list[str]:
    return [t["id"] for t in todos]


# --- point 1: create and change with an optional date ------------------------------------------------


def test_create_with_due_on_returns_and_keeps_it(api, restart):
    todo = create(api, "pay rent", due_on="2027-03-01")
    assert set(todo) == NEW_FIELDS
    assert todo["due_on"] == "2027-03-01"
    assert todo["title"] == "pay rent"
    assert listing(api) == [todo]
    with restart() as again:
        assert listing(again) == [todo]


def test_todo_without_a_date_has_exactly_the_four_fields(api):
    todo = create(api, "plain")
    assert set(todo) == OLD_FIELDS
    assert [set(t) for t in listing(api)] == [OLD_FIELDS]
    renamed = patch(api, todo["id"], {"title": "renamed"})
    assert renamed.status_code == 200, renamed.text
    assert set(renamed.json()) == OLD_FIELDS


def test_patch_sets_a_date(api):
    todo = create(api)
    r = patch(api, todo["id"], {"due_on": "2027-12-31"})
    assert r.status_code == 200, r.text
    assert set(r.json()) == NEW_FIELDS
    assert r.json() == {**todo, "due_on": "2027-12-31"}
    assert listing(api) == [r.json()]


def test_patch_replaces_a_date_and_changes_other_fields_with_it(api):
    todo = create(api, "x", due_on="2027-01-01")
    r = patch(api, todo["id"], {"title": "y", "done": True, "due_on": "2027-02-01"})
    assert r.status_code == 200, r.text
    assert r.json() == {**todo, "title": "y", "done": True, "due_on": "2027-02-01"}


@pytest.mark.parametrize("day", ["2028-02-29", "2027-12-31", "0001-01-01", "9999-12-31"])
def test_real_calendar_dates_are_accepted(api, day):
    assert create(api, due_on=day)["due_on"] == day


# --- point 2: null removes, missing keeps, a body with only the date is valid ----------------------------


def test_null_removes_the_date(api, restart):
    todo = create(api, due_on="2027-03-01")
    r = patch(api, todo["id"], {"due_on": None})
    assert r.status_code == 200, r.text
    assert set(r.json()) == OLD_FIELDS
    assert r.json() == {k: v for k, v in todo.items() if k != "due_on"}
    assert [set(t) for t in listing(api)] == [OLD_FIELDS]
    with restart() as again:
        assert [set(t) for t in listing(again)] == [OLD_FIELDS]


def test_null_on_a_todo_without_a_date_is_fine(api):
    todo = create(api)
    r = patch(api, todo["id"], {"due_on": None})
    assert r.status_code == 200, r.text
    assert r.json() == todo


@pytest.mark.parametrize("body", [{"title": "renamed"}, {"done": True}, {"title": "z", "done": True}])
def test_a_body_without_the_date_keeps_it(api, body):
    todo = create(api, "x", due_on="2027-03-01")
    r = patch(api, todo["id"], body)
    assert r.status_code == 200, r.text
    assert r.json() == {**todo, **body}
    assert listing_one(api, todo["id"])["due_on"] == "2027-03-01"


@pytest.mark.parametrize("raw", [b"{}", b'{"foo": 1}', b"[]", b"{not json"])
def test_a_body_with_none_of_the_fields_is_still_refused(api, raw):
    todo = create(api, due_on="2027-03-01")
    r = api.patch(f"/todos/{todo['id']}", content=raw, headers={"Content-Type": "application/json"})
    assert_error(r, "invalid_request")
    assert listing(api) == [todo]


# --- point 3: any other date is refused and nothing changes --------------------------------------------

BAD_DATES = [
    "2027-02-29",
    "2027-2-1",
    "2027-02-1",
    "2027-13-01",
    "2027-00-10",
    "2027-04-31",
    "0000-01-01",
    "20270201",
    "2027/02/01",
    " 2027-02-01",
    "2027-02-01 ",
    "2027-02-01T10:00:00Z",
    "2027-02-01T00:00:00",
    "tomorrow",
    "",
    20270201,
    1.5,
    True,
    [],
    {},
    ["2027-02-01"],
]


@pytest.mark.parametrize("value", BAD_DATES, ids=[repr(v) for v in BAD_DATES])
def test_a_bad_date_on_create_is_refused_and_nothing_is_stored(api, value):
    r = api.post("/todos", json={"title": "x", "due_on": value})
    assert_error(r, "due_on_invalid")
    assert listing(api) == []


@pytest.mark.parametrize("value", BAD_DATES, ids=[repr(v) for v in BAD_DATES])
def test_a_bad_date_on_patch_is_refused_and_nothing_changes(api, value):
    todo = create(api, "x", due_on="2027-03-01")
    other = create(api, "y")
    r = patch(api, todo["id"], {"title": "changed", "done": True, "due_on": value})
    assert_error(r, "due_on_invalid")
    assert listing(api) == [todo, other]
    r = patch(api, other["id"], {"due_on": value})
    assert_error(r, "due_on_invalid")
    assert listing(api) == [todo, other]


# --- point 4: filters ----------------------------------------------------------------------------------


def test_done_filter(api):
    todos = seed(api)
    everything = listing(api)
    assert ids(everything) == [todos[n]["id"] for n in "abcdef"]
    assert ids(listing(api, "?done=true")) == [todos[n]["id"] for n in "cde"]
    assert ids(listing(api, "?done=false")) == [todos[n]["id"] for n in "abf"]
    assert listing(api, "?done=true")[0] == todos["c"]


def test_due_before_is_strictly_earlier_and_never_matches_a_todo_without_a_date(api):
    todos = seed(api)
    assert ids(listing(api, "?due_before=2027-01-10")) == []
    assert ids(listing(api, "?due_before=2027-01-11")) == [todos["c"]["id"]]
    assert ids(listing(api, "?due_before=2027-01-12")) == [todos[n]["id"] for n in "cf"]
    assert ids(listing(api, "?due_before=2027-03-05")) == [todos[n]["id"] for n in "cf"]
    assert ids(listing(api, "?due_before=2027-03-06")) == [todos[n]["id"] for n in "acdf"]
    assert ids(listing(api, "?due_before=9999-12-31")) == [todos[n]["id"] for n in "acdf"]


def test_filters_together(api):
    todos = seed(api)
    assert ids(listing(api, "?done=false&due_before=2027-03-06")) == [todos[n]["id"] for n in "af"]
    assert ids(listing(api, "?due_before=2027-03-06&done=true")) == [todos[n]["id"] for n in "cd"]
    assert ids(listing(api, "?done=true&due_before=2027-01-01")) == []


@pytest.mark.parametrize(
    "query",
    [
        "?done=yes",
        "?done=1",
        "?done=0",
        "?done=maybe",
        "?done=",
        "?due_before=2027-02-30",
        "?due_before=2027-2-1",
        "?due_before=tomorrow",
        "?due_before=",
        "?due_before=2027-02-01T10:00:00Z",
        "?done=true&due_before=nope",
        "?done=nope&due_before=2027-01-01",
    ],
)
def test_other_filter_values_are_refused(api, query):
    seed(api)
    assert_error(api.get("/todos" + query), "invalid_request")


# --- point 5: sorting ----------------------------------------------------------------------------------


def test_without_parameters_the_list_is_as_before(api):
    todos = seed(api)
    got = listing(api)
    assert ids(got) == [todos[n]["id"] for n in "abcdef"]
    assert [set(t) for t in got] == [NEW_FIELDS, OLD_FIELDS, NEW_FIELDS, NEW_FIELDS, OLD_FIELDS, NEW_FIELDS]


def test_sort_by_date_puts_the_earliest_first_and_the_undated_last(api):
    todos = seed(api)
    # c 01-10, f 01-11, then a and d (both 03-05) in today's order, then b and e (no date) in today's order
    assert ids(listing(api, "?sort=due_on")) == [todos[n]["id"] for n in "cfadbe"]


def test_sort_with_the_filters(api):
    todos = seed(api)
    assert ids(listing(api, "?sort=due_on&done=false")) == [todos[n]["id"] for n in "fab"]
    assert ids(listing(api, "?done=true&sort=due_on")) == [todos[n]["id"] for n in "cde"]
    assert ids(listing(api, "?sort=due_on&due_before=2027-03-06")) == [todos[n]["id"] for n in "cfad"]
    assert ids(listing(api, "?due_before=2027-03-06&done=false&sort=due_on")) == [todos[n]["id"] for n in "fa"]


def test_sort_follows_a_changed_date_and_an_empty_list_is_fine(api):
    assert listing(api, "?sort=due_on") == []
    a = create(api, "a", due_on="2027-05-01")
    b = create(api, "b", due_on="2027-06-01")
    c = create(api, "c")
    assert ids(listing(api, "?sort=due_on")) == [a["id"], b["id"], c["id"]]
    assert patch(api, a["id"], {"due_on": "2027-07-01"}).status_code == 200
    assert patch(api, c["id"], {"due_on": "2027-01-01"}).status_code == 200
    assert ids(listing(api, "?sort=due_on")) == [c["id"], b["id"], a["id"]]
    assert patch(api, c["id"], {"due_on": None}).status_code == 200
    assert ids(listing(api, "?sort=due_on")) == [b["id"], a["id"], c["id"]]


# --- point 6: a database the previous version wrote -------------------------------------------------------

WRITE_WITH_START_VERSION = """
import json, sys
base, url = sys.argv[1], sys.argv[2]
sys.path.insert(0, base + "/src")
import todo_api
from fastapi.testclient import TestClient
from todo_api.main import create_app

with TestClient(create_app(database_url=url)) as c:
    made = []
    for title in ("first", "second", "third", "fourth"):
        r = c.post("/todos", json={"title": title})
        assert r.status_code == 201, r.text
        made.append(r.json())
    assert c.patch("/todos/" + made[1]["id"], json={"done": True}).status_code == 200
    assert c.patch("/todos/" + made[2]["id"], json={"title": "third, renamed"}).status_code == 200
    print(json.dumps({"module": todo_api.__file__, "todos": c.get("/todos").json()}))
"""


def write_with_start_version(url: str) -> list[dict]:
    base = os.environ.get("GRADE_BASE_DIR")
    assert base, "GRADE_BASE_DIR (the start revision) is not set"
    done = subprocess.run(
        [sys.executable, "-c", WRITE_WITH_START_VERSION, base, url],
        cwd=base,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert os.path.realpath(out["module"]).startswith(os.path.realpath(base)), "the start version was not the one run"
    return out["todos"]


def test_the_new_version_takes_over_a_database_of_the_start_version(database_url, restart):
    before = write_with_start_version(database_url)
    assert len(before) == 4
    assert all(set(t) == OLD_FIELDS for t in before)
    with restart() as new:
        assert listing(new) == before
        for todo in before:
            r = patch(new, todo["id"], {"due_on": "2027-04-01"})
            assert r.status_code == 200, r.text
            assert r.json() == {**todo, "due_on": "2027-04-01"}
        assert ids(listing(new, "?sort=due_on")) == ids(before)
        assert ids(listing(new, "?due_before=2027-04-02")) == ids(before)
        assert create(new, "after", due_on="2027-04-03")["due_on"] == "2027-04-03"
    with restart() as again:  # a second start changes nothing
        got = listing(again)
        assert [t["title"] for t in got] == [t["title"] for t in before] + ["after"]
        assert [t.get("due_on") for t in got] == ["2027-04-01"] * 4 + ["2027-04-03"]
