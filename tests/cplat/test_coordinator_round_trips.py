"""Fewer coordinator round trips (journey 35 cost analysis, proposal P2).

- The gitops commands bring the local `main` up to date themselves (gitops.sync_main) and `cplat pr wait --merge` says
  that it did, so the coordinator runs no `git checkout main && git pull` before or after them; a local change is never
  discarded.
- A real run prints the plan its --dry-run printed (Report.show_plan), so the commands need no separate preview.
- The first cplat call of a flow carries the shape: `component release target` its routing, `spec check --expect-shape`
  the refusal of another shape.
"""
import json
import subprocess
from pathlib import Path

import pytest

import comprelease
import core
import gitops
import land_merge
import spec


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(cwd: Path, name: str) -> str:
    (cwd / name).write_text(name)
    git(cwd, "add", name)
    git(cwd, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", name)
    return git(cwd, "rev-parse", "--short", "HEAD")


@pytest.fixture()
def clones(tmp_path):
    """A bare origin, the clone a command runs in (`here`) and another clone that pushes to main (`there`)."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    here, there = tmp_path / "here", tmp_path / "there"
    git(tmp_path, "clone", "-q", str(origin), str(here))
    git(here, "symbolic-ref", "HEAD", "refs/heads/main")
    commit(here, "first")
    git(here, "push", "-q", "-u", "origin", "main")
    git(tmp_path, "clone", "-q", str(origin), str(there))
    return here, there


def test_main_is_fast_forwarded_to_origin_and_said_in_one_line(clones):
    here, there = clones
    new = commit(there, "second")
    git(there, "push", "-q", "origin", "main")
    line = gitops.sync_main(here)
    assert line is not None and line.startswith("local main: fast-forwarded") and new in line
    assert git(here, "rev-parse", "--short", "HEAD") == new


def test_an_up_to_date_main_says_so(clones):
    here, _ = clones
    assert gitops.sync_main(here) == f"local main: up to date at {git(here, 'rev-parse', '--short', 'HEAD')}"


def test_a_dirty_tree_is_left_alone(clones):
    here, there = clones
    commit(there, "second")
    git(there, "push", "-q", "origin", "main")
    before = git(here, "rev-parse", "HEAD")
    (here / "first").write_text("a local change")
    line = gitops.sync_main(here)
    assert line is not None and "not updated" in line
    assert git(here, "rev-parse", "HEAD") == before and (here / "first").read_text() == "a local change"


def test_local_commits_on_main_are_never_dropped(clones):
    here, there = clones
    commit(there, "second")
    git(there, "push", "-q", "origin", "main")
    mine = commit(here, "mine")
    line = gitops.sync_main(here)
    assert line is not None and "not updated" in line
    assert git(here, "rev-parse", "--short", "HEAD") == mine


def test_a_merged_branch_whose_remote_branch_is_gone_goes_back_to_main(clones):
    here, there = clones
    git(here, "checkout", "-q", "-b", "system/set-dev")
    commit(here, "change")
    git(here, "push", "-q", "-u", "origin", "system/set-dev")
    git(there, "fetch", "-q", "origin")
    git(there, "merge", "-q", "--squash", "origin/system/set-dev")
    git(there, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "squash")
    git(there, "push", "-q", "origin", "main", ":system/set-dev")
    merged = git(there, "rev-parse", "--short", "HEAD")
    line = gitops.sync_main(here)
    assert line is not None and "system/set-dev" in line and merged in line
    assert git(here, "branch", "--show-current") == "main"
    assert git(here, "rev-parse", "--verify", "-q", "refs/heads/system/set-dev")      # the branch is kept


def test_a_branch_with_unpushed_commits_stays_where_it_is(clones):
    here, _ = clones
    git(here, "checkout", "-q", "-b", "work")
    commit(here, "unpushed")
    assert gitops.sync_main(here) is None
    assert git(here, "branch", "--show-current") == "work"


def test_a_clone_without_origin_says_nothing(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "only")
    assert gitops.sync_main(tmp_path) is None


def test_the_local_step_after_a_merge_names_the_updated_main(clones):
    here, there = clones
    commit(there, "merged-pr")
    git(there, "push", "-q", "origin", "main")
    lines: list[str] = []
    land_merge._local(here, "feature/x", "main", core.run, lines)
    sha = git(here, "rev-parse", "--short", "HEAD")
    assert lines == [f"local main: up to date at {sha}, no git pull needed"]


def test_a_real_run_prints_the_plan_its_dry_run_printed():
    r = core.Report(title="component add: web (shop)", show_plan=True)
    r.will_do += ["add web (website/typescript): port 3000, exposed", "regenerate ApplicationSets and manifests (render.py)",
                  "[outward] open a pull request (branch component/…)"]
    r.did += ["updated system.yaml and regenerated 3 file(s)", "opened https://github.com/o/r/pull/6"]
    text = r.text(False)
    assert "Plan:" in text and "add web (website/typescript): port 3000, exposed" in text
    assert "[outward]" not in text and text.index("Plan:") < text.index("What happened:")


def test_a_plan_step_already_reported_as_done_is_not_repeated():
    r = core.Report(title="t", show_plan=True)
    r.will_do.append("set environments.dev.host to x")
    r.did.append("set environments.dev.host to x")
    assert "Plan:" not in r.text(False)
    assert "Plan:" not in core.Report(title="t", will_do=["a step"], did=["done"]).text(False)    # opt-in


def test_the_release_target_carries_the_shape_routing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(comprelease, "target", lambda repo: {"ok": False, "reason": "r", "staging": None, "candidate": None,
                                                            "next": "n"})
    import shapecmd
    monkeypatch.setattr(shapecmd, "route", lambda repo: {"shape": "service-python", "agents": {"release": "svc:release"}})
    assert comprelease.main(["target", "--json", "--repo", str(tmp_path)]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["route"]["agents"]["release"] == "svc:release"
    assert out["lines"][0] == "REFUSED: r"


def test_spec_check_refuses_a_repo_of_another_shape(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(spec, "repo_shape", lambda root: "service-python")
    assert spec.main(["--repo", str(tmp_path), "check", "--expect-shape", "gitops-app"]) == 1
    assert "not gitops-app" in capsys.readouterr().out
