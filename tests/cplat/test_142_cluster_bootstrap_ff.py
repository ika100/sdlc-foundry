"""Spec 142 (AC-142.3) after spec 247: the system repo's bootstrap script is gone; the cluster repo's keeps the check that
bootstrap applies what main holds on GitHub, never a stale checkout. The script runs against a stale clone, with the
renderer and kubectl stubbed."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]

UV_STUB = """#!/bin/sh
# stands in for scripts/uv-script.sh: the renderer answers for a one-cluster repo named demo
case "$*" in
  *--clusters*) ;;
  *--name*) echo demo ;;
  *--trees*) echo "demo rendered" ;;
  *--crds*) ;;
esac
exit 0
"""


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def behind(tmp_path):
    """A clone of a cluster repo whose origin/main has one more commit than its main."""
    origin, repo, other = tmp_path / "origin.git", tmp_path / "repo", tmp_path / "other"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    for d in (repo, other):
        subprocess.run(["git", "clone", "-q", str(origin), str(d)], check=True, capture_output=True)
        for k, v in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
            git(d, "config", k, v)
    (repo / "scripts").mkdir()
    shutil.copy(ROOT / "templates/cluster-gitops/scripts/bootstrap.sh", repo / "scripts/bootstrap.sh")
    (repo / "scripts/uv-script.sh").write_text(UV_STUB)
    (repo / ".copier-answers.yml").write_text("github_org: acme\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    git(repo, "push", "-q", "origin", "main")
    git(other, "pull", "-q", "origin", "main")
    (other / "newfile.txt").write_text("from origin\n")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "ahead")
    git(other, "push", "-q", "origin", "main")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "kubectl").write_text(with_prelude(f'#!/bin/sh\necho "$@" >> {tmp_path}/kubectl.log\nexit 0\n'))
    (bin_dir / "kubectl").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "KUBE_CONTEXT": "k3d-x", "REPO_TOKEN": "t"}
    return repo, env, tmp_path


def test_the_cluster_repo_bootstrap_fast_forwards_a_stale_main(behind):  # AC-142.3
    repo, env, tmp = behind
    p = subprocess.run(["bash", "scripts/bootstrap.sh"], cwd=repo, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "fast-forwarded main" in p.stdout and (repo / "newfile.txt").is_file()
    assert "-f rendered/operators-root.yaml" in (tmp / "kubectl.log").read_text()


def test_a_checkout_that_cannot_fast_forward_stops_before_applying(behind):  # AC-142.3
    repo, env, tmp = behind
    git(repo, "switch", "-qc", "feature/x")
    p = subprocess.run(["bash", "scripts/bootstrap.sh"], cwd=repo, env=env, capture_output=True, text=True)
    assert p.returncode == 1 and "behind origin/main" in p.stderr
    assert "git switch main && git pull --ff-only" in p.stderr
    assert not (tmp / "kubectl.log").exists()
