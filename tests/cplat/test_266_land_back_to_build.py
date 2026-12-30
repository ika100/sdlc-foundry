"""Spec 266 acceptance tests: a ship whose land finds a conflict with `main` goes back to the build (AC-266.1 to AC-266.5, AC-266.7).

The world is the land world of spec 171 (a bare repository for GitHub, a `gh` stub), with a plan whose tasks t1 (f.txt) and t2
(work.txt) are done; support_266.py has the helpers. The dispatcher's answer (AC-266.6) is in test_266_answer.py.
"""
import json

import pytest

import ship
from land171_world import PR_URL, git, make_world
from support_266 import (SPEC_DIR, FEATURE_F, MAIN_F, architect, back_line, build, changed_have_markers, clean_checkout,
                         committed_tasks, commits_of, conflict_in_f, conflict_in_unowned, feature_commit, go_back, has_markers,
                         is_ancestor, land, planned, replanned, ship_pr, start_replan, state, task_ids, tasks)
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def land_replan(world) -> dict:
    return state(world).get("land_replan") or {}


# ---------------- AC-266.1: the land goes back to the build ----------------

def test_a_conflict_in_a_hand_written_file_sends_the_ship_back_to_the_build(world, capsys):  # AC-266.1
    conflict_in_f(world)
    tip, head = git(world.repo, "rev-parse", "HEAD"), world.pr_head()
    rc, out, err = land(world, capsys)
    assert rc == 3, out + err
    assert out.rstrip().splitlines()[-1] == back_line("f.txt")
    assert world.events("merged") == [] and "STOPPED" not in out + err
    clean_checkout(world)
    assert git(world.repo, "rev-parse", "HEAD") == tip and world.pr_head() == head    # nothing merged, nothing pushed, no half-merge


def test_the_ship_state_holds_the_build_phase_and_the_paths_and_no_escalation(world, capsys):  # AC-266.1
    conflict_in_f(world)
    go_back(world, capsys)
    st = state(world)
    assert st["phase"] == "build" and "escalated" not in st
    assert land_replan(world)["state"] == "pending" and land_replan(world)["paths"] == ["f.txt"]
    assert land_replan(world).get("count", 0) == 0 and land_replan(world)["pr"] == PR_URL


def test_every_unsettled_path_is_named_and_a_generated_file_is_not(world, capsys):  # AC-266.1
    conflict_in_f(world)
    feature_commit(world, {"g.txt": "feature g\n"}, "merge(t2): g")
    world.other_commit({"g.txt": "main g\n"})
    world.feature_adds_spec(199)
    world.other_adds_spec(108)
    rc, out, err = land(world, capsys)
    assert rc == 3, out + err
    assert out.rstrip().splitlines()[-1] == back_line("f.txt, g.txt")        # the backlog index is the land's own to settle
    clean_checkout(world)


# ---------------- AC-266.2: the re-plan reopens only the tasks that touch the paths ----------------

