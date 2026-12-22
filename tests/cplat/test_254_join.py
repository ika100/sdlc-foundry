"""Spec 254 acceptance tests: the ship's join of the background land (AC-254.5 to AC-254.8), `spec_land_join.join` and `.guard`.

Real git on the world of land171_world.py (a bare origin, the ship's clone on `feature/007-price-alerts`, a second clone that moves
`main`); the land itself is the `Bg` seams of support254: the spec PR "merges" when a test says so and deletes the remote branch.
"""
import json

import pytest

import spec
from land171_world import make_world
from support237 import mod
from support254 import BRANCH, SPEC_ID, URL, Bg, git, isolate, started, stop_record, write_log

SPEC_DIR = f"docs/specs/{SPEC_ID}/"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    return make_world(tmp_path, monkeypatch)


@pytest.fixture()
def j(world, monkeypatch):
    """The join module, the Bg seams and a started land whose spec PR has merged on `main` (a change by someone else on top)."""
    j = mod("spec_land_join")
    j.bg = Bg(monkeypatch)
    world.local_commit("plan.txt", "the plan\n", "docs(plan): the plan")
    j.rec = started(world.repo, j.bg)
    return j


def landed(world, j, *, delete_branch=True, main_change=True):
    """GitHub merged the spec PR and deleted its branch; `main` moved on."""
    if main_change:
        world.other_commit({"g.txt": "from main\n"})
    if delete_branch:
        world.bare_git("branch", "-D", BRANCH)
    j.bg.states[URL] = "merged"
    j.bg.live.clear()


def join(j, world, **kw):
    return j.join(world.repo, SPEC_ID, timeout=kw.pop("timeout", 0.3), poll=kw.pop("poll", 0.05), cleanup_wait=kw.pop("cleanup_wait", 0),
                  sleep=kw.pop("sleep", lambda s: None), **kw)


def test_the_join_of_a_spec_without_a_land_record_is_empty_ac_254_5(world, monkeypatch):  # AC-254.5
    j = mod("spec_land_join")
    bg = Bg(monkeypatch)
    head = git(world.repo, "rev-parse", "HEAD")
    assert j.join(world.repo, SPEC_ID, sleep=lambda s: None) == [] and bg.asked == []
    assert git(world.repo, "rev-parse", "HEAD") == head


# ---------------- AC-254.5, AC-254.6: the join merges origin/main and pushes nothing ----------------

def test_a_merged_land_is_joined_by_merging_origin_main_into_the_branch_ac_254_6(world, j):  # AC-254.6
    plan_commit = git(world.repo, "rev-parse", "HEAD")
    landed(world, j)
    lines = join(j, world)
    assert any("landed" in ln and BRANCH in ln for ln in lines)
    assert (world.repo / "g.txt").read_text() == "from main\n" and (world.repo / "plan.txt").exists()
    assert git(world.repo, "rev-list", "--parents", "-n1", "HEAD").split()[1] == plan_commit    # a merge on top, never a rebase
    assert len(git(world.repo, "rev-list", "--parents", "-n1", "HEAD").split()) == 3
    git(world.repo, "merge-base", "--is-ancestor", plan_commit, "HEAD")
    git(world.repo, "merge-base", "--is-ancestor", "origin/main", "HEAD")


def test_the_join_pushes_nothing_ac_254_5(world, j):  # AC-254.5
    landed(world, j)
    main_before = world.main_tip()
    join(j, world)
    assert world.main_tip() == main_before and world.bare_git("branch", "--list", BRANCH) == ""   # feature/<id> is not on origin again


def test_the_join_deletes_the_record_ac_254_6(world, j):  # AC-254.6
    landed(world, j)
    join(j, world)
    assert j.bg.m.load(world.repo, SPEC_ID) is None


def test_the_spec_folder_of_the_branch_is_kept_when_the_ship_moved_the_spec_on_ac_254_6(world, j):  # AC-254.6
    s = world.repo / SPEC_DIR / "spec.md"
    spec.set_status(spec.read(s.parent), "building", None)       # build Phase 0, committed on the branch
    git(world.repo, "commit", "-qam", "docs(spec): start building")
    landed(world, j)
    join(j, world)
    assert "status: building" in s.read_text()


def test_the_join_stops_when_the_spec_on_main_is_not_the_approved_spec_ac_254_6(world, j):  # AC-254.6
    s = world.repo / SPEC_DIR / "spec.md"
    world.other_commit({SPEC_DIR + "spec.md": s.read_text().replace("Traders miss moves.", "Someone else edited it.")})
    landed(world, j, main_change=False)
    head = git(world.repo, "rev-parse", "HEAD")
    with pytest.raises(j.SpecDiffers) as e:
        join(j, world)
    assert e.value.reason.startswith(f"spec {SPEC_ID} on origin/main differs from the approved spec {j.rec['head'][:7]}")
    assert git(world.repo, "rev-parse", "HEAD") == head


def test_the_join_stops_on_uncommitted_changes_of_tracked_files_ac_254_6(world, j):  # AC-254.6
    landed(world, j)
    (world.repo / "plan.txt").write_text("edited, not committed\n")
    with pytest.raises(j.Stopped) as e:
        join(j, world)
    assert e.value.reason == f"{BRANCH} has uncommitted changes: commit them, then run the step again"


