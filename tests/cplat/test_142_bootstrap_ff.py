"""Spec 142 (AC-142.3): bootstrap applies what main holds on GitHub. In the journey of 2026-11-05 the local main was behind
the merged gitops PR, so the first `devbox run bootstrap` applied a stale checkout. Since spec 247 only the cluster repo has a
bootstrap; the system repo's recipe is a pointer (AC-247.3). The check runs in `templates/cluster-gitops/scripts/bootstrap.sh`."""
import subprocess

import pytest

from cluster_fixtures import cluster_repo, stubs
from support_201 import kube_calls, kube_stub, multi, render_clusters, todo
from test_201_bootstrap import CTX, HOME, TOOLS, boot, clustered  # noqa: F401  (helpers of the bootstrap tests)


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def behind(shared_renders, tmp_path, monkeypatch):
    """A cluster repo clone whose origin/main has one more commit than its main."""
    repo = cluster_repo(shared_renders, tmp_path)
    stubs(tmp_path, monkeypatch, extra=TOOLS)
    log = kube_stub(tmp_path, monkeypatch, reachable=(CTX, "k3d-home-local", "k3d-home-home"))
    clustered(repo)
    origin, other = tmp_path / "origin.git", tmp_path / "other"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A", "-f")
    git(repo, "commit", "-qm", "init")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    subprocess.run(["git", "clone", "-q", str(origin), str(other)], check=True, capture_output=True)
    (other / "newer.txt").write_text("merged on GitHub\n")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "newer")
    git(other, "push", "-q", "origin", "main")
    return repo, log


def test_a_main_that_is_behind_is_fast_forwarded_before_anything_is_applied_ac_142_3(behind):  # AC-142.3
    repo, log = behind
    p = boot(repo, HOME)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "fast-forwarded main" in p.stdout and (repo / "newer.txt").is_file()
    assert kube_calls(log), "bootstrap applied nothing"


def test_a_checkout_that_cannot_fast_forward_stops_before_applying_ac_142_3(behind):  # AC-142.3
    repo, log = behind
    git(repo, "switch", "-qc", "feature/x")
    p = boot(repo, HOME)
    assert p.returncode == 1 and "behind origin/main" in p.stderr and "git switch main && git pull --ff-only" in p.stderr
    assert not any(" apply " in f" {ln} " for ln in kube_calls(log))
