"""gate_restamp: check, restamp and commit the gate samples manifest (spec 266, AC-266.9)."""
import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

import core
import gate_restamp

REAL_SCRIPT = Path(__file__).resolve().parents[2] / gate_restamp.SCRIPT
WORKFLOW = "templates/service-python/.github/workflows/ci.yml"
BASE_TEXT = "jobs:\n  test:\n    steps:\n      - run: pytest\n  security:\n    steps:\n      - run: trivy fs .\n"


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def write_manifest(repo):
    digest = hashlib.sha256((repo / WORKFLOW).read_bytes()).hexdigest()
    out = repo / "tests/cplat/fixtures/gates"
    out.mkdir(parents=True, exist_ok=True)
    (out / "s.json").write_text("{}")
    m = {"template_workflow": WORKFLOW, "samples": {"s.json": {"template_sha256": digest}}}
    (out / "manifest.yml").write_text(yaml.safe_dump(m, sort_keys=False))


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy(REAL_SCRIPT, tmp_path / gate_restamp.SCRIPT)
    wf = tmp_path / WORKFLOW
    wf.parent.mkdir(parents=True)
    wf.write_text(BASE_TEXT)
    write_manifest(tmp_path)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "T")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def change(repo, text):
    (repo / WORKFLOW).write_text(text)
    git(repo, "commit", "-q", "-am", "workflow")


def test_matching_samples_commit_nothing(repo):
    head = git(repo, "rev-parse", "HEAD")
    ok, lines = gate_restamp.restamp(repo, head, "why")
    assert ok and lines == ["gate samples match the workflow: no restamp needed"]
    assert git(repo, "rev-parse", "HEAD") == head


def test_a_change_outside_scan_lines_is_restamped_and_committed(repo):
    base = git(repo, "rev-parse", "HEAD")
    change(repo, BASE_TEXT.replace("pytest", "pytest -q"))
    before = git(repo, "rev-parse", "HEAD")
    ok, lines = gate_restamp.restamp(repo, base, "land re-plan of 266")
    assert ok and lines == [f"RESTAMPED the gate samples since {base[:7]}: land re-plan of 266"]
    assert git(repo, "rev-parse", "HEAD~1") == before
    assert git(repo, "show", "--name-only", "--format=%B", "HEAD").splitlines()[-1] == gate_restamp.MANIFEST
    assert "Signed-off-by:" in git(repo, "log", "-1", "--format=%B")
    m = yaml.safe_load((repo / gate_restamp.MANIFEST).read_text())
    assert "land re-plan of 266" in m["samples"]["s.json"]["restamped_reason"]


def test_a_change_to_a_scan_line_is_refused_and_nothing_is_committed(repo):
    base = git(repo, "rev-parse", "HEAD")
    change(repo, BASE_TEXT.replace("trivy fs .", "trivy fs --severity HIGH ."))
    before = git(repo, "rev-parse", "HEAD")
    ok, lines = gate_restamp.restamp(repo, base, "why")
    assert not ok and any("trivy" in ln for ln in lines)
    assert git(repo, "rev-parse", "HEAD") == before
    assert git(repo, "status", "--porcelain") == ""


def test_an_unexpected_exit_raises(repo):
    change(repo, BASE_TEXT.replace("pytest", "pytest -q"))
    with pytest.raises(core.PlatformError, match="exit 2"):
        gate_restamp.restamp(repo, "no-such-ref", "why")


def test_applies_needs_both_files(repo, tmp_path_factory):
    assert gate_restamp.applies(repo)
    assert not gate_restamp.applies(tmp_path_factory.mktemp("component"))
    (repo / gate_restamp.SCRIPT).unlink()
    assert not gate_restamp.applies(repo)
