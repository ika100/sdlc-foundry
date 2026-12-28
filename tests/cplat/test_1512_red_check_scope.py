"""#1512: a later spec's first build judges only its own tests, and no build changes an approved spec's criteria.

Seam: `quiet.main(["test-fast", "--red", ...])`, `cplat component build tests <id> --red` and the freeze gate
(`testreview.commit`) in a small git repo (the `world` fixture of `test_205_amended_red_check.py`: service-python, a fake
`devbox` that runs a real pytest). Spec 001 was built (`done`) and its tests live in `tests/test_tasks.py`; that commit is the
fork point (`origin/main`). The branch builds spec 002, whose acceptance tests go into the same file.
"""
import pytest

import cplat
import quiet
import testreview
from core import PlatformError
from test_205_amended_red_check import git, world  # noqa: F401  (fixture)

SPEC = """---
spec_id: {sid}
title: {title}
status: {status}
priority: P1
shape: service-python
---

# {sid}

## Problem

Tasks.

## Acceptance criteria

{criteria}

## Non-goals

- None

## Assumptions

- None.

## Open questions

None.

## Changelog

{log}
"""

S1, S2 = "001-tasks-in-memory", "002-persist-tasks"
C1 = """- **AC-001.1** Given a title, when a task is created, then it is listed.
- **AC-001.4** Given an empty title, when a task is created, then 422 is returned."""
C2 = """- **AC-002.1** Given a task, when the service restarts, then the task is still listed."""
LOG1 = "- 2026-12-01 created\n- 2026-12-01 approved\n- 2026-12-01 building\n- 2026-12-02 done"
LOG2 = "- 2026-12-03 created\n- 2026-12-03 approved"

TESTS_001 = '''

def test_create_and_list():  # AC-001.1
    assert True


def test_invalid_title_rejected():  # AC-001.4
    assert True


def test_list_empty():
    assert True
'''

TESTS_002 = '''

def test_survives_restart():  # AC-002.1
    assert 1 == 2
'''


def spec(w, sid, criteria, log, status):
    w.put(f"docs/specs/{sid}/spec.md", SPEC.format(sid=sid, title=sid, status=status, criteria=criteria, log=log))


@pytest.fixture()
def repo(world):  # noqa: F811
    """Spec 001 done with its tests on origin/main; the branch adds spec 002 (building) and its tests to the same file."""
    spec(world, S1, C1, LOG1, "done")
    world.put("tests/test_tasks.py", TESTS_001)
    base = world.commit("spec 001 done")
    git(world.root, "update-ref", "refs/remotes/origin/main", base)
    spec(world, S2, C2, LOG2 + "\n- 2026-12-04 building", "building")
    world.put("tests/test_tasks.py", TESTS_001 + TESTS_002)
    world.commit("acceptance tests for 002-persist-tasks")
    return world


def red(capsys):
    capsys.readouterr()
    rc = quiet.main(["test-fast", "--red", "--", "tests/test_tasks.py"])
    lines = capsys.readouterr().out.splitlines()
    rows = {}
    for ln in lines:
        node, sep, rest = ln.partition(": ")
        if sep and "::" in node:
            rows[node.split("::", 1)[1]] = rest.partition(" — ")[0]
    return rc, rows, lines


# ---------------- the red check judges only the building spec's tests ----------------

def test_earlier_specs_passing_tests_in_the_same_file_are_not_judged(repo, capsys):
    rc, rows, lines = red(capsys)
    assert rows["test_survives_restart"] == "missing behaviour"
    for name in ("test_create_and_list", "test_invalid_title_rejected", "test_list_empty"):
        assert rows[name] == "passes (not judged: no criterion of 002)"
    assert not any(ln.startswith("on escalation:") for ln in lines)
    assert rc == 0


def test_a_failing_test_of_an_earlier_spec_is_a_regression(repo, capsys):
    repo.put("tests/test_tasks.py", TESTS_001.replace("AC-001.4\n    assert True", "AC-001.4\n    assert 1 == 2") + TESTS_002)
    rc, rows, _ = red(capsys)
    assert rows["test_invalid_title_rejected"] == "regression"
    assert rc == 1


