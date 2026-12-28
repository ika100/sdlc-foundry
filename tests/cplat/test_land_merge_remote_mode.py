"""Unit tests of land_merge.REMOTE (spec 254, t1) on the gh stub world of land171_world.py: no git command runs in the checkout."""
import pytest

import land_merge
import ship
from core import run
from land171_world import PR_URL, make_world


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def recording(commands):
    def wrapped(cmd, **kw):
        commands.append(list(cmd))
        return run(cmd, **kw)
    return wrapped


def test_a_remote_settle_runs_no_git_command_in_the_checkout(world):
    commands: list[list[str]] = []
    watch = ship.CheckWatch(world.repo, PR_URL, 300)
    rounds = land_merge.Rounds()
    land_merge.wait_green(world.repo, PR_URL, watch, 900, 1, rounds, run, mode=land_merge.REMOTE)
    out = land_merge.settle(world.repo, PR_URL, watch, 900, 1, rounds, recording(commands), mode=land_merge.REMOTE)
    assert out.status == "merged"
    assert [c for c in commands if c[0] == "git"] == []


def test_a_remote_land_with_a_conflict_stops_as_unresolvable(world):
    world.feature_adds_spec(199)
    world.other_adds_spec(108)
    watch = ship.CheckWatch(world.repo, PR_URL, 300)
    with pytest.raises(land_merge.Unresolvable, match="does not touch the checkout"):
        land_merge.wait_green(world.repo, PR_URL, watch, 900, 1, land_merge.Rounds(), run, mode=land_merge.REMOTE)
