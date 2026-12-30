"""Unit tests of the unit facts behind `dispatch status` (spec 272): title, tasks, last activity, quiet marking."""
import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import core
import dispatch_activity as act
import units
import waits

NOW = dt.datetime(2026, 12, 29, 12, 0, 0)


def git(cwd: Path, *args: str, date: dt.datetime | None = None) -> str:
    env = {**os.environ, **({"GIT_COMMITTER_DATE": date.isoformat(), "GIT_AUTHOR_DATE": date.isoformat()} if date else {})}
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, check=True,
                          capture_output=True, text=True, env=env).stdout.strip()


def touch(path: Path, at: dt.datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    os.utime(path, (at.timestamp(), at.timestamp()))


def make_unit(tmp_path: Path, log_age: int, status: str = "running") -> dict:
    wt = tmp_path / "wt"
    wt.mkdir()
    git(wt, "init", "-q", "-b", "main")
    (wt / "a.txt").write_text("a\n")
    git(wt, "add", ".")
    git(wt, "commit", "-q", "-m", "init", date=NOW - dt.timedelta(hours=3))
    log = tmp_path / "unit.log"
    touch(log, NOW - dt.timedelta(minutes=log_age))
    return {"unit": "u1", "item": "#7", "worktree": str(wt), "log": str(log), "status": status}


def write_units(wt: Path, rows: list[dict]) -> None:
    (core.git_dir(wt) / units.FILE).write_text(json.dumps({"spec": "272", "units": rows}))


def test_a_31_minute_old_log_is_quiet_and_29_is_not(tmp_path):
    unit = make_unit(tmp_path, 31)
    assert act.quiet_minutes(unit, "implement", NOW) == 31
    touch(Path(unit["log"]), NOW - dt.timedelta(minutes=29))
    assert act.quiet_minutes(unit, "implement", NOW) is None


def test_a_paused_phase_is_never_quiet(tmp_path):
    unit = make_unit(tmp_path, 90)
    assert act.quiet_minutes(unit, "paused (phase build, checkpoint abc1234)", NOW) is None
    assert act.quiet_minutes({**unit, "status": "paused"}, "build", NOW) is None


def test_a_live_wait_mark_is_never_quiet(tmp_path):
    unit = make_unit(tmp_path, 90)
    folder = core.git_dir(Path(unit["worktree"])) / waits.WAITS_DIR
    folder.mkdir()
    (folder / f"{os.getpid()}.json").write_text(json.dumps(
        {"pid": os.getpid(), "command": "cplat pr wait 5", "started_at": dt.datetime.now().isoformat(timespec="seconds")}))
    assert act.wait(unit["worktree"]) == "cplat pr wait 5"
    assert act.quiet_minutes(unit, "implement", NOW) is None


def test_a_newer_commit_resets_the_age(tmp_path):
    unit = make_unit(tmp_path, 90)
    wt = Path(unit["worktree"])
    (wt / "b.txt").write_text("b\n")
    git(wt, "add", ".")
    git(wt, "commit", "-q", "-m", "more", date=NOW - dt.timedelta(minutes=5))
    assert act.last_activity(unit) == NOW - dt.timedelta(minutes=5)
    assert act.quiet_minutes(unit, "implement", NOW) is None


def test_a_newer_units_or_ship_file_resets_the_age(tmp_path):
    unit = make_unit(tmp_path, 90)
    gd = core.git_dir(Path(unit["worktree"]))
    touch(gd / units.FILE, NOW - dt.timedelta(minutes=10))
    assert act.quiet_minutes(unit, "implement", NOW) is None
    touch(gd / units.FILE, NOW - dt.timedelta(minutes=80))
    touch(gd / "cplat-ship.json", NOW - dt.timedelta(minutes=2))
    assert act.last_activity(unit) == NOW - dt.timedelta(minutes=2)


def test_a_missing_log_is_skipped(tmp_path):
    unit = make_unit(tmp_path, 10)
    Path(unit["log"]).unlink()
    assert act.last_activity(unit) == NOW - dt.timedelta(hours=3)


def test_tasks_count_task_and_batch_ids(tmp_path):
    unit = make_unit(tmp_path, 1)
    wt = Path(unit["worktree"])
    assert act.tasks(wt) is None
    write_units(wt, [{"id": "task:t1", "status": "done"}, {"id": "batch:t2,t3", "status": "done"},
                     {"id": "task:t4", "status": "open"}, {"id": "spec", "status": "done"}])
    assert act.tasks(wt) == {"done": 3, "total": 4}


def test_a_broken_units_file_gives_no_tasks(tmp_path):
    unit = make_unit(tmp_path, 1)
    wt = Path(unit["worktree"])
    (core.git_dir(wt) / units.FILE).write_text("{not json")
    assert act.tasks(wt) is None


def test_title_prefers_the_recorded_one(tmp_path):
    assert act.title({"item": "#7", "title": "Recorded"}, {"#7": "Backlog"}) == "Recorded"
    assert act.title({"item": "#7"}, {"#7": "Backlog"}) == "Backlog"
    assert act.title({"item": "#8"}, {}) is None


def test_live_without_prune_leaves_a_dead_mark(tmp_path):
    unit = make_unit(tmp_path, 1)
    wt = Path(unit["worktree"])
    folder = core.git_dir(wt) / waits.WAITS_DIR
    folder.mkdir()
    dead = subprocess.Popen(["true"])
    dead.wait()
    mark = folder / "dead.json"
    mark.write_text(json.dumps({"pid": dead.pid, "command": "cplat x", "started_at": "2026-12-29T11:00:00"}))
    assert waits.live(wt, prune=False) == []
    assert mark.exists()
    assert waits.live(wt) == []
    assert not mark.exists()
