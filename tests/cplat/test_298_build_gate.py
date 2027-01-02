"""Spec 298, AC-298.8 and the build half of AC-298.5: an unattended build of a spec whose plan has a task that changes the CI workflow
checks at the schedule whether a capture is possible, refreshes the gate samples after the last such task when it is, and names the
capture as a person's step and stops once, before the verification, when it is not. `gate_refresh.check` and `gate_refresh.refresh`
are replaced; the repo is a platform repo (the real gate-samples.py, the workflow and a manifest)."""
import re
import shutil

import pytest

import runs
import spec
from support_298 import BASE_TEXT, NEXT_STEP, REAL_SCRIPT, WORKFLOW, module, write_manifest
from test_replan import SPEC_ID, build, commit, write_plan
from test_ship import git, repo  # noqa: F401  (fixture)

PLAN = f"""---
spec_id: {{sid}}
shape: platform
spec_hash: {{hash}}
tasks:
  - {{{{id: t1, title: ci, files: [{WORKFLOW}], covers: [AC-007.1], parallel_safe: false, depends_on: []}}}}
  - {{{{id: t2, title: other, files: [b.py], covers: [AC-007.2], parallel_safe: false, depends_on: []}}}}
  - {{{{id: t3, title: ci again, files: [{WORKFLOW}], covers: [AC-007.1], parallel_safe: false, depends_on: [t1]}}}}
---

## t1 — ci
"""
NO_CI_PLAN = PLAN.replace(WORKFLOW, "a.py")
CAPTURED = "captured 14 gate samples; the repository acme/gate-capture-20261231t120000z-abc123 is removed"
REASON = "no account set for captures (gate_capture.owner in /x/settings.yml)"
PERSON = f"PERSON STEP: cannot capture here: {REASON}; a person runs: {NEXT_STEP}"


def platform(repo, plan: str = PLAN) -> None:
    (repo / "scripts").mkdir(exist_ok=True)
    shutil.copy(REAL_SCRIPT, repo / "scripts" / "gate-samples.py")
    wf = repo / WORKFLOW
    wf.parent.mkdir(parents=True, exist_ok=True)
    wf.write_text(BASE_TEXT)
    write_manifest(repo, fresh=False)
    s = spec.read(repo / "docs" / "specs" / SPEC_ID)
    write_plan(repo, plan.format(sid=SPEC_ID, hash=s.ac_hash()))
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@t")
    commit(repo, "platform files")


@pytest.fixture()
def seams(monkeypatch):
    gr = module("gate_refresh")
    st = {"check": gr.Outcome(0, ["a capture is possible here: acme, runner r1"]), "refresh": gr.Outcome(0, [CAPTURED]),
          "checks": 0, "refreshes": 0}

    def check(repo):
        st["checks"] += 1
        return st["check"]

    def refresh(repo, **kw):
        st["refreshes"] += 1
        return st["refresh"]

    monkeypatch.setattr(gr, "check", check)
    monkeypatch.setattr(gr, "refresh", refresh)
    return st


def not_possible(seams) -> None:
    gr = module("gate_refresh")
    seams["check"] = gr.Outcome(3, [f"cannot capture here: {REASON}; a person runs: {NEXT_STEP}"], REASON)
    seams["refresh"] = gr.Outcome(3, [f"cannot capture here: {REASON}; a person runs: {NEXT_STEP}"], REASON)


def person_lines(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith(PERSON)]


def done(repo, *tasks: str) -> None:
    for t in tasks:
        assert spec.main(["--repo", str(repo), "task-done", "007", t]) == 0


def resolved(capsys, repo, task):
    return build(capsys, repo, "resolved", task)


def test_the_schedule_checks_first_and_says_a_capture_is_possible(repo, capsys, seams):  # AC-298.8
    platform(repo)
    rc, out, err = build(capsys, repo, "schedule")
    assert rc == 0, err
    assert seams["checks"] >= 1
    assert re.search(r"gate samples: a capture is possible here; the build refreshes them after t1,? t3 without asking", out), out
    assert "PERSON STEP" not in out


def test_the_schedule_names_the_capture_as_a_persons_step_at_once_with_reason_and_command(repo, capsys, seams):  # AC-298.8
    platform(repo)
    not_possible(seams)
    rc, out, err = build(capsys, repo, "schedule")
    assert rc == 0, err
    assert person_lines(out), out
    assert "STOPPED" not in out
    assert "t1" in out and "t2" in out and "t3" in out           # every task is still built


def test_a_spec_without_a_task_that_changes_the_workflow_runs_no_check(repo, capsys, seams):  # AC-298.8
    platform(repo, NO_CI_PLAN)
    rc, out, err = build(capsys, repo, "schedule")
    assert rc == 0, err
    assert seams["checks"] == 0 and "gate samples" not in out and "PERSON STEP" not in out


