"""Spec 270 acceptance tests that need no dispatcher world: unit isolation (AC-270.3, AC-270.6), the land of a moved main
(AC-270.5), shared git locks (AC-270.6), overlap of plan paths (AC-270.4) and the reporting of waits and parallel ships (AC-270.9).

Contract: design.md, `dispatch_slots`, Unit environment, Shared git locks, Wait follow-up record, `cplat platform runs report`.
Modules that spec 270 adds are imported inside the test, so each test fails on its own.
"""
import datetime as dt
import os
import subprocess
import time

import pytest

import core
import gitlock
from core import PlatformError


def sh(cwd, *args, env=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, text=True, capture_output=True, env=env).stdout.strip()


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    (tmp_path / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n")
    r = tmp_path / "main"
    r.mkdir()
    sh(r, "init", "-q", "-b", "main")
    (r / "a").write_text("a")
    sh(r, "add", "-A")
    sh(r, "commit", "-qm", "init")
    return r


# ---------------- AC-270.3: the unit environment (private TMPDIR, no git gc, shared ref locks waited out) ----------------

def test_two_worktrees_get_two_short_private_temp_dirs_ac_270_3(tmp_path):  # AC-270.3
    import dispatch_isolation as di
    a, b = tmp_path / "wt-a", tmp_path / "wt-b"
    a.mkdir()
    b.mkdir()
    ea, eb = di.unit_env(a, {}), di.unit_env(b, {})
    try:
        assert ea["TMPDIR"] != eb["TMPDIR"] and len(ea["TMPDIR"]) < 40
        for e in (ea, eb):
            assert os.path.isdir(e["TMPDIR"]) and (os.stat(e["TMPDIR"]).st_mode & 0o777) == 0o700
        assert di.tmp_dir(a) == di.tmp_dir(a) and str(di.tmp_dir(a)) == ea["TMPDIR"]
    finally:
        di.remove_tmp(a)
        di.remove_tmp(b)
    assert not os.path.exists(ea["TMPDIR"]) and not os.path.exists(eb["TMPDIR"])


def test_unit_env_keeps_existing_git_config_entries_and_turns_gc_off_ac_270_3(tmp_path):  # AC-270.3
    import dispatch_isolation as di
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "a.b", "GIT_CONFIG_VALUE_0": "c", "KEEP": "1"}
    out = di.unit_env(tmp_path, env)
    try:
        assert env == {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "a.b", "GIT_CONFIG_VALUE_0": "c", "KEEP": "1"}   # the input stays
        assert out["KEEP"] == "1" and out["GIT_CONFIG_COUNT"] == "3"
        assert (out["GIT_CONFIG_KEY_0"], out["GIT_CONFIG_VALUE_0"]) == ("a.b", "c")
        assert (out["GIT_CONFIG_KEY_1"], out["GIT_CONFIG_VALUE_1"]) == ("gc.auto", "0")
        assert (out["GIT_CONFIG_KEY_2"], out["GIT_CONFIG_VALUE_2"]) == ("maintenance.auto", "false")
    finally:
        di.remove_tmp(tmp_path)


def test_git_under_the_unit_env_runs_no_automatic_gc_ac_270_3(repo):  # AC-270.3
    import dispatch_isolation as di
    out = di.unit_env(repo, dict(os.environ))
    try:
        assert sh(repo, "config", "gc.auto", env=out) == "0"
        assert sh(repo, "config", "maintenance.auto", env=out) == "false"
    finally:
        di.remove_tmp(repo)


# ---------------- AC-270.4: the overlap of two plan paths ----------------

def test_plan_files_are_the_files_of_tasks_not_done_ac_270_4():  # AC-270.4
    import dispatch_slots
    text = ("---\nspec_id: 1-x\nshape: platform\ntasks:\n"
            "  - {id: t1, title: a, files: [src/a.py, ./src/b.py], covers: [AC-1.1], done: true}\n"
            "  - {id: t2, title: b, files: [src/c.py, docs/d/], covers: [AC-1.1]}\n"
            "  - {id: t3, title: c, files: [gitops/x.yaml], covers: [AC-1.1], repo: gitops}\n---\n")
    assert dispatch_slots.plan_files(text) == frozenset({"src/c.py", "docs/d/"})
    assert dispatch_slots.plan_files(None) is None and dispatch_slots.plan_files("not a plan") is None


