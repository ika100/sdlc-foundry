"""Spec 266, unit level: `ship land` on an `Unresolvable` from `land_merge.settle` (replaced here), and the PR block line."""
import pytest

import land_merge
import runs_built
import ship
from land171_world import PR_URL, make_world
from support_266 import back_line, land, planned, state


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def _raise(paths):
    def settle(*args, **kwargs):
        raise land_merge.Unresolvable("conflict", hint=None, paths=paths)
    return settle


def test_a_conflict_with_paths_goes_back_to_the_build(world, capsys, monkeypatch):
    planned(world)
    monkeypatch.setattr(land_merge, "settle", _raise(("f.txt", "g.txt")))
    rc, out, err = land(world, capsys)
    assert rc == 3, out + err
    assert out.rstrip().splitlines()[-1] == back_line("f.txt, g.txt")
    st = state(world)
    assert st["phase"] == "build" and "escalated" not in st
    assert st["land_replan"]["state"] == "pending" and st["land_replan"]["pr"] == PR_URL


def test_the_second_conflict_stops_with_a_decision(world, capsys, monkeypatch):
    planned(world)
    st = state(world)
    st["land_replan"] = {"count": 1}
    ship.save_state(world.repo, st)
    monkeypatch.setattr(land_merge, "settle", _raise(("f.txt",)))
    rc, out, err = land(world, capsys)
    assert rc == 1, out + err
    assert out.strip().splitlines()[-1].startswith("STOPPED: ") and "one land re-plan was already made" in out
    assert state(world)["land_replan"]["state"] == "stopped"


def test_a_conflict_without_paths_keeps_the_hint(world, capsys, monkeypatch):
    planned(world)
    monkeypatch.setattr(land_merge, "settle", _raise(()))
    rc, out, err = land(world, capsys)
    assert rc == 1 and "fix: " + ship.CONFLICT_HINT in err
    assert state(world)["phase"] != "build"


def test_the_block_names_the_land_re_plan(world):
    rec = {"run_id": "r1", "kind": "ship", "spec": "007",
           "land_replans": [{"pr": "pr1", "paths": ["f.txt", "g.txt"], "tasks": ["t1"], "at": "x"}]}
    facts = runs_built.collect(rec, world.repo)
    assert "land re-plan: pr1 conflicts with main in f.txt, g.txt; reopened t1" in facts["handbacks"]