def test_the_refresh_runs_by_itself_after_the_last_task_that_changes_the_workflow(repo, capsys, seams):  # AC-298.8
    platform(repo)
    done(repo, "t1")
    rc, out, err = resolved(capsys, repo, "t1")
    assert rc == 0, out + err
    assert seams["refreshes"] == 0                                # t3 still changes the workflow
    done(repo, "t3")
    rc, out, err = resolved(capsys, repo, "t3")
    assert rc == 0, out + err
    assert seams["refreshes"] == 1 and CAPTURED in out.splitlines()


def test_no_refresh_runs_for_a_task_that_does_not_change_the_workflow(repo, capsys, seams):  # AC-298.8
    platform(repo)
    done(repo, "t1", "t2")                                          # t3 still changes the workflow
    rc, out, err = resolved(capsys, repo, "t2")
    assert rc == 0, out + err
    assert seams["refreshes"] == 0


def test_samples_that_already_match_need_no_refresh(repo, capsys, seams):  # AC-298.8
    platform(repo)
    write_manifest(repo, fresh=True)
    commit(repo, "fresh samples")
    done(repo, "t1", "t3")
    rc, out, err = resolved(capsys, repo, "t3")
    assert rc == 0, out + err
    assert seams["refreshes"] == 0


def test_without_a_capture_the_build_goes_on_to_the_end_and_stops_once_before_the_verification(repo, capsys, seams):  # AC-298.8
    platform(repo)
    not_possible(seams)
    done(repo, "t1", "t3")
    rc, out, err = resolved(capsys, repo, "t3")
    assert rc == 0, out + err                                      # t2 is still to build: no stop yet
    assert person_lines(out) and "STOPPED" not in out
    done(repo, "t2")
    rc, out, err = resolved(capsys, repo, "t2")
    assert rc == 4, out + err
    stops = [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]
    assert len(stops) == 1 and "cannot capture here" in stops[0] and REASON in stops[0]


def test_after_the_persons_capture_the_run_goes_on(repo, capsys, seams):  # AC-298.8
    platform(repo)
    not_possible(seams)
    done(repo, "t1", "t2", "t3")
    rc, out, err = resolved(capsys, repo, "t3")
    assert rc == 4, out + err
    write_manifest(repo, fresh=True)                               # the person ran the refresh
    commit(repo, "gate samples captured by a person")
    before = seams["refreshes"]
    rc, out, err = resolved(capsys, repo, "t3")
    assert rc == 0, out + err
    assert "STOPPED" not in out and seams["refreshes"] == before


def test_the_persons_step_is_recorded_in_the_run_with_its_reason(repo, capsys, seams, monkeypatch):  # AC-298.8
    platform(repo)
    not_possible(seams)
    added: list[tuple] = []
    monkeypatch.setattr(runs, "current_run", lambda r: "run-298")
    monkeypatch.setattr(runs, "current", lambda r: "run-298")
    monkeypatch.setattr(runs, "add_to", lambda run_id, name, item, **kw: added.append((run_id, name, item)))
    rc, out, err = build(capsys, repo, "schedule")
    assert rc == 0, err
    steps = [item for run_id, name, item in added if name == "person_steps"]
    assert len(steps) == 1 and steps[0]["step"] == "gate samples capture" and steps[0]["reason"] == REASON and steps[0]["at"]


def test_a_later_workflow_change_after_the_stop_stops_again(repo, capsys, seams):  # AC-298.8
    platform(repo)
    not_possible(seams)
    done(repo, "t1", "t2", "t3")
    rc, out, err = resolved(capsys, repo, "t3")
    assert rc == 4, out + err
    (repo / WORKFLOW).write_text(BASE_TEXT.replace("pytest", "pytest -q"))      # a later change to the workflow
    commit(repo, "ci: another change")
    rc, out, err = resolved(capsys, repo, "t3")
    assert rc == 4, out + err
    assert [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]


def test_a_failed_capture_is_a_defect_of_the_branch_naming_the_workflow_tasks(repo, capsys, seams):  # AC-298.5
    platform(repo)
    line = 'capture failed: job "docker" failed in acme/gate-capture-x; log: /tmp/pr-1.log'
    seams["refresh"] = module("gate_refresh").Outcome(1, [line])
    done(repo, "t1", "t3")
    rc, out, err = resolved(capsys, repo, "t3")
    assert rc == 1, out + err
    assert line in out.splitlines()
    [defect] = [ln for ln in out.splitlines() if ln.startswith("DEFECT: ")]
    assert "t1" in defect and "t3" in defect and WORKFLOW in defect
    assert "STOPPED" not in out and "PERSON STEP" not in out
