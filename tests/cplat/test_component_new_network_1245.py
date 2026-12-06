"""#1245: the GitHub steps of `component new` are bounded and say what they wait on.

`gh` and `git` are PATH stubs: per subcommand a script of behaviours, one per call (`hang`, `ok`, or `fail:<text>`); the last one
repeats. Everything else goes to the real git. Timeouts are shrunk to a second and `core.sleep` returns at once, so a hang costs
about a second."""
import os
import subprocess
import sys
import time

import pytest

import core
import newsvc
from waiting import with_prelude

STUB = r'''#!{py}
import json, os, pathlib, subprocess, sys, time
tool, a = "{tool}", sys.argv[1:]
state = pathlib.Path(os.environ["STUB_STATE"])
words = [w for w in a if not w.startswith("-")]
key = tool + "-" + "-".join(words[:1] if tool == "git" or words[:1] == ["api"] else words[:2])
plan = json.loads(os.environ.get("STUB_PLAN", "{{}}")).get(key)
with open(state / "calls.log", "a") as f:
    f.write(json.dumps({{"key": key, "args": a, "prompt": os.environ.get("GIT_TERMINAL_PROMPT")}}) + "\n")
if plan is None:
    if tool == "git":
        os.execv(os.environ["REAL_GIT"], ["git", *a])
    sys.exit(0)
n_file = state / (key + ".n")
n = int(n_file.read_text()) if n_file.exists() else 0
n_file.write_text(str(n + 1))
step = plan[min(n, len(plan) - 1)]
if step == "hang":
    time.sleep(30)  # fake-delay: a hung network call; the step under test ends it after its 1 s timeout
    sys.exit(0)
if step.startswith("fail:"):
    print(step[5:], file=sys.stderr)
    sys.exit(1)
if key == "gh-repo-create":
    subprocess.run([os.environ["REAL_GIT"], "remote", "add", "origin", "https://github.com/acme/x.git"], check=False)
sys.exit(0)
'''


