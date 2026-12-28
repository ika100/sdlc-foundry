"""#1315: a run of the head commit that GitHub leaves `queued` with no jobs (an Actions outage) never blocks land forever,
and the check wait says what it waits on every few minutes, so nobody reads its silence as a hang.

Seams: `ship.gh` (the scripted `gh` of test_ship_checks, plus `run list --commit` and the run's jobs count) and the clock.
"""
import pytest

import core
import ship
from test_ship import check, repo, to_land  # noqa: F401  (repo is a fixture)
from test_ship_checks import Gh, running
from test_ship_checks import gh as _gh  # noqa: F401

PR = "https://github.com/acme/shop-api/pull/7"
CI = {"databaseId": 42, "workflowDatabaseId": 4, "workflowName": "ci", "status": "completed", "conclusion": "success",
      "event": "pull_request"}
GHOST = {"databaseId": 900, "workflowDatabaseId": 5, "workflowName": "specs", "status": "queued", "conclusion": "",
         "event": "pull_request", "createdAt": "2026-12-07T19:22:02Z"}


class GhostGh(Gh):
    """Head runs per poll (the last one repeats) and the jobs count of each run."""

    def __init__(self):
        super().__init__()
        self.head_runs: list[list[dict]] = [[CI, GHOST]]
        self.jobs: dict[str, int] = {"900": 0}

    def __call__(self, args, *, cwd, check=True):
        if args[:2] == ["run", "list"] and "--commit" in args:
            self.calls.append(args)
            rows = self.head_runs.pop(0) if len(self.head_runs) > 1 else self.head_runs[0]
            return ship.json.dumps(rows)
        if args[0] == "api" and args[1].endswith("/jobs") and "total_count" in " ".join(args):
            self.calls.append(args)
            return f"{self.jobs.get(args[1].split('/')[-2], 0)}\n"
        return super().__call__(args, cwd=cwd, check=check)


@pytest.fixture()
def gh(_gh, monkeypatch):  # noqa: F811
    fake = GhostGh()
    fake.__dict__.update({k: v for k, v in _gh.__dict__.items() if k in ("merges", "ci", "pushes")})
    monkeypatch.setattr(ship, "gh", fake)
    fake.said = []
    monkeypatch.setattr(ship, "say", lambda line: fake.said.append((ship.now(), line)))
    return fake


def lines(gh):
    return [s for _, s in gh.said]


def test_a_run_queued_with_no_jobs_past_the_queue_timeout_is_named_once_and_land_merges(repo, gh):
    to_land(repo, gh)
    gh.checks = [[check("test", "pass"), check("quality", "pass")]]
    ok, out = ship.land(repo, timeout=3600, interval=20, queue_timeout=300)
    assert ok and gh.merges, out
    ignored = [(t, s) for t, s in gh.said if "ignoring run 900" in s]
    assert len(ignored) == 1, lines(gh)
    t, s = ignored[0]
    assert "workflow specs" in s and "queued with no jobs" in s and "2026-12-07T19:22:02Z" in s
    assert t >= 300                                         # only after the queue timeout
    assert any("run 900" in s and "specs" in s for t2, s in gh.said if t2 < t and "waiting" in s)   # named while waited on


def test_a_run_queued_with_no_jobs_while_a_required_check_is_missing_escalates_with_the_fix(repo, gh):
    to_land(repo, gh)
    gh.checks = [[check("test", "pass")]]
    watch = ship.CheckWatch(repo, PR, 300)
    watch.expected = {"specs": True}
    with pytest.raises(core.PlatformError) as e:
        ship.wait_checks(watch, 3600, 20)
    assert "run 900" in str(e.value) and "specs" in str(e.value) and "queued with no jobs" in str(e.value)
    assert "push a new commit" in (e.value.hint or "")
    assert ship.now() < 3600                                # not at the end of the timeout


def test_a_queued_run_that_has_jobs_is_still_waited_for(repo, gh):
    to_land(repo, gh)
    gh.jobs["900"] = 2
    gh.checks = [[check("test", "pass")]]
    with pytest.raises(ship.ChecksPending):
        ship.land(repo, timeout=1200, interval=20, queue_timeout=300)
    assert gh.merges == [] and not any("ignoring" in s for s in lines(gh))


def test_a_queued_run_that_starts_within_the_queue_timeout_is_not_ignored(repo, gh):
    to_land(repo, gh)
    gh.head_runs = [[CI, GHOST]] * 5 + [[CI, {**GHOST, "status": "completed", "conclusion": "success"}]]
    gh.checks = [[check("test", "pass")]]
    ok, out = ship.land(repo, timeout=3600, interval=20, queue_timeout=300)
    assert ok and gh.merges, out
    assert not any("ignoring" in s for s in lines(gh))
    assert not any(c[0] == "api" and c[1].endswith("/jobs") for c in gh.calls)


def test_the_check_wait_names_what_it_waits_on_every_few_minutes(repo, gh):
    to_land(repo, gh)
    gh.head_runs = [[CI]]
    gh.checks = [[check("quality", "pass"), running("test")]]
    with pytest.raises(ship.ChecksPending):
        ship.land(repo, timeout=1800, interval=20, queue_timeout=300)
    waits = [t for t, s in gh.said if "waiting" in s and "test" in s]
    assert waits, lines(gh)
    gaps = [b - a for a, b in zip([0.0, *waits], [*waits, 1800.0])]
    assert max(gaps) <= 300, gaps
