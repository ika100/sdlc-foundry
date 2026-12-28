"""Spec 279 acceptance tests: the system ship passes PRs on with `--gitops-pr` on `repo start` and `repo resume` (AC-279.4), and an
unattended `/component:ship` session may edit the gitops checkout the run made (AC-279.6).

Seams: the system ship world of spec 097 / 186 (`test_186_system_ship.w`, `spawned`, `api_and_worker`: real git, fake `gh`, a
recorder for the repo sessions) and the dry run of `cplat headless` on the world of spec 131 (`units131_support.World`).
"""
import json
import shlex
from pathlib import Path

import pytest

import appship_proc
import appship_sched
import ship
from gitops279_support import pr_url
from test_186_system_ship import GITOPS as ENTRY, PLAN, api_and_worker, spawned, w  # noqa: F401  (fixtures)
from test_155_repo_sessions import running
from units131_support import World

URL = pr_url(12)
OTHER = pr_url(13)
BAD = "https://github.com/acme/shop-gitops/issues/12"


def app(w, *args):
    """`cplat system ship <args>`; an argparse exit is its code."""
    try:
        return w.app(*args)
    except SystemExit as e:
        from test_appship_097 import Result
        return Result(e.code, "")


def passed_on(w, rid="shop-api"):
    return (w.state()["repos"].get(rid) or {}).get("gitops_prs")


def started(w):
    w.started(PLAN, states={ENTRY: "passed"})


# ---------------- AC-279.4: --gitops-pr on repo start and repo resume ----------------

def test_repo_start_keeps_the_given_prs_and_says_so(w, spawned):  # AC-279.4
    started(w)
    r = app(w, "repo", "start", "shop-api", "--gitops-pr", URL, "--gitops-pr", OTHER)
    assert r.rc == 0, r.out
    assert passed_on(w) == [URL, OTHER]
    assert f"shop-api: gitops PR passed on: {URL}" in r.out and f"shop-api: gitops PR passed on: {OTHER}" in r.out
    assert len(spawned) == 1                                              # the session starts after the list is kept


def test_repo_start_adds_a_pr_once_only(w, spawned):  # AC-279.4
    started(w)
    assert app(w, "repo", "start", "shop-api", "--gitops-pr", URL, "--gitops-pr", URL).rc == 0
    assert passed_on(w) == [URL]


def test_repo_start_refuses_an_argument_that_is_no_pr_url_before_anything_starts(w, spawned):  # AC-279.4
    started(w)
    before = w.state()["repos"]["shop-api"]
    r = app(w, "repo", "start", "shop-api", "--gitops-pr", BAD)
    assert r.rc == 1
    assert f"{BAD} is not a pull request URL (https://<host>/<owner>/<repo>/pull/<number>)" in r.out
    assert spawned == [] and passed_on(w) is None and w.state()["repos"]["shop-api"] == before


def test_repo_resume_keeps_the_given_prs_with_those_of_the_start(w, spawned):  # AC-279.4
    started(w)
    assert app(w, "repo", "start", "shop-api", "--gitops-pr", URL).rc == 0
    running(w, "shop-api", "build", escalated="which store?", cause="decision")
    assert w.app("repo", "result", "shop-api").rc == 1
    r = app(w, "repo", "resume", "shop-api", "--answer", "redis", "--gitops-pr", OTHER, "--gitops-pr", URL)
    assert r.rc == 0, r.out
    assert passed_on(w) == [URL, OTHER]
    assert f"shop-api: gitops PR passed on: {OTHER}" in r.out and f"gitops PR passed on: {URL}" not in r.out
    assert spawned[-1]["answer"] == "redis"


def test_repo_resume_refuses_a_bad_url_and_resumes_nothing(w, spawned):  # AC-279.4
    api_and_worker(w)
    sessions = len(spawned)
    r = app(w, "repo", "resume", "shop-api", "--answer", "x", "--gitops-pr", BAD)
    assert r.rc == 1 and "is not a pull request URL" in r.out
    assert len(spawned) == sessions and passed_on(w) is None


def test_the_list_stays_when_the_session_is_started_again(w, spawned, monkeypatch):  # AC-279.4
    started(w)
    assert app(w, "repo", "start", "shop-api", "--gitops-pr", URL).rc == 0
    running(w, "shop-api", "build")
    monkeypatch.setattr(appship_proc, "alive", lambda pid: False)
    line = appship_sched.check_session(w.gitops, "shop-api", None)
    assert line and "started again" in line
    assert passed_on(w) == [URL]


def test_the_component_ship_reads_what_the_system_ship_kept(w, spawned, tmp_path):  # AC-279.4
    """The entry PR is passed on without being told; `--gitops-pr` PRs follow, as a person's."""
    import gitops_cover
    started(w)
    assert app(w, "repo", "start", "shop-api", "--gitops-pr", URL).rc == 0
    w.edit(lambda st: st["repos"][ENTRY].update(pr=pr_url(40)))
    clone = w.clone("shop-api")
    st = {"spec": "x", "product": {"dir": str(w.gitops)}}
    assert gitops_cover.passed_on(clone, st) == [(pr_url(40), "system-ship"), (URL, "person")]


# ---------------- AC-279.6: the session may edit the gitops checkout ----------------

def dry_run(world):
    import io
    import contextlib
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert world.run("--dry-run") == 0
    line = next(ln for ln in out.getvalue().splitlines() if "--permission-mode" in ln)
    return shlex.split(line)


def allow_rules(cmd) -> list[str]:
    if "--settings" not in cmd:
        return []
    return json.loads(cmd[cmd.index("--settings") + 1]).get("permissions", {}).get("allow", [])


def add_dirs(cmd) -> list[str]:
    return [cmd[i + 1] for i, a in enumerate(cmd) if a == "--add-dir"]


@pytest.fixture()
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    return tmp_path / "xdg-state"


def test_a_component_ship_session_gets_the_gitops_root_as_a_directory_it_may_edit(tmp_path, monkeypatch, state_home):  # AC-279.6
    import gitops_cover
    world = World(tmp_path, monkeypatch)
    cmd = dry_run(world)
    root = gitops_cover.gitops_root(world.repo)
    assert str(root) in add_dirs(cmd)
    rules = allow_rules(cmd)
    assert f"Edit(/{root}/**)" in rules and f"Write(/{root}/**)" in rules
    assert str(root).startswith("/") and f"Edit(//{str(root).lstrip('/')}/**)" in rules      # absolute: the rule starts with //


def test_the_session_gets_no_other_edit_rule_outside_its_clone(tmp_path, monkeypatch, state_home):  # AC-279.6
    import gitops_cover
    world = World(tmp_path, monkeypatch)
    root = gitops_cover.gitops_root(world.repo)
    rules = allow_rules(dry_run(world))
    assert sorted(r for r in rules if r.startswith(("Edit(", "Write("))) == sorted([f"Edit(/{root}/**)", f"Write(/{root}/**)"])


def test_other_commands_get_neither_the_directory_nor_the_rules(tmp_path, monkeypatch, state_home):  # AC-279.6
    import gitops_cover
    (tmp_path / "b").mkdir()
    world = World(tmp_path / "b", monkeypatch, command="build")
    root = gitops_cover.gitops_root(world.repo)
    cmd = dry_run(world)
    assert str(root) not in add_dirs(cmd) and not [r for r in allow_rules(cmd) if str(root) in r]