def test_replan_land_reopens_the_tasks_of_the_conflicting_path_only(world, capsys):  # AC-266.2
    conflict_in_f(world)
    go_back(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert out.splitlines()[0].startswith(f"LAND RE-PLAN 007-price-alerts: {PR_URL} conflicts with main (")
    assert task_ids(out) == ["t1"] and "REOPENED t1: f.txt" in out
    t = tasks(world.repo)
    assert not t["t1"].get("done") and t["t2"]["done"] is True               # t2 stays done
    assert git(world.repo, "rev-parse", "HEAD") == head                      # nothing is committed before the re-plan is accepted
    assert git(world.repo, "status", "--porcelain", "--untracked-files=no").split() == ["M", f"{SPEC_DIR}/plan.md"]
    assert land_replan(world)["count"] == 1 and land_replan(world)["tasks"] == ["t1"]
    t2_commits = commits_of(world.repo, "t2")
    assert t2_commits
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    assert committed_tasks(world.repo)["t2"]["done"] is True and not committed_tasks(world.repo)["t1"].get("done")
    assert commits_of(world.repo, "t2") == t2_commits                        # t2's work is kept, not rebuilt


def test_the_architect_gets_the_land_conflict_as_a_pending_re_plan(world, capsys):  # AC-266.2
    conflict_in_f(world)
    start_replan(world, capsys)
    rc, out, err = build(world, capsys, "state", "--json")
    assert rc == 0, err
    data = json.loads(out)
    [pending] = data["pending"]
    assert pending["kind"] == "land" and pending["task"] == "t1" and pending["with"] == "main" and pending["paths"] == ["f.txt"]
    assert data["land"]["state"] == "pending"


def test_a_path_no_task_lists_reopens_the_task_the_commit_subject_names(world, capsys):  # AC-266.2
    planned(world)
    feature_commit(world, {"extra.txt": "base\n"}, "merge(t1): an extra file")             # the older commit names t1
    world.other_commit({"extra.txt": "main\n"})
    feature_commit(world, {"extra.txt": "feature\n"}, "merge(t2): the extra file again")    # the newer one names t2: it wins
    out = start_replan(world, capsys)
    assert task_ids(out) == ["t2"]
    assert not tasks(world.repo)["t2"].get("done") and tasks(world.repo)["t1"]["done"] is True


def rename_title(w) -> None:
    p = w.repo / SPEC_DIR / "plan.md"
    text = p.read_text()
    assert "title: model" in text
    p.write_text(text.replace("title: model", "title: renamed", 1))


@pytest.mark.parametrize("edit,why", [
    (rename_title, "a field other than files, depends_on, parallel_safe"),
    (lambda w: (w.repo / SPEC_DIR / "plan.md").write_text(
        (w.repo / SPEC_DIR / "plan.md").read_text().replace("files: [work.txt]", "files: [work.txt, z.txt]")), "a done task"),
])
def test_a_re_plan_that_changes_more_than_the_open_tasks_files_is_refused(world, capsys, edit, why):  # AC-266.2
    conflict_in_f(world)
    start_replan(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    edit(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 1, f"{why}: " + out + err
    assert git(world.repo, "rev-parse", "HEAD") == head


def test_a_re_plan_that_keeps_the_reopened_task_done_is_refused(world, capsys):  # AC-266.2
    conflict_in_f(world)
    start_replan(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    git(world.repo, "checkout", "-q", "--", SPEC_DIR)                       # t1 is `done` again
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 1, out + err
    assert git(world.repo, "rev-parse", "HEAD") == head


# ---------------- AC-266.3: rebuilt on main, same PR, merged ----------------

def test_an_accepted_re_plan_merges_main_and_takes_mains_version_of_the_paths(world, capsys):  # AC-266.3
    conflict_in_f(world)
    pre = git(world.repo, "rev-parse", "HEAD")
    start_replan(world, capsys)
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    assert out.startswith("RE-PLANNED t1 after a land conflict in "), out
    git(world.repo, "fetch", "-q", "origin")
    assert is_ancestor(world.repo, "origin/main", "HEAD") and is_ancestor(world.repo, pre, "HEAD")   # merged on top, no rewrite
    assert (world.repo / "f.txt").read_text() == MAIN_F != FEATURE_F
    assert "status: building" in (world.repo / SPEC_DIR / "spec.md").read_text()
    log = git(world.repo, "log", "--format=%B", f"{pre}..HEAD")
    assert "Replan-Kind: land" in log and "Replan-Task: t1 with=main" in log and "Signed-off-by:" in log
    assert tasks(world.repo)["t1"]["files"] == ["f.txt", "notes.txt"] and not tasks(world.repo)["t1"].get("done")
    assert not changed_have_markers(world.repo, pre)


def test_state_names_the_re_plan_as_a_land_re_plan(world, capsys):  # AC-266.3
    conflict_in_f(world)
    replanned(world, capsys)
    rc, out, err = build(world, capsys, "state", "--json")
    assert rc == 0, err
    data = json.loads(out)
    assert [r["kind"] for r in data["replans"]] == ["land"] and data["pending"] == []
    assert data["land"]["state"] == "planned"


def test_the_rebuilt_pr_is_pushed_without_force_landed_and_merges_main(world, capsys, monkeypatch):  # AC-266.3
    conflict_in_f(world)
    main_before = world.main_tip()
    replanned(world, capsys)
    before_push = world.pr_head()
    feature_commit_local(world, {"f.txt": "one\nmain line\nfeature rebuilt on main\nthree\n"}, "merge(t1): rebuilt on main")
    import spec
    assert spec.main(["--repo", str(world.repo), "task-done", "007", "t1"]) == 0
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", "chore(plan): t1 done")
    st = ship.load_state(world.repo)
    st["phase"] = "pr"                                                      # the build is done: the product's own PR step pushes
    ship.save_state(world.repo, st)
    rc, out, err, git_calls, gh_calls = ship_pr(world, capsys, monkeypatch)
    assert rc == 0, out + err
    pushes = [c for c in git_calls if c[:2] == ["git", "push"]]
    assert pushes and not any(f in c for c in pushes for f in ("--force", "-f", "--force-with-lease", "--force-if-includes")), pushes
    assert is_ancestor(world.bare, before_push, world.pr_head())            # a fast-forward of the PR head
    assert not [c for c in gh_calls if c[:2] == ["pr", "create"]]           # the same PR, not a new one
    st = ship.load_state(world.repo)
    assert st["pr"] == PR_URL and st["phase"] == "land"
    rc, out, err = land(world, capsys)
    assert rc == 0, out + err
    [merged] = world.events("merged")
    assert is_ancestor(world.bare, main_before, merged["head"]) and is_ancestor(world.bare, world.pre, merged["head"])
    assert not has_markers(world, merged["head"])
    assert "feature rebuilt on main" in world.bare_git("show", f"{merged['head']}:f.txt")
    assert "back to build" not in out


def feature_commit_local(world, files: dict[str, str], msg: str) -> None:
    """A commit on the PR branch that is not pushed: the product's PR step pushes it."""
    for name, text in files.items():
        (world.repo / name).write_text(text)
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", msg)


def test_the_run_records_the_land_re_plan_and_the_pr_body_block_renders_it(world, store, capsys, monkeypatch):  # AC-266.3
    import runs
    import runs_built
    conflict_in_f(world)
    start_replan(world, capsys)
    st = state(world)
    rec = runs_built.find(st["run_id"])
    [entry] = rec["land_replans"]
    assert entry["pr"] == PR_URL and entry["paths"] == ["f.txt"] and entry["tasks"] == ["t1"]
    monkeypatch.setattr(runs, "current_run", lambda r: st["run_id"])
    body_file = world.tmp / "body.md"
    body = ship._built_block(world.repo, st, "## Summary\n", body_file)
    assert f"- land re-plan: {PR_URL} conflicts with main in f.txt; reopened t1" in body.splitlines()


def test_the_pr_block_names_the_land_re_plan_with_paths_and_tasks(world, store):  # AC-266.3
    import runs_built
    rec = {"run_id": "run-266", "kind": "ship", "spec": "007",
           "land_replans": [{"pr": PR_URL, "paths": ["f.txt"], "tasks": ["t1"], "at": "2026-12-22T10:00:00"}]}
    block = runs_built.render(runs_built.collect(rec, world.repo))
    assert f"- land re-plan: {PR_URL} conflicts with main in f.txt; reopened t1" in block.splitlines()


# ---------------- AC-266.4: the bounds ----------------

def test_a_path_no_task_changed_is_a_blocker_that_escalates_and_changes_nothing(world, capsys):  # AC-266.4
    # Name and tag kept for test-diff: since the amendment the path is no blocker; the architect gets it as UNASSIGNED.
    conflict_in_unowned(world)
    go_back(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert "UNASSIGNED extra.txt" in out and "STOPPED" not in out
    st = state(world)
    assert st["phase"] == "build" and "escalated" not in st
    assert git(world.repo, "rev-parse", "HEAD") == head
    clean_checkout(world)


def test_an_aborted_re_plan_leaves_the_branch_and_escalates_naming_the_paths(world, capsys):  # AC-266.4
    conflict_in_f(world)
    start_replan(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-abort", "--reason", "the architect found a blocker")
    assert rc == 0, out + err
    assert any(ln.startswith("STOPPED: ") and "f.txt" in ln for ln in out.splitlines()), out
    st = state(world)
    assert st["phase"] == "land" and st["cause"] == "decision" and "f.txt" in st["escalated"]
    assert land_replan(world)["state"] == "stopped"
    assert git(world.repo, "rev-parse", "HEAD") == head
    clean_checkout(world)
    assert tasks(world.repo)["t1"]["done"] is True                           # the plan is as it was before the re-plan


def test_a_re_plan_whose_merge_leaves_conflict_markers_is_reset_and_escalates(world, capsys):  # AC-266.4
    conflict_in_f(world)
    world.other_commit({"notes.md": "<<<<<<< a line that only looks like a marker\n"})
    start_replan(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 4, out + err
    stop = [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]
    assert len(stop) == 1 and "f.txt" in stop[0], out
    assert git(world.repo, "rev-parse", "HEAD") == head                     # reset to the head before the re-plan
    clean_checkout(world)
    assert committed_tasks(world.repo)["t1"]["done"] is True and tasks(world.repo)["t1"]["done"] is True
    st = state(world)
    assert st["phase"] == "land" and st["cause"] == "decision" and "f.txt" in st["escalated"]
    assert land_replan(world)["state"] == "stopped"
    rc, out, err = build(world, capsys, "state", "--json")
    assert rc == 0, err
    assert json.loads(out)["pending"] == []                                 # the pending conflict is cleared


def test_a_re_plan_refused_twice_is_aborted_and_the_branch_stays_as_it_was(world, capsys):  # AC-266.4
    conflict_in_f(world)
    start_replan(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    for _ in range(2):
        git(world.repo, "checkout", "-q", "--", SPEC_DIR)                   # t1 stays done: the check refuses
        rc, out, err = build(world, capsys, "replan-commit")
        assert rc == 1, out + err
        assert git(world.repo, "rev-parse", "HEAD") == head
    rc, out, err = build(world, capsys, "replan-abort", "--reason", "the re-plan was refused twice")
    assert rc == 0, out + err
    assert any(ln.startswith("STOPPED: ") and "f.txt" in ln for ln in out.splitlines()), out
    st = state(world)
    assert st["phase"] == "land" and st["cause"] == "decision" and "f.txt" in st["escalated"]
    assert git(world.repo, "rev-parse", "HEAD") == head
    clean_checkout(world)


# ---------------- AC-266.5: one land re-plan per run ----------------

def test_a_second_conflict_after_a_land_re_plan_escalates_instead_of_re_planning(world, capsys):  # AC-266.5
    conflict_in_f(world)
    st = state(world)
    st["land_replan"] = {"count": 1}
    ship.save_state(world.repo, st)
    tip, head = git(world.repo, "rev-parse", "HEAD"), world.pr_head()
    rc, out, err = land(world, capsys)
    assert rc == 1, out + err
    stops = [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]
    assert len(stops) == 1, out + err
    stop = stops[0]
    assert "f.txt" in stop and "one land re-plan was already made" in stop and "back to build" not in out
    st = state(world)
    assert st["cause"] == "decision" and st["phase"] == "land" and "f.txt" in st["escalated"]
    assert world.events("merged") == [] and git(world.repo, "rev-parse", "HEAD") == tip and world.pr_head() == head
    clean_checkout(world)


def test_the_count_of_the_run_rises_with_the_re_plan_and_a_second_conflict_stops(world, capsys):  # AC-266.5
    conflict_in_f(world)
    replanned(world, capsys)
    assert land_replan(world)["count"] == 1
    feature_commit(world, {"f.txt": "one\nrebuilt\nthree\n"}, "merge(t1): rebuilt")
    world.other_commit({"f.txt": "one\nmain again\nthree\n"})
    st = state(world)
    st["phase"] = "land"
    ship.save_state(world.repo, st)
    rc, out, err = land(world, capsys)
    assert rc == 1 and "one land re-plan was already made" in out, out + err
    assert state(world)["cause"] == "decision"


# ---------------- AC-266.7: what stays (guard) ----------------

def test_a_conflict_the_land_settles_itself_merges_without_a_re_plan(world, capsys):  # AC-266.7
    world.feature_adds_spec(199)
    world.other_adds_spec(108)
    rc, out, err = land(world, capsys)
    assert rc == 0, out + err
    assert len(world.events("merged")) == 1 and "back to build" not in out and "land_replan" not in state(world)


def test_pr_wait_merge_outside_a_ship_still_stops_for_a_hand_written_conflict(world, capsys):  # AC-266.7
    conflict_in_f(world)
    capsys.readouterr()
    rc = world.land("pr")
    cap = capsys.readouterr()
    assert rc == 1 and "rebase is a human decision" in cap.err and "f.txt" in cap.err
    assert "back to build" not in cap.out + cap.err and world.events("merged") == []
    assert "land_replan" not in state(world)
