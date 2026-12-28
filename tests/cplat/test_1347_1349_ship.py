"""#1347 and #1349: ship land fails fast on a gh call gh itself refuses, gives up on gh failures in a row, and the Stop hook
lets a stop through while `ship pr` or `ship deploy` runs; a PR of the repository origin no longer is gets dropped, and
the commit that only adds verification.md does not make it stale.

Seams: `ship.gh` (the scripted gh of test_ship_checks) and the clock; the fixture repo of test_ship; `ship.gate`.
"""
import json
import types

import pytest

import core
import doctor
import ship
import waits
from test_ship import check, git, repo, to_land  # noqa: F401  (repo is a fixture)
from test_ship_checks import Gh
from test_ship_checks import gh as _gh  # noqa: F401

PR = "https://github.com/acme/shop-api/pull/7"
SPEC = "007-price-alerts"
USAGE = """unknown flag: --json

Usage:  gh pr checks [<number> | <url> | <branch>] [flags]

Flags:
  -i, --interval --watch   Refresh interval in seconds when using --watch flag (default 10)
      --required           Only show checks that are required
      --watch              Watch checks until they finish
  -w, --web                Open the web browser to show details about checks
"""


class FailingGh(Gh):
    """`gh pr checks` fails with `stderr` (and exit 1); everything else as the scripted gh."""

    def __init__(self, stderr):
        super().__init__()
        self.stderr = stderr

    def __call__(self, args, *, cwd, check=True):
        if args[:2] == ["pr", "checks"]:
            self.calls.append(args)
            ship.GH_ERRORS["pr checks"] = self.stderr
            ship.GH_CODES["pr checks"] = 1
            return ""
        return super().__call__(args, cwd=cwd, check=check)


@pytest.fixture()
def gh(_gh, monkeypatch):  # noqa: F811
    def use(stderr):
        fake = FailingGh(stderr)
        fake.said = _gh.said
        monkeypatch.setattr(ship, "gh", fake)
        return fake
    _gh.use = use
    return _gh


# ---------------- #1347 A: a refused gh call and gh failures in a row ----------------

def test_a_gh_usage_text_is_a_short_refusal_that_is_not_retried(repo, gh):
    to_land(repo, gh)
    fake = gh.use(USAGE)
    with pytest.raises(ship.GhRefused) as e:
        ship.wait_checks(ship.CheckWatch(repo, PR, 300), 3600, 20)
    msg = str(e.value)
    assert "unknown flag: --json" in msg and "exit 1" in msg and "gh pr checks" in msg
    assert "--web" not in msg                                  # never the last line of the usage text
    assert "2.50" in (e.value.hint or "")
    assert ship.now() == 0 and sum(c[:2] == ["pr", "checks"] for c in fake.calls) == 1   # no retry, no sleep
    assert not isinstance(e.value, ship.GhError)               # the retry loops catch GhError only


def test_an_api_failure_names_its_first_line_and_exit_code(repo, gh):
    gh.use("HTTP 502: Bad Gateway (https://api.github.com/graphql)\nsecond line")
    with pytest.raises(ship.GhError) as e:
        ship.checks(repo, PR)
    assert "HTTP 502: Bad Gateway" in str(e.value) and "exit 1" in str(e.value) and "second line" not in str(e.value)


def test_gh_failures_in_a_row_end_the_wait_long_before_its_timeout(repo, gh):
    to_land(repo, gh)
    gh.use("HTTP 502: Bad Gateway")
    with pytest.raises(ship.GhError) as e:
        ship.wait_checks(ship.CheckWatch(repo, PR, 300), 3 * 3600, 20)
    assert "in a row" in str(e.value)
    assert ship.GH_FAIL_LIMIT < ship.now() < ship.GH_FAIL_LIMIT + ship.NO_CHECKS_GRACE + 1


def test_doctor_warns_about_a_gh_too_old_for_pr_checks_json(monkeypatch):
    def fake_run(cmd, **kw):
        out = "gh version 2.45.0 (2024-03-04)\n" if cmd[:2] == ["gh", "--version"] else ""
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")
    monkeypatch.setattr(doctor, "run", fake_run)
    [row] = doctor._gh_version_row()
    assert row["status"] == doctor.WARN and "2.45.0" in row["detail"] and row["fix"]
    monkeypatch.setattr(doctor, "run", lambda cmd, **kw: types.SimpleNamespace(returncode=0, stdout="gh version 2.106.1 (x)", stderr=""))
    assert doctor._gh_version_row() == []


# ---------------- #1347 B: the Stop hook during `ship pr` and `ship deploy` ----------------

def _own(repo, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "A")
    ship.start(repo, "7", True)
    ship.gate(repo, {"session_id": "A"})                       # a first stop: the count starts at 0


@pytest.mark.parametrize("cmd,fn,argv", [
    ("pr", "open_pr", ["pr", "--title", "feat: x", "--body-file", "body.md"]),
    ("deploy", "deploy", ["deploy"]),
])
def test_a_stop_while_a_ship_command_runs_in_the_background_is_let_through(repo, monkeypatch, cmd, fn, argv):
    monkeypatch.chdir(repo)
    monkeypatch.delenv("CPLAT_SESSION_ID", raising=False)
    _own(repo, monkeypatch)
    before = ship.load_state(repo)["stop_gate"]
    seen = {}

    def during(*a, **k):
        seen["live"] = waits.live(repo)
        seen["answer"] = ship.gate(repo, {"session_id": "A"})
        return {**ship.load_state(repo), "pr": PR} if fn == "open_pr" else (True, ["ok"])
    monkeypatch.setattr(ship, fn, during)
    monkeypatch.setattr(core, "stage_pr_body", lambda r, f: f)
    assert ship.main(["--repo", str(repo), *argv]) == 0
    assert seen["live"] and all(c.startswith("cplat component ship") for c in seen["live"])
    assert "decision" not in seen["answer"] and "waiting for" in seen["answer"]["systemMessage"]
    assert ship.load_state(repo)["stop_gate"].get("no_progress", 0) == before.get("no_progress", 0)
    assert waits.live(repo) == []


