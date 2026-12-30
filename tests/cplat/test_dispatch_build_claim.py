"""Unit tests of `dispatch_build_claim.build` (spec 265, t12): a local bare repository stands for GitHub, a small script for headless."""
import json
import subprocess
import sys

import pytest

import dispatch_build_claim as bc
import dispatch_checkpoint
from waiting import with_prelude

FAKE = '''#!{py}
import json, os, pathlib, subprocess, sys
def sh(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout.strip()
gd = pathlib.Path(sh("git", "rev-parse", "--absolute-git-dir"))
mode = os.environ["FAKE_MODE"]
pathlib.Path("work.txt").write_text("work\\n")
sh("git", "add", "work.txt")
sh("git", "commit", "-q", "-s", "-m", "work")
state = {{"phase": "build", "tasks": {{"t1": "done"}}}}
text, stop, outcome = "shipped", "done", "done"
if mode == "done":
    state.update(phase="done", pr="https://github.com/acme/x/pull/9")
elif mode == "limit":
    text, stop, outcome = "usage limit: resets at 2026-11-10T20:00:00+01:00", "usage-limit", "abandoned"
elif mode == "escalate":
    text, stop, outcome = "escalated: needs an answer", "escalated", "escalated"
    state.update(escalated="which currency?")
(gd / "cplat-ship.json").write_text(json.dumps(state))
pathlib.Path(os.environ["CPLAT_DISPATCH_RESULT"]).write_text(json.dumps(
    {{"unit": os.environ["CPLAT_DISPATCH_UNIT"], "run_id": "r1", "ended_at": "2026-11-10T12:00:00+00:00", "result": text,
     "stop_reason": stop, "outcome": outcome, "cause": "decision"}}))
pathlib.Path(os.environ["FAKE_ARGV"]).write_text(json.dumps(sys.argv[1:]))
'''


