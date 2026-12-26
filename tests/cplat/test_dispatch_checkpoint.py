"""Unit tests of the ship checkpoint file (spec 265): save into a commit on the unit branch, restore in a new clone, read."""
import json
import subprocess
from pathlib import Path

import core
import dispatch_checkpoint as cp
import ship
import units


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def make_origin(tmp_path: Path) -> Path:
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    (origin / "a.txt").write_text("a\n")
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "init")
    return origin


def clone_of(origin: Path, tmp_path: Path, name: str) -> Path:
    clone = tmp_path / name
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    return clone


def write_state(clone: Path, ship_state: dict | None, unit_state: dict | None) -> None:
    if ship_state is not None:
        ship.state_path(clone).write_text(json.dumps(ship_state))
    if unit_state is not None:
        (core.git_dir(clone) / units.FILE).write_text(json.dumps(unit_state))


def test_save_restore_round_trip_gives_equal_state_files(tmp_path):
    origin = make_origin(tmp_path)
    one = clone_of(origin, tmp_path, "one")
    ship_state = {"tasks": {"t1": "done"}, "questions": ["q?"]}
    unit_state = {"version": 1, "units": {"task:t1": {"status": "done"}}}
    write_state(one, ship_state, unit_state)
    commit = cp.save(one, "spec-265.1-abcdef01")
    assert commit == git(one, "rev-parse", "HEAD")
    assert "Signed-off-by" in git(one, "log", "-1", "--format=%B")
    assert cp.read(one)["ship"] == ship_state

    git(one, "push", "-q", "origin", "HEAD:refs/heads/unit")
    two = clone_of(origin, tmp_path, "two")
    git(two, "fetch", "-q", "origin", "unit")
    git(two, "checkout", "-q", "-B", "unit", "FETCH_HEAD")
    assert cp.restore(two, "spec-265.2-abcdef02") is True
    assert json.loads(ship.state_path(two).read_text()) == ship_state
    assert json.loads((core.git_dir(two) / units.FILE).read_text()) == unit_state
    assert git(two, "ls-tree", "-r", "--name-only", "HEAD") == "a.txt"
    assert cp.read(two) is None


def test_save_without_ship_state_commits_nothing(tmp_path):
    one = clone_of(make_origin(tmp_path), tmp_path, "one")
    head = git(one, "rev-parse", "HEAD")
    assert cp.save(one, "spec-265.1-abcdef01") is None
    assert git(one, "rev-parse", "HEAD") == head


def test_restore_without_the_file_does_nothing(tmp_path):
    one = clone_of(make_origin(tmp_path), tmp_path, "one")
    head = git(one, "rev-parse", "HEAD")
    assert cp.restore(one, "spec-265.1-abcdef01") is False
    assert git(one, "rev-parse", "HEAD") == head
    assert cp.read(one) is None


def test_a_malformed_file_is_removed_and_restores_nothing(tmp_path):
    one = clone_of(make_origin(tmp_path), tmp_path, "one")
    (one / cp.FILE).parent.mkdir(parents=True)
    (one / cp.FILE).write_text("{not json")
    git(one, "add", "-f", cp.FILE)
    git(one, "commit", "-q", "-m", "bad checkpoint")
    assert cp.read(one) is None
    assert cp.restore(one, "spec-265.1-abcdef01") is False
    assert git(one, "ls-tree", "-r", "--name-only", "HEAD") == "a.txt"
    assert not ship.state_path(one).exists()
