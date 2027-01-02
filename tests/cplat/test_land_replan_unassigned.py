"""Spec 266 amendment (task t5): `replan-land` classifies the conflicting paths (the spec's own files, the gate manifest, a task,
no task), settles a conflict that reopens no task, reopens the task an unassigned path joins, and restamps after the tasks.

Unit level, on the land world of spec 171; the acceptance tests of AC-266.8 to AC-266.10 drive the same through the land.
"""
import json

import pytest

import spec
from land171_world import git, make_world
from support_266 import (SPEC_DIR, architect, build, clean_checkout, committed_tasks, conflict_in_f, conflict_in_unowned,
                         feature_commit, go_back, planned, start_replan, state)
from test_266_unlisted_files import MANIFEST, capture_returns, conflict_in_manifest, gate_calls, gate_world

PLAN_MD = f"{SPEC_DIR}/plan.md"
SPEC_MD = f"{SPEC_DIR}/spec.md"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def test_the_manifest_only_is_settled_at_once_and_does_not_count(world, capsys, monkeypatch):
    gate_world(world, monkeypatch)
    planned(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert out.startswith("SETTLED: merged main") and out.rstrip().endswith("land again: cplat component ship land")
    st = state(world)
    assert st["phase"] == "land" and st["land_replan"] == {"count": 0}
    assert "restamp the gate samples" in git(world.repo, "log", "--format=%s", "-3")
    assert "restamped: yes" in (world.repo / MANIFEST).read_text()
    clean_checkout(world)


def test_state_shows_the_branchs_change_to_an_unassigned_path(world, capsys):
    conflict_in_unowned(world)
    start_replan(world, capsys)
    st = state(world)["land_replan"]
    assert st["unassigned"] == ["extra.txt"] and st["tasks"] == [] and st["count"] == 1
    rc, out, err = build(world, capsys, "state")
    assert rc == 0, err
    assert "unassigned: extra.txt" in out and "    +feature" in out.splitlines()
    rc, out, err = build(world, capsys, "state", "--json")
    assert json.loads(out)["unassigned"][0]["path"] == "extra.txt"


def test_the_task_that_gains_an_unassigned_path_is_reopened_with_its_trailer(world, capsys):
    conflict_in_unowned(world)
    start_replan(world, capsys)
    p = world.repo / PLAN_MD
    p.write_text(p.read_text().replace("files: [work.txt]", "files: [work.txt, extra.txt]", 1))
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    assert "done" not in committed_tasks(world.repo)["t2"] and committed_tasks(world.repo)["t1"]["done"] is True
    lr = state(world)["land_replan"]
    assert lr["tasks"] == ["t2"] and lr["state"] == "planned"
    body = git(world.repo, "log", "-1", "--format=%B", lr["commit"])
    assert "Replan-Task: t2 with=main" in body and "paths=extra.txt" in body


def test_the_restamp_runs_in_the_last_resolved_and_a_capture_exit_3_stops(world, capsys, monkeypatch):  # AC-298.9
    gate_world(world, monkeypatch)
    conflict_in_f(world)
    conflict_in_manifest(world)
    start_replan(world, capsys)
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    assert state(world)["land_replan"]["restamp"] == state(world)["land_replan"]["base"]
    feature_commit(world, {"f.txt": "one\nmain line\nfeature rebuilt\nthree\n"}, "merge(t1): rebuilt on main")
    assert spec.main(["--repo", str(world.repo), "task-done", "007", "t1"]) == 0
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", "chore(plan): t1 done")
    assert gate_calls(world) == []
    monkeypatch.setenv("GATE_REFUSE", "1")
    capture_returns(world, monkeypatch, 3, "no self-hosted runner set for captures")
    rc, out, err = build(world, capsys, "resolved", "t1")
    assert rc == 4, out + err
    assert "STOPPED: " in out and "cannot capture here" in out
    assert state(world)["phase"] == "land" and state(world)["cause"] == "decision"
    monkeypatch.delenv("GATE_REFUSE")
    monkeypatch.setattr("land_replan.current", lambda repo: {**(state(world)["land_replan"]), "state": "planned"})
    rc, out, err = build(world, capsys, "resolved", "t1")
    assert rc == 0, out + err
    assert "RESTAMPED" in out and "restamped: yes" in (world.repo / MANIFEST).read_text()


def test_recorded_paths_holding_the_spec_files_are_dropped(world, capsys):
    conflict_in_f(world)
    st = state(world)
    st["land_replan"] = {"count": 0, "state": "pending", "pr": st.get("pr"), "paths": ["f.txt", SPEC_MD, PLAN_MD]}
    st["phase"] = "build"
    import ship
    ship.save_state(world.repo, st)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert "REOPENED t1: f.txt" in out
    assert state(world)["land_replan"]["paths"] == ["f.txt"]