def test_a_new_untagged_passing_test_is_still_judged(repo, capsys):
    repo.put("tests/test_tasks.py", TESTS_001 + TESTS_002 + "\n\ndef test_new_helper_case():\n    assert True\n")
    rc, rows, _ = red(capsys)
    assert rows["test_list_empty"].startswith("passes (not judged")        # unchanged since the fork point
    assert rows["test_new_helper_case"] == "passes"                        # new: judged by the file's criteria (AC-002.1)
    assert rc == 1


def test_a_run_of_only_unjudged_tests_does_not_exit_0(repo, capsys):
    repo.put("tests/test_tasks.py", TESTS_001)
    rc, rows, _ = red(capsys)
    assert all(c.startswith("passes (not judged") for c in rows.values())
    assert rc == 1


# ---------------- a build never changes approved criteria ----------------

GUARD = "\n- **AC-002.2** Given a task with an empty title, when it is created, then 422 is returned. (guard)"


def build_red(capsys, root):
    capsys.readouterr()
    rc = cplat.main(["component", "build", "tests", S2, "--red", "--repo", str(root)])
    return rc, capsys.readouterr().out.splitlines()


def freeze(root):
    with pytest.raises(PlatformError) as e:
        testreview.commit(root, S2, 0, [])
    return str(e.value)


def test_the_journey_50_workaround_is_refused_by_the_red_line_and_the_freeze_gate(repo, capsys):
    git(repo.root, "update-ref", "refs/remotes/origin/main", git(repo.root, "rev-parse", "HEAD").strip())  # 002 approved on main
    spec(repo, S2, C2 + GUARD, LOG2 + "\n- 2026-12-04 building", "building")                 # a guard criterion added
    repo.put("tests/test_tasks.py", (TESTS_001 + TESTS_002).replace("AC-001.4", "AC-002.2"))  # spec 001's test retagged
    repo.commit("retag")
    rc, lines = build_red(capsys, repo.root)
    found = [ln for ln in lines if "approved" in ln or "another spec" in ln]
    assert any(ln.startswith(f"docs/specs/{S2}/spec.md: the approved criteria of {S2} changed") and "added AC-002.2" in ln
               for ln in found)
    assert any(ln.startswith("tests/test_tasks.py: no test names AC-001.4 any more") for ln in found)
    assert lines[-1].startswith("cplat quiet test-fast --red")  # interface: the command line stays last (buildtests output)
    msg = freeze(repo.root)
    assert msg.startswith("the build changed approved criteria") and "added AC-002.2" in msg and "AC-001.4" in msg


def test_a_guard_mark_on_an_approved_criterion_is_a_change(repo, capsys):
    git(repo.root, "update-ref", "refs/remotes/origin/main", git(repo.root, "rev-parse", "HEAD").strip())
    spec(repo, S2, C2 + " (guard)", LOG2 + "\n- 2026-12-04 building", "building")
    repo.commit("guard")
    assert "changed AC-002.1" in freeze(repo.root)


def test_an_amendment_the_user_approved_and_a_status_change_pass(repo, capsys):
    git(repo.root, "update-ref", "refs/remotes/origin/main", git(repo.root, "rev-parse", "HEAD").strip())
    spec(repo, S1, C1, LOG1, "done")                                                        # unchanged
    spec(repo, S2, C2 + GUARD, LOG2 + "\n- 2026-12-04 amended: guard\n- 2026-12-04 approved\n- 2026-12-04 building",
         "building")
    repo.commit("amended and approved")
    _, lines = build_red(capsys, repo.root)
    assert not any("approved criteria" in ln or "another spec" in ln for ln in lines)


def test_a_spec_new_in_the_branch_and_tests_that_keep_their_tags_pass(repo, capsys):
    _, lines = build_red(capsys, repo.root)                    # spec 002 did not exist at the fork point
    assert not any("approved criteria" in ln or "another spec" in ln for ln in lines)