def test_overlapping_matches_files_directories_and_globs_ac_270_4(tmp_path):  # AC-270.4
    import dispatch_slots
    (tmp_path / "pkg").mkdir()
    both = dispatch_slots.overlapping
    assert both(frozenset({"a.py", "b.py"}), frozenset({"b.py", "c.py"})) == ["b.py"]
    assert both(frozenset({"docs/x.md", "docs/y/z.md"}), frozenset({"docs/"})) == ["docs/x.md", "docs/y/z.md"]
    assert both(frozenset({"pkg/m.py"}), frozenset({"pkg"}), tmp_path) == ["pkg/m.py"]          # an existing directory is a prefix
    assert both(frozenset({"scripts/cplat/a.py", "other.py"}), frozenset({"scripts/cplat/*.py"})) == ["scripts/cplat/a.py"]
    assert both(frozenset({"a.py"}), frozenset({"b.py"})) == []
    assert both(frozenset({"docsx/a.md"}), frozenset({"docs/"})) == []                           # a prefix is a path segment


def test_a_unit_that_ended_no_longer_holds_an_overlap_ac_270_4():  # AC-270.4
    import dispatch_slots
    held = dispatch_slots.Holder(name="spec-259.1", item="spec-259", source="unit", files=frozenset({"src/a.py"}))
    ships = dispatch_slots.ShipSlots(total=2, configured=True, cap=2, cap_reason=None, holders=[held])
    assert ships.overlap(frozenset({"src/a.py", "src/b.py"})) == "spec-259.1: src/a.py"
    assert ships.overlap(None) is None and ships.overlap(frozenset({"src/z.py"})) is None
    ships.holders.clear()                                         # the unit ended
    assert ships.overlap(frozenset({"src/a.py"})) is None


def test_busy_names_the_holders_once_the_cap_is_reached_ac_270_1():  # AC-270.1
    import dispatch_slots as ds
    u = ds.Holder(name="spec-259.1", item="spec-259", source="unit", files=None)
    ships = ds.ShipSlots(total=2, configured=True, cap=2, cap_reason=None, holders=[u])
    assert ships.busy() is None
    ships.take("spec-260", None)
    assert ships.busy() == "spec-259.1, spec-260"


# ---------------- AC-270.5: a land finds main moved ----------------

def test_a_land_finding_main_moved_merges_main_into_the_branch_and_checks_that_head_ac_270_5(tmp_path, monkeypatch):  # AC-270.5
    import land_merge
    import ship
    from land171_world import BRANCH, PR_URL, git, make_world
    from core import run
    w = make_world(tmp_path, monkeypatch)
    w.other_commit({"other.txt": "from another unit\n"})                   # main moved since the branch point
    watch = ship.CheckWatch(w.repo, PR_URL, 300)
    rounds = land_merge.Rounds()
    status, *_ = land_merge.wait_green(w.repo, PR_URL, watch, 900, 1, rounds, run)
    assert status == "green"
    out = land_merge.settle(w.repo, PR_URL, watch, 900, 1, rounds, run, None)
    assert out.status == "merged"
    [merged] = w.events("merged")
    assert "from another unit" in w.bare_git("show", f"{merged['head']}:other.txt")      # the merged head holds main's change
    checked = [c["sha"] for c in w.calls() if c.get("kind") == "checks"]
    assert merged["head"] in checked                                                      # and the checks ran on that head
    assert git(w.repo, "branch", "--list", BRANCH) == ""


def test_a_land_conflicting_with_main_is_never_resolved_by_hand_ac_270_5(tmp_path, monkeypatch):  # AC-270.5
    import land_merge
    import ship
    from land171_world import BRANCH, PR_URL, git, make_world
    from core import run
    w = make_world(tmp_path, monkeypatch)
    (w.repo / "f.txt").write_text("one\nfeature line\nthree\n")
    git(w.repo, "commit", "-qam", "feat: edit f")
    git(w.repo, "push", "-q", "origin", BRANCH)
    w.other_commit({"f.txt": "one\nmain line\nthree\n"})
    head = git(w.repo, "rev-parse", "HEAD")
    with pytest.raises(land_merge.Unresolvable) as e:
        land_merge.regenerate(w.repo, PR_URL, ship.CheckWatch(w.repo, PR_URL, 300), land_merge.Rounds(), run)
    assert "f.txt" in str(e.value) and "<<<<<<<" not in (w.repo / "f.txt").read_text()
    assert git(w.repo, "rev-parse", "HEAD") == head and git(w.repo, "status", "--porcelain") == ""


# ---------------- AC-270.6 (guard): git locks of other units; the two tests after it are AC-270.3 (new wait for a shared lock) ----------------

