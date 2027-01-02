"""Unit tests of scripts/cplat/gate_refresh.py (spec 298): the decision, the commit, the removal on every exit. The GitHub steps and
the pipeline are replaced, so nothing reaches GitHub."""
import datetime as dt

import pytest
import yaml

import gate_capture_gh as gh
import gate_refresh as gr
from support_298 import BASE_TEXT, MANIFEST, OWNER, RUNNER, WORKFLOW, change_workflow, git, platform_repo

CFG = {"owner": OWNER, "runner": RUNNER, "docker_matrix": [{"arch": "amd64", "runner": RUNNER}]}
NAME = "gate-capture-20261231t120000z-abc123"


@pytest.fixture()
def repo(tmp_path):
    return platform_repo(tmp_path / "platform")


@pytest.fixture()
def steps(monkeypatch):
    """The GitHub steps replaced; `calls` lists them in order."""
    calls: list[tuple] = []
    monkeypatch.setattr(gh, "leftovers", lambda owner, now: [])
    monkeypatch.setattr(gh, "remove_leftovers", lambda owner, older_than=None: [])
    monkeypatch.setattr(gh, "new_name", lambda now: (NAME, "abc123"))
    monkeypatch.setattr(gh, "create", lambda owner, name, ident: calls.append(("create", name)))
    monkeypatch.setattr(gh, "announce", lambda text: None)

    def remove(owner, name):
        calls.append(("remove", name))
        return []

    monkeypatch.setattr(gh, "remove", remove)
    return calls


def scan_change(repo) -> None:
    change_workflow(repo, BASE_TEXT.replace("trivy fs .", "trivy fs --severity HIGH ."))


def test_since_is_the_newest_commit_whose_workflow_the_samples_match(repo):
    base = git(repo, "rev-parse", "HEAD")
    change_workflow(repo, BASE_TEXT.replace("pytest", "pytest -q"))
    assert gr._since(repo) == base


def test_since_is_none_when_no_commit_matches_the_manifest(repo):
    (repo / MANIFEST).write_text((repo / MANIFEST).read_text().replace(
        yaml.safe_load((repo / MANIFEST).read_text())["samples"]["s.json"]["template_sha256"], "0" * 64))
    assert gr._since(repo) is None


def test_a_capture_commits_only_the_gates_paths_with_a_sign_off(repo, steps, monkeypatch):
    scan_change(repo)
    (repo / "unrelated.txt").write_text("staged by someone else")
    git(repo, "add", "unrelated.txt")

    def pipeline(repo_, cfg, name, tmp, deadline, log_dir):
        out = tmp / "gates"
        out.mkdir()
        (out / "s.json").write_text('{"new": 1}')
        m = yaml.safe_load((repo_ / MANIFEST).read_text())
        m["samples"]["s.json"]["template_sha256"] = gr._manifest_hash(repo_)
        (out / "manifest.yml").write_text(yaml.safe_dump(m))
        return gr._copy_back(repo_, out)

    monkeypatch.setattr(gr, "_pipeline", pipeline)
    out = gr.capture(repo, CFG)
    assert out.code == 0 and out.lines[-1] == f"captured 1 gate samples; the repository {OWNER}/{NAME} is removed"
    assert git(repo, "log", "-1", "--format=%s") == "chore(gates): capture the gate samples (spec 298)"
    assert "Signed-off-by:" in git(repo, "log", "-1", "--format=%B")
    assert sorted(git(repo, "show", "--name-only", "--format=", "HEAD").splitlines()) == [
        "tests/cplat/fixtures/gates/manifest.yml", "tests/cplat/fixtures/gates/s.json"]
    assert "unrelated.txt" in git(repo, "diff", "--cached", "--name-only")
    assert steps == [("create", NAME), ("remove", NAME)]


def test_a_failed_job_is_exit_1_with_the_line_the_repository_is_removed_and_the_samples_stay(repo, steps, monkeypatch):
    scan_change(repo)
    before = (repo / MANIFEST).read_text()
    line = f'capture failed: job "docker" failed in {OWNER}/{NAME}; log: /tmp/pr-1.log'

    def pipeline(*a):
        raise gr._Failed(line)

    monkeypatch.setattr(gr, "_pipeline", pipeline)
    out = gr.capture(repo, CFG)
    assert out.code == 1 and out.lines[-1] == line
    assert steps[-1] == ("remove", NAME) and (repo / MANIFEST).read_text() == before


def test_a_github_failure_is_exit_3_with_the_cannot_line_and_the_repository_is_removed(repo, steps, monkeypatch):
    def pipeline(*a):
        raise gh.TimeLimit("the push run of acme/x")

    monkeypatch.setattr(gr, "_pipeline", pipeline)
    out = gr.capture(repo, CFG)
    assert out.code == 3 and out.reason.startswith("the capture passed its time limit of 90 minutes at ")
    assert out.lines[-1] == f"cannot capture here: {out.reason}; a person runs: cplat platform gate-samples refresh"
    assert steps[-1] == ("remove", NAME)


def test_a_signal_removes_the_repository_then_exits_with_the_signal_code(repo, steps, monkeypatch):
    def pipeline(*a):
        raise gr._Signalled(143)

    monkeypatch.setattr(gr, "_pipeline", pipeline)
    with pytest.raises(SystemExit) as e:
        gr.capture(repo, CFG)
    assert e.value.code == 143 and steps[-1] == ("remove", NAME)


def test_a_repository_that_was_never_created_is_not_removed(repo, steps, monkeypatch):
    def create(owner, name, ident):
        raise gh.PlatformError("a GitHub call failed at x: boom")

    monkeypatch.setattr(gh, "create", create)
    out = gr.capture(repo, CFG)
    assert out.code == 3 and steps == []


def test_leftovers_older_than_three_hours_are_listed_as_removed(repo, steps, monkeypatch):
    now = dt.datetime.now(dt.timezone.utc)
    monkeypatch.setattr(gh, "leftovers", lambda owner, n: [
        {"repo": f"{OWNER}/old", "created_at": now.isoformat(), "age_minutes": 200, "images": []},
        {"repo": f"{OWNER}/new", "created_at": now.isoformat(), "age_minutes": 20, "images": []}])
    monkeypatch.setattr(gr, "_pipeline", lambda *a: 0)
    out = gr.capture(repo, CFG)
    assert f"removed leftover {OWNER}/old (3h20m)" in out.lines and not [ln for ln in out.lines if "/new" in ln]


def test_uncommitted_changes_under_the_gates_folder_stop_the_capture(repo, steps):
    (repo / "tests/cplat/fixtures/gates/s.json").write_text("changed")
    with pytest.raises(gr.PlatformError, match="uncommitted changes"):
        gr.capture(repo, CFG)
    assert steps == []


def test_a_component_repo_is_refused(tmp_path):
    with pytest.raises(gr.PlatformError, match="runs in the platform repo"):
        gr.refresh(tmp_path)


def test_the_workflow_constant_is_the_template_workflow():
    assert gr.WORKFLOW == WORKFLOW
