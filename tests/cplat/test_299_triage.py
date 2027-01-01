"""Spec 299 acceptance tests: a `needs-exploring` issue is too open to spec and stays open (AC-299.4).

Seam: `cplat issue triage overview|confirm|act|batch` against the fake GitHub of `support_176`; the prompt half is in
`test_299_prompts.py`. The texts are the table "Triage texts" of design.md."""
import pytest

from support_176 import row, world  # noqa: F401  (fixture)

STAYS = "too open to spec, stays open"
ROW = {"class": "needs-exploring", "priority": None, "expected": None}


def act(w, *extra):
    return w.run("act", "--proposals", w.proposals([row(7, **ROW)]), "--rows", "all", *extra)


@pytest.fixture()
def seven(world):  # noqa: F811
    world.issue(7)
    world.batch()
    return world


def test_the_overview_says_it_is_too_open_to_spec_and_stays_open_ac_299_4(seven):  # AC-299.4
    out = seven.run("overview", "--proposals", seven.proposals([row(7, **ROW)])).out
    assert f"#7" in out and STAYS in out
    assert "explore" not in out.lower()


def test_the_confirmation_says_nothing_is_posted_and_it_stays_open_ac_299_4(seven):  # AC-299.4
    data = seven.run("confirm", "--proposals", seven.proposals([row(7, **ROW)]), "--json").json()
    assert "nothing posted, " + STAYS in data["lines"][0]["text"]
    assert "explore" not in data["lines"][0]["text"].lower()


def test_the_result_and_the_next_step_name_no_explore_command_ac_299_4(seven):  # AC-299.4
    text = act(seven).out
    assert STAYS in text and "explore" not in text.lower()
    data = act(seven, "--json").json()
    assert data["next"] == [{"kind": "nothing", "who": "nobody", "numbers": [7], "command": None}]
    assert data["choice"]["text"] == "The triage is done. What next?"
    assert "explore" not in str(data).lower()
    assert seven.writes() == []                                # the labels, comments and open state are as before
    assert 7 in seven.by_number(seven.batch())                 # the next batch lists it again