def sh(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def world(tmp_path, monkeypatch):
    bare = tmp_path / "origin.git"
    sh(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    seed = tmp_path / "seed"
    sh(tmp_path, "clone", "-q", str(bare), str(seed))
    for k, v in (("user.name", "t"), ("user.email", "t@example.com")):
        sh(seed, "config", k, v)
    (seed / "README.md").write_text("x\n")
    sh(seed, "add", ".")
    sh(seed, "commit", "-q", "-m", "init")
    sh(seed, "push", "-q", "origin", "HEAD:refs/heads/main")
    exe = tmp_path / "fake-headless"
    exe.write_text(with_prelude(FAKE.format(py=sys.executable)))
    exe.chmod(0o755)
    monkeypatch.setenv("CPLAT_DISPATCH_HEADLESS", str(exe))
    monkeypatch.setenv("FAKE_ARGV", str(tmp_path / "argv.json"))
    monkeypatch.setenv("GH_TOKEN", "x")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@example.com")
    monkeypatch.setattr(bc, "clone_url", lambda repo: str(bare))
    monkeypatch.setattr(bc, "PUSH_EVERY", 0.05)
    return bare


def claim(tmp_path, **over):
    doc = {"schema": 1, "claim_id": "spec-007.1-5f2a9c1e", "repo": "acme/x", "unit": "spec-007.1", "item": "spec-7", "kind": "ship",
           "mode": "single", "spec": "007-a", "branch": "feature/007-a", "base": "main", "approve": None, "task": "/component:ship 007-a",
           "budget": {"minutes": 90}, "loop_guard": {"calls": 7, "minutes": 3}, "lease_expires_at": "2026-11-10T18:00:00+00:00",
           "resume": False, "resume_commit": None, "answer": None, "admission_value": "v", "issue": None, "run_id": "dispatch-run-1"}
    doc.update(over)
    path = tmp_path / "claim.json"
    path.write_text(json.dumps(doc))
    return path


def run(tmp_path, monkeypatch, mode, **over):
    monkeypatch.setenv("FAKE_MODE", mode)
    out = tmp_path / "out.json"
    rc = bc.build(claim(tmp_path, **over), out, tmp_path / "work", False)
    return rc, out


def test_a_finished_ship_is_ready_to_land_and_pushed(world, tmp_path, monkeypatch):
    rc, out = run(tmp_path, monkeypatch, "done")
    doc = json.loads(out.read_text())
    assert rc == 0 and doc["outcome"] == "ready-to-land" and doc["pull_request"].endswith("/pull/9")
    assert doc["head_commit"] == sh(world, "rev-parse", "refs/heads/feature/007-a") and doc["admission_value"] == "v"
    assert not (tmp_path / "work").exists()
    argv = json.loads((tmp_path / "argv.json").read_text())
    assert argv[-1] == "/component:ship 007-a" and "--parallel" in argv and "minutes=90" in argv


def test_a_usage_limit_keeps_the_reset_checkpoints_and_pushes(world, tmp_path, monkeypatch):
    rc, out = run(tmp_path, monkeypatch, "limit")
    doc = json.loads(out.read_text())
    assert rc == 0 and doc["outcome"] == "usage-limit" and doc["reset_at"] == "2026-11-10T20:00:00+01:00"
    shown = sh(world, "show", f"{doc['head_commit']}:{dispatch_checkpoint.FILE}")
    assert json.loads(shown)["ship"]["tasks"] == {"t1": "done"}


def test_an_escalated_ship_reports_the_reason_with_the_cause_of_the_run(world, tmp_path, monkeypatch):
    rc, out = run(tmp_path, monkeypatch, "escalate")
    doc = json.loads(out.read_text())
    assert doc["outcome"] == "escalated" and doc["escalation"] == {"cause": "decision", "reason": "which currency?"}


def test_a_missing_credential_is_refused_without_an_outcome(world, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    rc, out = run(tmp_path, monkeypatch, "done")
    assert rc == 1 and "missing credential: GH_TOKEN" in capsys.readouterr().err and not out.exists()


def _login(tmp_path, monkeypatch, with_token=True):
    d = tmp_path / "ghcfg"
    d.mkdir()
    if with_token:
        (d / "hosts.yml").write_text("github.com:\n    user: bot\n    oauth_token: secret-tok\n")
    monkeypatch.setenv("GH_CONFIG_DIR", str(d))
    return d


def test_a_token_variable_and_a_folder_login_print_the_note_once(world, tmp_path, monkeypatch, capsys):
    _login(tmp_path, monkeypatch)
    rc, _ = run(tmp_path, monkeypatch, "done")
    err = capsys.readouterr().err
    note = "note: GH_TOKEN is set, so the gh login in GH_CONFIG_DIR is not used and the token cannot be renewed during the build"
    assert rc == 0 and err.count(note) == 1 and "secret-tok" not in err


def test_an_empty_folder_prints_no_note(world, tmp_path, monkeypatch, capsys):
    _login(tmp_path, monkeypatch, with_token=False)
    rc, _ = run(tmp_path, monkeypatch, "done")
    assert rc == 0 and "note:" not in capsys.readouterr().err


def test_a_folder_login_alone_passes_the_credential_step(world, tmp_path, monkeypatch, capsys):
    _login(tmp_path, monkeypatch)
    monkeypatch.delenv("GH_TOKEN")
    rc, out = run(tmp_path, monkeypatch, "done")
    assert rc == 0 and out.exists() and "missing credential" not in capsys.readouterr().err


def test_a_relative_folder_reaches_the_headless_env_absolute(world, tmp_path, monkeypatch):
    _login(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GH_CONFIG_DIR", "ghcfg")
    monkeypatch.delenv("GH_TOKEN")
    seen = tmp_path / "seen.txt"
    exe = tmp_path / "fake-headless"
    exe.write_text(exe.read_text() + f"\nimport os\npathlib.Path({str(seen)!r}).write_text(os.environ['GH_CONFIG_DIR'])\n")
    rc, _ = run(tmp_path, monkeypatch, "done")
    assert rc == 0 and seen.read_text() == str((tmp_path / "ghcfg").resolve())


def test_an_issue_text_that_does_not_match_its_hash_is_refused(world, tmp_path, monkeypatch, capsys):
    issue = {"number": 4, "title": "t", "body": "secret body", "sha256": "0" * 64}
    rc, out = run(tmp_path, monkeypatch, "done", kind="fix", spec=None, issue=issue, item="#4", unit="issue-4.1",
                  claim_id="issue-4.1-5f2a9c1e", branch="fix/issue-4")
    err = capsys.readouterr().err
    assert rc == 1 and "does not match its sha256" in err and "secret body" not in err and not out.exists()
    assert not (tmp_path / "work").exists()


def test_a_resume_commit_off_the_branch_is_refused(world, tmp_path, monkeypatch, capsys):
    sh(world, "branch", "feature/007-a", "main")
    stray = sh(world, "commit-tree", "main^{tree}", "-m", "stray")
    sh(world, "update-ref", "refs/heads/other", stray)
    rc, out = run(tmp_path, monkeypatch, "done", resume=True, resume_commit=stray)
    assert rc == 1 and "is not on origin/feature/007-a" in capsys.readouterr().err
