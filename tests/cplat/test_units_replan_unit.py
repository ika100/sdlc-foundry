"""Spec 295 acceptance tests: unit `replan` runs the architect for a land re-plan without a person (AC-295.6).

Two worlds: the real git repo of test_units_131.py for the units file, and the land world of spec 171 for the re-plan itself
(`replan-commit` and the "How this was built" block).
"""
import json

import pytest

import runs_built
import ship
import units
from land171_world import PR_URL, make_world
from support_266 import architect, build, conflict_in_unowned, start_replan, state, tasks
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)
from test_units_land_replan import finish_all, git, reopen_t2_and_building
from units131_support import BRANCH, SPEC_ID, make_repo


@pytest.fixture(autouse=True)
def one_task_per_unit(monkeypatch):
    monkeypatch.setenv("CPLAT_PARALLEL_TASKS", "1")


@pytest.fixture()
def repo(tmp_path):
    r = make_repo(tmp_path)
    git(r, "checkout", "-qb", BRANCH)
    return r


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def ids(repo) -> list[str]:
    return [u["id"] for u in units._read(repo)["units"]]


def status(repo, unit: str) -> str:
    return next(u["status"] for u in units._read(repo)["units"] if u["id"] == unit)


def write_state(repo, **land_replan) -> None:
    body = {"spec": SPEC_ID, "phase": "build"}
    if land_replan:
        body["land_replan"] = land_replan
    ship.state_path(repo).write_text(json.dumps(body))


# ---------------- the unit ----------------

def test_a_pending_land_re_plan_adds_an_open_replan_unit_right_after_red_tests(repo):  # AC-295.6
    finish_all(repo)
    units.prepare(repo, "ship", SPEC_ID)
    head = git(repo, "rev-parse", "HEAD")
    write_state(repo, count=1, state="pending", pr="https://github.com/acme/shop-api/pull/7", paths=["f.txt"], pre=head, base=head)
    data = units.prepare(repo, "ship", SPEC_ID)
    names = [u["id"] for u in data["units"]]
    assert "replan" in names
    assert names.index("replan") == names.index("red-tests") + 1
    assert status(repo, "replan") == "open" and units.next_open(data) == "replan"


def test_the_replan_unit_is_done_once_the_land_re_plan_is_planned(repo):  # AC-295.6
    finish_all(repo)
    units.prepare(repo, "ship", SPEC_ID)
    head = git(repo, "rev-parse", "HEAD")
    write_state(repo, count=1, state="pending", paths=["f.txt"], pre=head, base=head)
    units.prepare(repo, "ship", SPEC_ID)
    assert units.detect(repo, "ship", SPEC_ID, "replan") is None
    write_state(repo, count=1, state="planned", paths=["f.txt"], pre=head, base=head, commit=head)
    assert units.detect(repo, "ship", SPEC_ID, "replan") == head
    units.prepare(repo, "ship", SPEC_ID)
    assert "replan" not in ids(repo) or status(repo, "replan") == "done"


def test_after_the_replan_checkpoint_the_reopened_task_units_appear(repo):  # AC-295.6
    finish_all(repo)
    units.prepare(repo, "ship", SPEC_ID)
    head = git(repo, "rev-parse", "HEAD")
    write_state(repo, count=1, state="pending", paths=["f.txt"], pre=head, base=head)
    assert "replan" in [u["id"] for u in units.prepare(repo, "ship", SPEC_ID)["units"]]
    reopen_t2_and_building(repo)                                    # what `replan-commit` commits
    new = git(repo, "rev-parse", "HEAD")
    write_state(repo, count=1, state="planned", paths=["f.txt"], pre=head, base=head, commit=new)
    assert units.detect(repo, "ship", SPEC_ID, "replan") == new
    data = units.prepare(repo, "ship", SPEC_ID)                     # the supervisor calls it after the checkpoint
    assert status(repo, "replan") == "done" and status(repo, "task:t2") == "open" and status(repo, "task:t1") == "done"
    assert status(repo, "verification") == "open" and units.next_open(data) == "task:t2"