# ---------------- #1349 A: the PR of another repository ----------------

@pytest.fixture()
def heads(monkeypatch):
    """`gh pr view --json headRepository,…`: the head repository of each PR URL (default: the PR's own repository)."""
    table = {}

    def fake(args, *, cwd, check=True):
        assert args[:2] == ["pr", "view"] and "headRepository,headRepositoryOwner" in args
        owner, name = table.get(args[2], args[2].split("/")[3] + "/" + args[2].split("/")[4]).split("/")
        return json.dumps({"headRepository": {"name": name}, "headRepositoryOwner": {"login": owner}})
    monkeypatch.setattr(ship, "gh", fake)
    return table


def _with_pr(repo, phase, **extra):
    st = ship.start(repo, "7", True)
    st.update(pr="https://github.com/old-owner/shop-api/pull/3", phase=phase, decisions_posted=True, **extra)
    ship.save_state(repo, st)


def test_start_drops_a_pr_of_another_repository_and_goes_back_to_phase_pr(repo, heads, monkeypatch):
    said = []
    monkeypatch.setattr(ship, "say", said.append)
    _with_pr(repo, "land")
    st = ship.start(repo, "7", True)
    assert "pr" not in st and st["phase"] == "pr" and "decisions_posted" not in st
    assert "pr" not in ship.load_state(repo)
    assert any("old-owner/shop-api" in s and "acme/shop-api" in s for s in said)


def test_status_drops_it_too_and_a_pr_of_origin_is_kept(repo, heads, monkeypatch, capsys):
    monkeypatch.setattr(ship, "say", lambda s: None)
    _with_pr(repo, "land")
    assert ship.main(["--repo", str(repo), "status", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "pr" not in out and out["phase"] == "pr"
    st = ship.load_state(repo)
    st.update(pr=PR, phase="land")
    ship.save_state(repo, st)
    assert ship.start(repo, "7", True)["pr"] == PR               # the same repository: kept, case-insensitively too
    git(repo, "remote", "set-url", "origin", "git@github.com:ACME/Shop-API.git")
    assert ship.start(repo, "7", True)["pr"] == PR


def test_land_never_waits_on_a_pr_of_another_repository(repo, heads, monkeypatch):
    monkeypatch.setattr(ship, "say", lambda s: None)
    _with_pr(repo, "land")
    with pytest.raises(core.PlatformError, match="no PR yet"):
        ship.land(repo, 60, 20)
    assert ship.load_state(repo)["phase"] == "pr"


def test_a_merged_pr_of_another_repository_is_refused_with_the_reset(repo, heads, monkeypatch):
    monkeypatch.setattr(ship, "say", lambda s: None)
    _with_pr(repo, "deploy", merge_sha="abc1234")
    with pytest.raises(core.PlatformError) as e:
        ship.start(repo, "7", True)
    assert "old-owner/shop-api" in str(e.value) and "ship finish" in (e.value.hint or "")


def test_a_fork_pr_in_the_parent_repository_is_kept(repo, heads, monkeypatch):
    monkeypatch.setattr(ship, "say", lambda s: None)
    _with_pr(repo, "land")
    heads["https://github.com/old-owner/shop-api/pull/3"] = "acme/shop-api"   # its head branch is origin's
    st = ship.start(repo, "7", True)
    assert st["pr"] == "https://github.com/old-owner/shop-api/pull/3" and st["phase"] == "land"


# ---------------- #1349 B: verification.md staleness ----------------

def _commit(repo, msg, **files):
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg, "--allow-empty")
    return git(repo, "rev-parse", "HEAD")


VER = f"docs/specs/{SPEC}/verification.md"


def test_the_commit_that_only_adds_verification_md_is_not_stale(repo):
    reviewed = _commit(repo, "code", **{"src/a.py": "x = 1\n"})
    _commit(repo, "verification", **{VER: f"**Result:** pass\n**Commit:** {reviewed[:8]} · **Base:** 0000000\n"})
    assert ship.verification_stale(repo, SPEC) == 0
    _commit(repo, "fix", **{"src/a.py": "x = 2\n"})
    assert ship.verification_stale(repo, SPEC) == 1


def test_an_empty_commit_after_the_report_is_not_stale_and_code_before_it_is(repo):
    reviewed = _commit(repo, "code", **{"src/a.py": "x = 1\n"})
    _commit(repo, "more code", **{"src/b.py": "y = 1\n"})         # changed after the reviewed commit
    _commit(repo, "verification", **{VER: f"**Commit:** {reviewed}\n"})
    assert ship.verification_stale(repo, SPEC) == 1
    _commit(repo, "nothing")
    assert ship.verification_stale(repo, SPEC) == 1


def test_without_a_recorded_commit_the_report_commit_is_the_reference(repo):
    _commit(repo, "verification", **{VER: "**Result:** pass\n"})
    assert ship.verification_stale(repo, SPEC) == 0
    _commit(repo, "code", **{"src/a.py": "x = 1\n"})
    assert ship.verification_stale(repo, SPEC) == 1
