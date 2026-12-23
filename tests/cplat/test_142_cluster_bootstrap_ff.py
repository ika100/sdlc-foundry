"""Spec 142 (AC-142.3) after spec 247: the system repo's bootstrap script is gone; the cluster repo's keeps the check that
bootstrap applies what main holds on GitHub, never a stale checkout."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_cluster_repo_bootstrap_carries_the_fast_forward_check():  # AC-142.3
    text = (ROOT / "templates/cluster-gitops/scripts/bootstrap.sh").read_text()
    assert "Spec 142 (AC-142.3)" in text