@pytest.fixture()
def world(tmp_path, monkeypatch):
    real_git = subprocess.run(["sh", "-c", "command -v git"], check=False, capture_output=True, text=True).stdout.strip()
    bin_dir, state, repo = tmp_path / "bin", tmp_path / "state", tmp_path / "x"
    for d in (bin_dir, state, repo):
        d.mkdir()
    for tool in ("gh", "git"):
        (bin_dir / tool).write_text(with_prelude(STUB.format(py=sys.executable, tool=tool)))
        (bin_dir / tool).chmod(0o755)
    subprocess.run([real_git, "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run([real_git, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "boot"], cwd=repo, check=True)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("REAL_GIT", real_git)
    monkeypatch.setenv("STUB_STATE", str(state))
    for name in ("REPO_CREATE_TIMEOUT", "GH_STEP_TIMEOUT", "PUSHABLE_TIMEOUT", "PUSH_TIMEOUT"):
        monkeypatch.setattr(newsvc, name, 1)
    slept = []
    monkeypatch.setattr(core, "sleep", slept.append)

    def plan(**steps):
        monkeypatch.setenv("STUB_PLAN", __import__("json").dumps({k.replace("_", "-"): v for k, v in steps.items()}))

    def calls(key=None):
        import json
        log = state / "calls.log"
        rows = [json.loads(ln) for ln in log.read_text().splitlines()] if log.exists() else []
        return [r for r in rows if key is None or r["key"] == key]
    return repo, plan, calls, slept


def create(repo):
    started = time.monotonic()
    try:
        newsvc.create_remote("acme/x", "public", "d", repo)
    finally:
        assert time.monotonic() - started < 20, "a hanging step must end after its timeout"


def test_a_hanging_repo_create_is_ended_and_tried_again(world, capsys):
    repo, plan, calls, _ = world
    plan(gh_repo_create=["hang", "ok"], gh_repo_view=["fail:not found"], git_ls_remote=["ok"], git_push=["ok"])
    create(repo)
    err = capsys.readouterr().err
    assert len(calls("gh-repo-create")) == 2 and len(calls("git-push")) == 1
    assert "attempt 1 of 2" in err and "no answer within 1 s" in err and "trying once more" in err


def test_a_repo_create_that_hangs_twice_fails_with_its_cause_and_the_resume_path(world):
    repo, plan, calls, _ = world
    plan(gh_repo_create=["hang"], gh_repo_view=["fail:not found"])
    with pytest.raises(core.PlatformError) as err:
        create(repo)
    assert "no answer within 1 s" in str(err.value) and "--publish-only" in err.value.hint
    assert calls("git-push") == []


def test_a_create_that_hangs_after_making_the_repo_goes_on_with_the_push(world):
    repo, plan, calls, _ = world
    plan(gh_repo_create=["hang"], gh_repo_view=["ok"], git_ls_remote=["ok"], git_push=["ok"])
    create(repo)
    assert len(calls("gh-repo-create")) == 1 and len(calls("git-push")) == 1


def test_the_push_waits_until_the_new_repo_answers_git_and_says_so(world, capsys):
    repo, plan, calls, slept = world
    plan(gh_repo_view=["fail:not found"], git_ls_remote=["fail:remote: Repository not found.", "hang", "ok"], git_push=["ok"])
    create(repo)
    err = capsys.readouterr().err
    assert len(calls("git-ls-remote")) == 3 and len(calls("git-push")) == 1
    assert "Repository not found" in err and "no answer within 1 s" in err and len(slept) >= 2


def test_a_repo_that_never_answers_git_ends_after_the_wait(world, monkeypatch):
    repo, plan, calls, _ = world
    monkeypatch.setattr(newsvc, "PUSHABLE_WAIT", 10)
    plan(gh_repo_view=["fail:not found"], git_ls_remote=["fail:remote: Repository not found."])
    clock = iter(range(0, 1000, 4))
    monkeypatch.setattr(core, "now", lambda: next(clock))
    with pytest.raises(core.PlatformError) as err:
        create(repo)
    assert "does not serve the new repo" in str(err.value) and "--publish-only" in err.value.hint
    assert calls("git-push") == []


def test_a_hanging_push_is_retried_with_its_cause(world, capsys):
    repo, plan, calls, _ = world
    plan(gh_repo_view=["fail:not found"], git_ls_remote=["ok"], git_push=["hang", "ok"])
    create(repo)
    err = capsys.readouterr().err
    assert len(calls("git-push")) == 2
    assert "git push attempt 1 failed (exit 124: no answer within 1 s)" in err and "attempt 2 of 3" in err


def test_a_push_that_keeps_failing_stops_after_the_last_attempt(world):
    repo, plan, calls, _ = world
    plan(gh_repo_view=["fail:not found"], git_ls_remote=["ok"], git_push=["fail:! [remote rejected] main -> main (pre-receive hook declined)"])
    with pytest.raises(core.PlatformError) as err:
        create(repo)
    assert len(calls("git-push")) == newsvc.PUSH_ATTEMPTS
    assert "pre-receive hook declined" in str(err.value) and "--publish-only" in err.value.hint


def test_missing_credentials_fail_at_once_and_name_the_fix(world):
    repo, plan, calls, _ = world
    plan(gh_repo_view=["fail:not found"], git_ls_remote=["ok"],
         git_push=["fail:fatal: could not read Username for 'https://github.com': terminal prompts disabled"])
    with pytest.raises(core.PlatformError) as err:
        create(repo)
    assert len(calls("git-push")) == 1 and "gh auth setup-git" in err.value.hint


def test_git_never_waits_for_a_terminal_prompt(world):
    repo, plan, calls, _ = world
    plan(gh_repo_view=["fail:not found"], git_ls_remote=["ok"], git_push=["ok"])
    create(repo)
    assert [c["prompt"] for c in calls("git-push") + calls("git-ls-remote")] == ["0", "0"]


def test_a_hanging_protection_call_is_retried_once_and_then_reported(world, capsys):
    _, plan, calls, _ = world
    plan(gh_api=["hang"])
    res = newsvc.gh_step(newsvc.protection_cmd("acme/x", ["ci"]), "protecting main")
    assert res.returncode == 124 and len(calls("gh-api")) == 2
    err = capsys.readouterr().err
    assert "component new: protecting main (up to 1 s)" in err and "trying once more" in err
