"""Spec 253 acceptance tests: a plan of at most 2 tasks, or a chain of tasks none of which is `parallel_safe`, is one
`task:` unit that one session builds in order.

Seams: `units.py` on a real git repo (`units131_support.make_repo` / `plan_for`), and the spec 131 world
(`units131_support.World`: a fake `claude` that does one unit per session; for a `task:` unit of several tasks it marks
them done, or only the first with behaviour `first-only`).
"""
import importlib
import re

import pytest

import spec
from units131_support import SPEC_ID, World, git, make_repo, plan_for


def units():
    return importlib.import_module("units")


def ids(data):
    return [u["id"] for u in data["units"]]


def chain(text: str, n: int) -> str:
    """Make t2..tn of `plan_for` depend on the task before and none `parallel_safe`."""
    text = text.replace("parallel_safe: true", "parallel_safe: false")
    for i in range(2, n + 1):
        text = re.sub(rf"(id: t{i},.*?)depends_on: \[\]", rf"\1depends_on: [t{i - 1}]", text)
    return text


def with_plan(tmp_path, tasks, edit=None):
    r = make_repo(tmp_path, plan=False)
    text = plan_for(tasks, 3, spec.read(r / "docs" / "specs" / SPEC_ID).ac_hash())
    (r / "docs" / "specs" / SPEC_ID / "plan.md").write_text(edit(text) if edit else text)
    git(r, "add", "-A")
    git(r, "commit", "-qm", "plan")
    return r


# ---------------- AC-253.1: a chain is one unit ----------------

@pytest.mark.parametrize("parallel", ["3", "1"])
def test_a_chain_of_three_tasks_is_one_unit_in_dependency_order_ac_253_1(tmp_path, monkeypatch, parallel):  # AC-253.1
    monkeypatch.setenv("CPLAT_PARALLEL_TASKS", parallel)
    r = with_plan(tmp_path, 3, lambda t: chain(t, 3).replace("id: t1,", "id: tA,").replace("[t1]", "[tA]"))
    assert ids(units().prepare(r, "ship", SPEC_ID)) == ["plan", "red-tests", "task:tA,t2,t3", "verification", "land"]


def test_a_chain_with_a_parallel_safe_task_keeps_one_unit_per_task_ac_253_1(tmp_path):  # AC-253.1
    r = with_plan(tmp_path, 3, lambda t: chain(t, 3).replace("id: t2, title: task 2, files: [f2.py], covers: [AC-007.2], parallel_safe: false",
                                                             "id: t2, title: task 2, files: [f2.py], covers: [AC-007.2], parallel_safe: true"))
    assert ids(units().prepare(r, "ship", SPEC_ID))[2:5] == ["task:t1", "task:t2", "task:t3"]


# ---------------- AC-253.2: at most 2 tasks are one unit ----------------

def test_two_independent_parallel_safe_tasks_are_one_unit_ac_253_2(tmp_path):  # AC-253.2
    r = with_plan(tmp_path, 2)
    assert ids(units().prepare(r, "ship", SPEC_ID)) == ["plan", "red-tests", "task:t1,t2", "verification", "land"]


def test_two_tasks_run_in_dependency_order_ac_253_2(tmp_path):  # AC-253.2
    r = with_plan(tmp_path, 2, lambda t: re.sub(r"(id: t1,.*?)depends_on: \[\]", r"\1depends_on: [t2]", t))
    assert ids(units().prepare(r, "ship", SPEC_ID))[2] == "task:t2,t1"


def test_one_task_is_one_unit_ac_253_2(tmp_path):  # AC-253.2
    r = with_plan(tmp_path, 1)
    assert ids(units().prepare(r, "ship", SPEC_ID))[2:] == ["task:t1", "verification", "land"]


def test_a_ship_of_two_tasks_starts_one_session_for_both_ac_253_1_ac_253_2(tmp_path, monkeypatch):  # AC-253.1, AC-253.2
    w = World(tmp_path, monkeypatch, plan=False, tasks=2)
    assert w.run() == 0
    assert w.units_run() == ["plan", "red-tests", "task:t1,t2", "verification", "land"]
    assert [s["argv"][1] for s in w.sessions()][2] == "/component:ship 7 --unit task:t1,t2"


