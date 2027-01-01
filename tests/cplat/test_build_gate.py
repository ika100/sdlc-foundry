"""Unit tests of build_gate (spec 298 t4): the state file, the schedule lines and the stop, with gate_refresh replaced."""
import json

import build_gate
import spec
from support_298 import WORKFLOW
from test_298_build_gate import REASON, done, not_possible, platform, seams  # noqa: F401  (fixture)
from test_replan import SPEC_ID
from test_ship import git, repo  # noqa: F401  (fixture)


def _sp(repo):
    return spec.find(repo, SPEC_ID)


def test_workflow_tasks_lists_the_tasks_that_change_the_workflow(repo, seams):  # noqa: F811
    platform(repo)
    assert [t["id"] for t in build_gate.workflow_tasks(repo, _sp(repo))] == ["t1", "t3"]
    assert WORKFLOW in build_gate.workflow_tasks(repo, _sp(repo))[0]["files"]


def test_the_schedule_check_is_written_to_the_state_file(repo, seams):  # noqa: F811
    platform(repo)
    not_possible(seams)
    lines = build_gate.at_schedule(repo, _sp(repo))
    assert lines and lines[0].startswith("PERSON STEP: cannot capture here: ")
    data = json.loads(build_gate._state_path(repo).read_text())
    assert data[_sp(repo).id]["possible"] is False and data[_sp(repo).id]["reason"] == REASON


def test_one_stop_after_the_last_task_and_none_before(repo, seams):  # noqa: F811
    platform(repo)
    not_possible(seams)
    done(repo, "t1", "t3")
    assert build_gate.after_task(repo, _sp(repo), "t3")[0] == 0
    done(repo, "t2")
    code, lines = build_gate.after_task(repo, _sp(repo), "t2")
    assert code == 4 and lines[-1].startswith("STOPPED: ")
    assert json.loads(build_gate._state_path(repo).read_text())[_sp(repo).id]["stopped_for"]