def test_a_lock_in_another_worktrees_git_dir_does_not_block_this_one_ac_270_6(repo, tmp_path):  # AC-270.6
    a, b = tmp_path / "wt-a", tmp_path / "wt-b"
    sh(repo, "worktree", "add", "-q", "-b", "unit-a", str(a))
    sh(repo, "worktree", "add", "-q", "-b", "unit-b", str(b))
    (b / "x").write_text("x")
    (a / "y").write_text("y")
    other = gitlock.git_dir(b)
    (other / "index.lock").write_text("")
    (other / "HEAD.lock").write_text("")
    core.run(["git", "add", "-A"], cwd=a)
    core.run(["git", "-c", "commit.gpgsign=false", "commit", "-qm", "unit a"], cwd=a)
    assert sh(a, "log", "-1", "--format=%s") == "unit a"
    assert (other / "index.lock").exists()                              # the other unit's lock is untouched


def test_a_unit_writes_only_its_own_git_dir_and_branch_refs_ac_270_6(repo, tmp_path):  # AC-270.6
    a, b = tmp_path / "wt-a", tmp_path / "wt-b"
    sh(repo, "worktree", "add", "-q", "-b", "unit-a", str(a))
    sh(repo, "worktree", "add", "-q", "-b", "unit-b", str(b))
    own, other = gitlock.git_dir(a), gitlock.git_dir(b)
    assert own != other and own.parent == other.parent                  # one git dir per worktree
    before_b = {p.name: p.read_bytes() for p in other.iterdir() if p.is_file()}
    ref_b = sh(repo, "rev-parse", "unit-b")
    (a / "y").write_text("y")
    core.run(["git", "add", "-A"], cwd=a)
    core.run(["git", "-c", "commit.gpgsign=false", "commit", "-qm", "unit a"], cwd=a)
    assert sh(repo, "rev-parse", "unit-a") != ref_b                      # the own branch moved
    assert sh(repo, "rev-parse", "unit-b") == ref_b                      # the other branch did not
    assert {p.name: p.read_bytes() for p in other.iterdir() if p.is_file()} == before_b   # nothing written into the other git dir


def test_a_ref_lock_of_another_branch_does_not_block_this_units_commit_ac_270_6(repo, tmp_path):  # AC-270.6
    a = tmp_path / "wt-a"
    sh(repo, "worktree", "add", "-q", "-b", "unit-a", str(a))
    lock = repo / ".git" / "refs" / "heads" / "unit-b.lock"             # another unit's ref update is in progress
    lock.write_text("")
    (a / "y").write_text("y")
    core.run(["git", "add", "-A"], cwd=a)
    core.run(["git", "-c", "commit.gpgsign=false", "commit", "-qm", "unit a"], cwd=a)
    assert sh(a, "log", "-1", "--format=%s") == "unit a" and lock.exists()


def test_shared_lock_sees_a_ref_lock_of_the_shared_git_dir_but_not_the_own_one_ac_270_3(repo, tmp_path):  # AC-270.3
    wt = tmp_path / "wt"
    sh(repo, "worktree", "add", "-q", "-b", "unit", str(wt))
    common, own = repo / ".git", gitlock.git_dir(wt)
    ref = f"fatal: cannot lock ref 'refs/heads/x': Unable to create '{common}/refs/heads/x.lock': File exists."
    packed = f"fatal: Unable to create '{common}/packed-refs.lock': File exists."
    mine = f"fatal: Unable to create '{own}/HEAD.lock': File exists."
    assert gitlock.shared_lock(ref, wt) and gitlock.shared_lock(packed, wt)
    assert gitlock.shared_lock(mine, wt) is None
    assert gitlock.shared_lock("fatal: not a git repository", wt) is None
    assert gitlock.SHARED_LOCK_MAX_WAIT == 30.0


def _locked_ref(repo):
    lock = repo / ".git" / "refs" / "heads" / "topic.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("")
    return lock


def test_a_ref_lock_of_another_unit_is_waited_out_with_backoff_ac_270_3(repo, monkeypatch, capsys):  # AC-270.3
    lock = _locked_ref(repo)
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        if len(slept) == 2:
            lock.unlink()                                               # the other unit finished its ref update

    monkeypatch.setattr(core, "sleep", sleep)
    core.run(["git", "update-ref", "refs/heads/topic", "HEAD"], cwd=repo)
    assert slept == [1, 2]
    assert sh(repo, "rev-parse", "topic") == sh(repo, "rev-parse", "HEAD")
    err = capsys.readouterr().err
    assert "is held by another git process; trying again in 1 s" in err and "trying again in 2 s" in err