# ---------------- AC-253.3: independent tasks keep their units ----------------

def test_independent_tasks_keep_their_batch_and_task_units_ac_253_3(tmp_path):  # AC-253.3
    r = make_repo(tmp_path)   # t1, t2 parallel_safe with disjoint files, t3 depends on both
    assert ids(units().prepare(r, "ship", SPEC_ID))[2:4] == ["batch:t1,t2", "task:t3"]


def test_three_independent_tasks_keep_their_batch_ac_253_3(tmp_path):  # AC-253.3
    r = with_plan(tmp_path, 3)
    assert ids(units().prepare(r, "ship", SPEC_ID))[2:3] == ["batch:t1,t2,t3"]


def test_the_dispatcher_builds_a_plan_of_two_tasks_as_single_and_three_independent_as_team_ac_253_5(tmp_path):  # AC-253.5
    import dispatch_agent
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    two, three = with_plan(tmp_path / "a", 2), with_plan(tmp_path / "b", 3)
    assert dispatch_agent._batches(units()._committed(two, SPEC_ID, "HEAD")) is False
    assert dispatch_agent._batches(units()._committed(three, SPEC_ID, "HEAD")) is True


# ---------------- AC-253.4: resume in the middle of a chain ----------------

def test_a_chain_unit_is_done_only_when_every_task_is_and_names_the_open_ones_ac_253_4(tmp_path):  # AC-253.4
    r = with_plan(tmp_path, 3, lambda t: chain(t, 3))
    git(r, "checkout", "-q", "-B", f"feature/{SPEC_ID}")
    u = units()
    u.prepare(r, "build", SPEC_ID)
    spec.task_done(spec.find(r, "7"), "t1")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "feat: t1")
    assert u.detect(r, "build", SPEC_ID, "task:t1,t2,t3") is None
    missing = u.missing(r, "build", SPEC_ID, "task:t1,t2,t3")
    assert "t2, t3" in missing and "t1" not in missing
    again = u.prepare(r, "build", SPEC_ID)          # a new run after an escalation derives the units again
    assert ids(again)[2] == "task:t1,t2,t3"
    assert next(x for x in again["units"] if x["id"] == "task:t1,t2,t3")["status"] == "open"
    for t in ("t2", "t3"):
        spec.task_done(spec.find(r, "7"), t)
    git(r, "add", "-A")
    git(r, "commit", "-qm", "feat: t2 t3")
    assert u.detect(r, "build", SPEC_ID, "task:t1,t2,t3") == git(r, "rev-parse", "HEAD")


def test_a_partly_done_chain_runs_again_for_the_rest_and_is_no_stall_ac_253_4(tmp_path, monkeypatch):  # AC-253.4
    w = World(tmp_path, monkeypatch, plan=False, tasks=2)
    w.behave({"task:t1,t2": ["first-only", "ok"]})
    assert w.run() == 0
    assert w.units_run() == ["plan", "red-tests", "task:t1,t2", "task:t1,t2", "verification", "land"]
    lines = [ln for ln in w.summary() if "unit task:t1,t2" in ln]
    assert "session 1: no checkpoint" in lines[0] and "session 2: checkpoint" in lines[1]


# ---------------- AC-253.5: the session's briefing ----------------

def test_a_chain_unit_gets_the_sections_of_a_sequential_task_ac_253_5():  # AC-253.5
    import briefing
    assert briefing.headings("task:t1,t2", "ship") == briefing.headings("task:t1", "ship")
    text = briefing.build("task:t1,t2", "ship")
    row = next(ln for ln in text.splitlines() if ln.startswith("| `task:"))
    assert "cplat spec task-done" in row and "2.2" not in briefing.headings("task:t1,t2", "ship")


def test_the_next_step_of_a_chain_names_its_tasks_in_order_ac_253_5():  # AC-253.5
    step = units().next_step("task:t1,t2", SPEC_ID)
    assert "t1, t2" in step and "cplat spec task done" in step