class StopDrive(BaseException):
    """Ends the supervisor loop once the unit under test was seen."""


def test_the_supervisor_runs_the_replan_unit_when_the_land_re_plan_waits_for_the_architect(tmp_path, monkeypatch):  # AC-295.6
    import land_replan
    import supervisor
    from units131_support import World
    w = World(tmp_path, monkeypatch, plan=True)
    repo = w.repo
    git(repo, "checkout", "-qb", BRANCH)
    units.prepare(repo, "ship", SPEC_ID)
    head = git(repo, "rev-parse", "HEAD")

    def done(data):
        for uid in ("plan", "red-tests"):
            units._checkpoint(units._unit(data, uid), head)
    units._update(repo, done)
    write_state(repo, count=1, state="pending", paths=["f.txt"], pre=head, base=head)
    monkeypatch.setattr(land_replan, "start", lambda r, s: (0, [f"LAND RE-PLAN {SPEC_ID}: reopened t1"]))
    seen = []

    def session(h, cmd, r, log, minutes, rid, sid, env, guard=None):
        seen.append(env["CPLAT_UNIT"])
        if env["CPLAT_UNIT"] != "replan":
            raise StopDrive
        write_state(repo, count=1, state="planned", paths=["f.txt"], pre=head, base=head, commit=head)     # the architect's work
        return 0
    monkeypatch.setattr(supervisor, "_run_session", session)
    with pytest.raises(StopDrive):
        w.run()
    assert seen[0] == "replan" and seen[1:] == ["task:t1"]


@pytest.mark.parametrize("land_replan", [
    {},                                                                           # no land re-plan
    {"count": 1, "state": "pending", "paths": ["f.txt"]},                         # start did not run: no recorded head
    {"count": 1, "state": "stopped", "paths": ["f.txt"], "pre": "x", "base": "y"},
])
def test_the_replan_unit_is_never_derived_otherwise(repo, land_replan):  # AC-295.6
    finish_all(repo)
    units.prepare(repo, "ship", SPEC_ID)
    head = git(repo, "rev-parse", "HEAD")
    write_state(repo, count=1, state="pending", paths=["f.txt"], pre=head, base=head)
    assert "replan" in [u["id"] for u in units.prepare(repo, "ship", SPEC_ID)["units"]]       # derived while it waits for the architect
    write_state(repo, **land_replan)
    units.prepare(repo, "ship", SPEC_ID)
    assert "replan" not in ids(repo)


def test_the_instruction_of_the_replan_unit_names_build_2_4a_and_the_commit_command():  # AC-295.6
    text = units.next_step("replan", SPEC_ID)
    assert text.startswith(f"run the land re-plan of {SPEC_ID}: build 2.4a steps 1-4")
    assert "replan-commit" in text and "replan-abort" in text


# ---------------- an unassigned path joins exactly one task, and the PR block says so ----------------

def test_an_unassigned_path_joins_one_task_and_the_run_records_which(world, store, capsys):  # AC-295.6
    conflict_in_unowned(world)
    start_replan(world, capsys)
    architect(world, new_files="files: [f.txt, extra.txt]")
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    listing = [t for t, row in tasks(world.repo).items() if "extra.txt" in (row.get("files") or [])]
    assert len(listing) == 1
    rec = runs_built.find(state(world)["run_id"])
    assigned = [item["assigned"] for item in rec["land_replans"] if item.get("assigned")]
    assert assigned == [{"extra.txt": listing[0]}]


def test_the_pr_block_names_the_path_and_the_task_it_joined(world, store):  # AC-295.6
    rec = {"run_id": "run-295", "kind": "ship", "spec": "007",
           "land_replans": [{"pr": PR_URL, "paths": ["extra.txt"], "tasks": ["t2"], "assigned": {"extra.txt": "t2"},
                             "at": "2026-12-31T10:00:00"}]}
    lines = runs_built.render(runs_built.collect(rec, world.repo)).splitlines()
    assert "- land re-plan: extra.txt joined t2 (no task listed it)" in lines
    assert f"- land re-plan: {PR_URL} conflicts with main in extra.txt; reopened t2" in lines      # today's line stays
