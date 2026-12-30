"""Spec 293 acceptance tests: `cplat pr wait` in a limited session (AC-293.4): a rerun or cancel GitHub refuses with HTTP 403 (the App
may only read CI runs) is said with the command to run outside the session; the wait goes on as when a rerun did not start.

Seams as in test_ship_checks: `ship.gh` (the Gh fake), `ship.say`, the clock. A refusal is the exit code and stderr `ship.gh` records."""
import pytest

import core
import ship
import support_242 as s
from test_ship import repo, to_land  # noqa: F401  (repo is a fixture)
from test_ship_checks import gh, running  # noqa: F401  (gh is a fixture)

REFUSAL = "gh: Resource not accessible by integration (HTTP 403)"


@pytest.fixture
def refusing(gh, monkeypatch):  # noqa: F811
    """`gh run rerun|cancel` fail with HTTP 403, as an App token that may only read runs would."""
    inner = ship.gh

    def wrapped(args, *, cwd, check=True):
        out = inner(args, cwd=cwd, check=check)
        if args[:2] in (["run", "rerun"], ["run", "cancel"]):
            ship.GH_ERRORS[" ".join(args[:2])] = REFUSAL
            ship.GH_CODES[" ".join(args[:2])] = 1
        return out
    monkeypatch.setattr(ship, "gh", wrapped)
    return gh


def stale(repo, gh):  # noqa: F811
    to_land(repo, gh)
    gh.checks = [[running("quality")]]
    gh.run_status["42"] = ["completed"]
    with pytest.raises(core.PlatformError, match="also after a rerun"):
        ship.land(repo, timeout=3600, interval=20)


def test_a_refused_rerun_in_a_limited_session_is_said_with_the_command_to_run_outside(repo, refusing, monkeypatch):  # AC-293.4
    monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:shop")
    stale(repo, refusing)
    want = ("  rerun    refused: the GitHub App of a limited session may only read CI runs; "
            "run it outside the session: gh run rerun 42 -R acme/shop-api")
    assert want in refusing.said


def test_a_refused_cancel_is_said_likewise(repo, refusing, monkeypatch):  # AC-293.4
    monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:shop")
    ship.cancel_and_rerun(repo, "acme/shop-api", "42", wait=0)
    assert ("  cancel   refused: the GitHub App of a limited session may only read CI runs; "
            "run it outside the session: gh run cancel 42 -R acme/shop-api") in refusing.said


def test_the_refusal_is_not_announced_outside_a_limited_session(repo, refusing, monkeypatch):  # AC-293.4
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    assert s.mod("ghaccess").limited() is None
    stale(repo, refusing)
    assert not [ln for ln in refusing.said if "refused:" in ln]
