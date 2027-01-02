"""Spec 298, AC-298.9 (replaces AC-266.9): a land conflict in the gate samples manifest takes main's version, reopens no task, and the
refresh runs after the reopened tasks are built: a restamp, or a capture when the restamp is refused. Only an exit 3 of the refresh
stops the run. The land world is that of spec 266 with its stand-in gate script; the capture seam and the preflight are replaced."""
import pytest

from land171_world import git, make_world
from support_266 import architect, build, clean_checkout, conflict_in_f, feature_commit, go_back, planned, state, task_ids
from support_298 import OWNER, capture_settings, module, settings_file
from test_266_unlisted_files import MANIFEST, conflict_in_manifest, gate_calls, gate_world

import spec

CAPTURED = f"captured 14 gate samples; the repository {OWNER}/gate-capture-20261231t120000z-abc123 is removed"
CANNOT = "cannot capture here: no self-hosted runner set for captures (gate_capture.runner in /x/settings.yml)"
LINE3 = f"{CANNOT}; a person runs: cplat platform gate-samples refresh"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


@pytest.fixture()
def seams(world, monkeypatch):
    """The refresh runs for real on the stand-in gate script; its capture seam and the GitHub-bound steps are replaced."""
    gr, gh = module("gate_refresh"), module("gate_capture_gh")
    st = {"capture": gr.Outcome(0, [CAPTURED]), "preflight": None, "captures": 0}
    settings_file(world.tmp, monkeypatch, capture_settings())

    def capture(repo, cfg):
        st["captures"] += 1
        return st["capture"]

    monkeypatch.setattr(gr, "capture", capture)
    monkeypatch.setattr(gh, "preflight", lambda cfg: st["preflight"])
    monkeypatch.setattr(gh, "remove_leftovers", lambda *a, **k: [])
    return st


def test_a_restamp_the_refresh_accepts_settles_the_conflict_with_main_s_manifest(world, capsys, monkeypatch, seams):  # AC-298.9
    gate_world(world, monkeypatch)
    planned(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert "SETTLED:" in out and "REOPENED" not in out
    text = (world.repo / MANIFEST).read_text()
    assert "samples: main" in text.splitlines() and "samples: branch" not in text
    assert any(c.startswith("restamp") and "--since" in c and "--reason" in c for c in gate_calls(world)), gate_calls(world)
    assert seams["captures"] == 0
    assert state(world)["phase"] == "land"
    clean_checkout(world)


def test_a_refused_restamp_is_captured_and_the_run_goes_on(world, capsys, monkeypatch, seams):  # AC-298.9
    gate_world(world, monkeypatch)
    planned(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    monkeypatch.setenv("GATE_REFUSE", "1")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert "SETTLED:" in out and "STOPPED" not in out and "REOPENED" not in out
    assert seams["captures"] == 1
    assert state(world)["phase"] == "land" and "escalated" not in state(world)
    clean_checkout(world)


def test_the_run_stops_and_says_so_only_when_the_refresh_exits_3(world, capsys, monkeypatch, seams):  # AC-298.9
    gate_world(world, monkeypatch)
    planned(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    monkeypatch.setenv("GATE_REFUSE", "1")
    seams["preflight"] = "no self-hosted runner set for captures (gate_capture.runner in /x/settings.yml)"
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 4, out + err
    stops = [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]
    assert len(stops) == 1 and "cannot capture here" in stops[0] and "manifest.yml" in stops[0], out
    assert seams["captures"] == 0
    assert git(world.repo, "rev-parse", "HEAD") == head
    assert state(world)["cause"] == "decision"
    clean_checkout(world)


def test_a_failed_capture_is_a_defect_of_the_branch_not_a_stop_for_a_person(world, capsys, monkeypatch, seams):  # AC-298.9
    gate_world(world, monkeypatch)
    planned(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    monkeypatch.setenv("GATE_REFUSE", "1")
    failed = f'capture failed: job "docker" failed in {OWNER}/gate-capture-x; log: /tmp/pr-1.log'
    seams["capture"] = module("gate_refresh").Outcome(1, [failed])
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 1, out + err
    assert failed in out and any(ln.startswith("DEFECT: ") for ln in out.splitlines()) and "STOPPED" not in out
    assert git(world.repo, "rev-parse", "HEAD") == head
    assert state(world)["land_replan"]["state"] == "pending"


def reopened_task_built(world, capsys):
    """A task conflict beside the manifest: re-plan t1, rebuild it, mark it done."""
    conflict_in_f(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert task_ids(out) == ["t1"] and f"TAKEN FROM MAIN {MANIFEST}" in out       # no task is reopened for the manifest
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    feature_commit(world, {"f.txt": "one\nmain line\nfeature rebuilt on main\nthree\n"}, "merge(t1): rebuilt on main")
    assert spec.main(["--repo", str(world.repo), "task-done", "007", "t1"]) == 0
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", "chore(plan): t1 done")


def test_the_refresh_runs_after_the_reopened_tasks_not_before(world, capsys, monkeypatch, seams):  # AC-298.9
    gate_world(world, monkeypatch)
    monkeypatch.setenv("GATE_REFUSE", "1")
    conflict_in_f(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert seams["captures"] == 0 and not [c for c in gate_calls(world) if c.startswith("restamp")]
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    assert seams["captures"] == 0
    feature_commit(world, {"f.txt": "one\nmain line\nfeature rebuilt on main\nthree\n"}, "merge(t1): rebuilt on main")
    assert spec.main(["--repo", str(world.repo), "task-done", "007", "t1"]) == 0
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", "chore(plan): t1 done")
    rc, out, err = build(world, capsys, "resolved", "t1")
    assert rc == 0, out + err
    assert seams["captures"] == 1                                       # the restamp was refused, so the refresh captured
    assert "samples: main" in (world.repo / MANIFEST).read_text().splitlines()


def test_after_the_reopened_tasks_an_exit_3_stops_naming_the_missing_capture(world, capsys, monkeypatch, seams):  # AC-298.9
    gate_world(world, monkeypatch)
    monkeypatch.setenv("GATE_REFUSE", "1")
    reopened_task_built(world, capsys)
    seams["preflight"] = "gh is not installed"
    rc, out, err = build(world, capsys, "resolved", "t1")
    assert rc == 4, out + err
    stops = [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]
    assert len(stops) == 1 and "cannot capture here" in stops[0], out
    assert state(world)["cause"] == "decision"


def test_after_the_reopened_tasks_a_failed_capture_is_a_defect(world, capsys, monkeypatch, seams):  # AC-298.9
    gate_world(world, monkeypatch)
    monkeypatch.setenv("GATE_REFUSE", "1")
    reopened_task_built(world, capsys)
    failed = f'capture failed: job "test" failed in {OWNER}/gate-capture-x; log: /tmp/pr-2.log'
    seams["capture"] = module("gate_refresh").Outcome(1, [failed])
    rc, out, err = build(world, capsys, "resolved", "t1")
    assert rc == 1, out + err
    assert failed in out and any(ln.startswith("DEFECT: ") for ln in out.splitlines()) and "STOPPED" not in out