def test_a_ref_lock_held_for_more_than_30_seconds_fails_with_the_git_error_ac_270_3(repo, monkeypatch):  # AC-270.3
    _locked_ref(repo)
    slept = []
    monkeypatch.setattr(core, "sleep", slept.append)
    with pytest.raises(PlatformError, match="cannot lock ref"):
        core.run(["git", "update-ref", "refs/heads/topic", "HEAD"], cwd=repo)
    assert slept == [1, 2, 4, 8] and sum(slept) <= 30


# ---------------- AC-270.9: waits and the report ----------------

@pytest.fixture()
def waits(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    import runs
    written = []

    def dispatch_wait(repo, item, spec, reason, start, end):
        written.append({"repo": repo, "item": item, "reason": reason, "start": start, "end": end})

    monkeypatch.setattr(runs, "dispatch_wait", dispatch_wait, raising=False)
    return written


def hold(item, reason, detail=None):
    return {"item": item, "reason": reason, "detail": detail}


def secs(record):
    def at(x):
        return x if isinstance(x, dt.datetime) else dt.datetime.fromisoformat(str(x).replace("Z", "")).replace(tzinfo=None)
    return (at(record["end"]) - at(record["start"])).total_seconds()


T0 = dt.datetime(2026, 12, 21, 9, 0, 0)
SLUG = "acme/shop-api"


def test_a_ship_busy_hold_becomes_one_wait_record_when_it_ends_ac_270_9(waits):  # AC-270.9
    import dispatch_waits
    dispatch_waits.observe(SLUG, [hold("spec-008", "ship-busy", "spec-007.1")], T0)
    for minutes in range(5, 60, 10):                                    # the dispatcher keeps looking: no gap of 15 minutes
        dispatch_waits.observe(SLUG, [hold("spec-008", "ship-busy", "spec-007.1")], T0 + dt.timedelta(minutes=minutes))
    assert waits == []                                                   # still waiting: nothing written yet
    dispatch_waits.observe(SLUG, [], T0 + dt.timedelta(hours=1))
    [rec] = waits
    assert (rec["repo"], rec["item"], rec["reason"]) == (SLUG, "spec-008", "ship-busy") and secs(rec) == 3600


def test_other_hold_reasons_are_not_waits_ac_270_9(waits):  # AC-270.9
    import dispatch_waits
    dispatch_waits.observe(SLUG, [hold("spec-008", "budget", "daily budget")], T0)
    dispatch_waits.observe(SLUG, [], T0 + dt.timedelta(hours=1))
    assert waits == []


def test_a_changed_reason_closes_one_wait_and_opens_another_ac_270_9(waits):  # AC-270.9
    import dispatch_waits
    dispatch_waits.observe(SLUG, [hold("spec-008", "ship-busy", "spec-007.1")], T0)
    for minutes in (10, 20, 30):
        dispatch_waits.observe(SLUG, [hold("spec-008", "overlaps", "spec-007.1: a.py")], T0 + dt.timedelta(minutes=minutes))
    dispatch_waits.observe(SLUG, [], T0 + dt.timedelta(minutes=40))
    assert [(w["reason"], secs(w)) for w in waits] == [("ship-busy", 600), ("overlaps", 1800)]


def test_a_gap_of_more_than_15_minutes_closes_the_wait_at_the_last_cycle_that_saw_it_ac_270_9(waits):  # AC-270.9
    import dispatch_waits
    dispatch_waits.observe(SLUG, [hold("spec-008", "ship-busy", "spec-007.1")], T0)
    dispatch_waits.observe(SLUG, [hold("spec-008", "ship-busy", "spec-007.1")], T0 + dt.timedelta(minutes=10))
    dispatch_waits.observe(SLUG, [], T0 + dt.timedelta(hours=2))        # the dispatcher was away
    assert [secs(w) for w in waits] == [600]


def test_a_wait_across_local_midnight_is_split_there_ac_270_9(waits):  # AC-270.9
    import dispatch_waits
    late = dt.datetime(2026, 12, 21, 23, 50, 0)
    held = [hold("spec-008", "overlaps", "spec-007.1: a.py")]
    dispatch_waits.observe(SLUG, held, late)
    dispatch_waits.observe(SLUG, held, dt.datetime(2026, 12, 21, 23, 58, 0))
    dispatch_waits.observe(SLUG, held, dt.datetime(2026, 12, 22, 0, 6, 0))      # crosses midnight: closed there, opened again
    dispatch_waits.observe(SLUG, [], dt.datetime(2026, 12, 22, 0, 15, 0))
    assert [secs(w) for w in waits] == [600, 900]


def test_the_wait_follow_up_helper_buffers_a_dispatch_wait_record_ac_270_9(monkeypatch):  # AC-270.9
    import runs
    items = []
    monkeypatch.setattr(runs, "_buffer_followups", lambda recs: items.extend(recs) or None)
    assert runs.dispatch_wait(SLUG, "spec-008", "008-x", "ship-busy", "2026-12-21T09:00:00Z", "2026-12-21T10:00:00Z") is None
    [rec] = items
    assert rec["followup"] == "dispatch-wait" and rec["signature"] == "dispatch-wait" and rec["run_id"].startswith("wait-")
    assert (rec["repo"], rec["item"], rec["spec"], rec["reason"]) == (SLUG, "spec-008", "008-x", "ship-busy")
    assert (rec["from"], rec["to"]) == ("2026-12-21T09:00:00Z", "2026-12-21T10:00:00Z") and rec["schema"] == 1


@pytest.fixture()
def utc(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def ship_record(rid, spec, start, end, outcome="done", repo=SLUG):
    return {"schema": 1, "run_id": rid, "kind": "dispatch", "repo": repo, "spec": spec, "platform_version": "5.0.0", "mode": "headless",
            "started_at": start, "ended_at": end, "phases": [], "ci_rounds": 1, "reruns": [], "escalation": None, "filed": [],
            "outcome": outcome, "resumes": None, "dispatch": {"kind": "ship", "unit": f"spec-{spec[:3]}.1"}}


def wait_record(rid, item, reason, start, end, repo=SLUG):
    return {"schema": 1, "followup": "dispatch-wait", "signature": "dispatch-wait", "run_id": rid, "at": end, "repo": repo,
            "item": item, "spec": None, "reason": reason, "from": start, "to": end}


def report(utc):
    import runs_report
    now = dt.datetime(2026, 12, 22, 12, 0, 0, tzinfo=dt.timezone.utc)
    records = [ship_record("d1", "259-alpha", "2026-12-21T08:00:00Z", "2026-12-21T12:00:00Z"),
               ship_record("d2", "260-beta", "2026-12-21T10:00:00Z", "2026-12-21T14:00:00Z"),
               ship_record("d3", "261-gamma", "2026-12-21T09:00:00Z", "2026-12-21T09:30:00Z", outcome="escalated")]
    followups = [wait_record("w1", "spec-262", "ship-busy", "2026-12-21T20:00:00Z", "2026-12-22T02:00:00Z"),
                 wait_record("w2", "spec-263", "overlaps", "2026-12-21T13:00:00Z", "2026-12-21T14:30:00Z"),
                 wait_record("w3", "spec-264", "ship-busy", "2026-12-21T13:00:00Z", "2026-12-21T15:00:00Z", repo="acme/other")]
    agg = runs_report.aggregate(records, followups, malformed=0, buffered=0, since_days=2, repo=SLUG, store="test", now=now)
    return agg, runs_report


def test_the_report_has_per_day_shipped_specs_mean_running_and_wait_hours_ac_270_9(utc):  # AC-270.9
    agg, _ = report(utc)
    assert "parallel_ships" in agg
    days = {d["day"]: d for d in agg["parallel_ships"]["days"]}
    d21, d22, d20 = days["2026-12-21"], days["2026-12-22"], days["2026-12-20"]
    assert d21["shipped"] == 2 and d21["specs"] == ["259-alpha", "260-beta"]
    assert d21["mean_running"] == pytest.approx(1.42, abs=0.05)          # 8.5 unit-hours over the 6 hours in which one ran
    assert d21["waited_h"] == {"ship-busy": 4.0, "overlaps": 1.5}        # the repo's waits only; the one of acme/other is left out
    assert d22["shipped"] == 0 and d22["mean_running"] is None and d22["waited_h"] == {"ship-busy": 2.0, "overlaps": 0.0}
    assert d20["shipped"] == 0 and d20["mean_running"] is None
    assert [d["day"] for d in agg["parallel_ships"]["days"]] == sorted(days)           # oldest first


def test_the_report_text_lists_the_parallel_ship_days_ac_270_9(utc):  # AC-270.9
    agg, runs_report = report(utc)
    text = runs_report.render_text(agg)
    assert "Parallel ship units (spec 270):" in text
    line = [ln for ln in text.splitlines() if ln.strip().startswith("2026-12-21") and "shipped" in ln][0]
    assert "shipped 2 (259, 260)" in line and "ship-busy 4.0 h" in line and "overlaps 1.5 h" in line
    quiet = [ln for ln in text.splitlines() if ln.strip().startswith("2026-12-20") and "shipped" in ln][0]
    assert "shipped 0" in quiet and "at once –" in quiet