def test_a_conflict_outside_the_spec_folder_stops_the_join_and_aborts_the_merge_ac_254_6(world, j):  # AC-254.6
    world.other_commit({"f.txt": "one\nmain line\nthree\n"})
    (world.repo / "f.txt").write_text("one\nfeature line\nthree\n")
    git(world.repo, "commit", "-qam", "feat: edit f")
    landed(world, j, main_change=False)
    head = git(world.repo, "rev-parse", "HEAD")
    with pytest.raises(j.Stopped) as e:
        join(j, world)
    assert "f.txt" in e.value.reason
    assert git(world.repo, "rev-parse", "HEAD") == head and git(world.repo, "status", "--porcelain") == ""


def test_a_remote_branch_that_stays_stops_the_join_after_the_wait_ac_254_5(world, j):  # AC-254.5  (A2)
    landed(world, j, delete_branch=False)
    with pytest.raises(j.BranchKept) as e:
        join(j, world, cleanup_wait=0)
    assert e.value.reason == f"spec PR {URL} merged, but origin still has {BRANCH} after 60 s"


def test_a_remote_branch_that_goes_within_the_wait_lets_the_join_go_on_ac_254_5(world, j):  # AC-254.5  (A2)
    landed(world, j, delete_branch=False)
    slept = []

    def sleep(s):
        slept.append(s)
        world.bare_git("branch", "-D", BRANCH)
    join(j, world, cleanup_wait=60, poll=1, sleep=sleep)
    assert slept and (world.repo / "g.txt").exists()


# ---------------- AC-254.5: the join waits for a land in progress ----------------

def test_a_land_in_progress_is_waited_for_then_joined_ac_254_5(world, j):  # AC-254.5
    world.other_commit({"g.txt": "from main\n"})
    polls = []

    def sleep(s):
        polls.append(s)
        if len(polls) == 2:
            world.bare_git("branch", "-D", BRANCH)
            j.bg.states[URL] = "merged"
            j.bg.live.clear()
    lines = join(j, world, sleep=sleep, timeout=100, poll=1)
    assert len(polls) >= 2 and lines[0].startswith(f"waiting for spec PR {URL} to land (log ") and (world.repo / "g.txt").exists()


def test_a_land_that_is_still_running_at_the_timeout_stops_the_join_ac_254_5(world, j):  # AC-254.5
    with pytest.raises(j.NotLanded) as e:
        j.join(world.repo, SPEC_ID, timeout=0.2, poll=0.05, cleanup_wait=0)
    assert e.value.reason.startswith(f"spec PR {URL} did not land: still landing after ")


# ---------------- AC-254.7: the land did not merge ----------------

def test_a_land_that_did_not_merge_stops_the_join_with_the_last_result_line_ac_254_7(world, j, tmp_path):  # AC-254.7
    j.bg.live.clear()
    rec = j.bg.m.load(world.repo, SPEC_ID)
    path = world.repo / ".git" / "cplat-spec-land" / f"{SPEC_ID}.json"
    path.write_text(json.dumps({**rec, "log": write_log(tmp_path, "waiting\nRED: 1 of 3 check(s) failed on x\n")}))
    head = git(world.repo, "rev-parse", "HEAD")
    with pytest.raises(j.NotLanded) as e:
        join(j, world)
    assert e.value.reason == f"spec PR {URL} did not land: RED: 1 of 3 check(s) failed on x"
    assert isinstance(e.value, j.Stopped)
    assert git(world.repo, "rev-parse", "HEAD") == head and j.bg.m.load(world.repo, SPEC_ID) is not None   # plan kept, record kept


def test_a_dead_land_process_without_a_log_says_it_ended_without_a_result_ac_254_7(world, j):  # AC-254.7
    j.bg.live.clear()
    path = world.repo / ".git" / "cplat-spec-land" / f"{SPEC_ID}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "log": None}))
    with pytest.raises(j.NotLanded) as e:
        join(j, world)
    assert e.value.reason.endswith("the land process ended without a result")


def test_a_closed_pr_stops_the_join_ac_254_7(world, j):  # AC-254.7
    j.bg.live.clear()
    j.bg.states[URL] = "closed"
    with pytest.raises(j.NotLanded):
        join(j, world)


# ---------------- AC-254.8: the spec changed while landing ----------------

def test_a_stopped_land_stops_the_join_with_the_changed_reason_ac_254_8(world, j):  # AC-254.8
    j.bg.m.stop(world.repo, SPEC_ID, f"spec {SPEC_ID} changed while landing: approve it again")
    with pytest.raises(j.SpecChanged) as e:
        join(j, world)
    assert e.value.reason == f"spec {SPEC_ID} changed while landing: approve it again" and isinstance(e.value, j.Stopped)


def test_the_guard_raises_for_a_changed_spec_and_asks_github_nothing_ac_254_8(world, j):  # AC-254.8
    j.guard(world.repo, SPEC_ID)                                  # landing: nothing
    stop_record(world.repo, SPEC_ID, f"spec {SPEC_ID} changed while landing: approve it again")
    j.bg.asked.clear()
    with pytest.raises(j.SpecChanged):
        j.guard(world.repo, SPEC_ID)
    assert j.bg.asked == []


def test_the_guard_of_a_spec_without_a_record_is_silent_ac_254_8(world, monkeypatch):  # AC-254.8
    j = mod("spec_land_join")
    Bg(monkeypatch)
    assert j.guard(world.repo, SPEC_ID) is None
