"""The e2e scripts give Argo CD's Redis a second image source when public.ecr.aws refuses the runner."""
import os
import subprocess
from pathlib import Path

import pytest
from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "tests" / "e2e"
ECR = "public.ecr.aws/docker/library/redis:8.2.3-alpine"


def _run(tmp_path, available: str, reason: str, image: str = ECR):
    """Runs e2e_redis_fallback against a fake kubectl; returns the process and the `set image` calls."""
    calls = tmp_path / "calls"
    calls.write_text("")
    fake = tmp_path / "kubectl"
    fake.write_text(with_prelude(f'#!/usr/bin/env bash\ncase "$*" in\n  *availableReplicas*) printf "%s" "{available}" ;;\n'
                                 f'  *waiting.reason*) printf "%s" "{reason}" ;;\n  *"set image"*) echo "$*" >> {calls} ;;\n'
                                 f'  *image*) printf "%s" "{image}" ;;\nesac\n'))
    fake.chmod(0o755)
    script = f'set -euo pipefail; sleep() {{ :; }}; . {E2E}/lib/redis-fallback.sh; e2e_redis_fallback {fake} --context k3d-x'
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env={**os.environ, "E2E_REDIS_TRIES": "2"})
    return r, calls.read_text().splitlines()


@pytest.mark.parametrize("reason", ["ErrImagePull", "ImagePullBackOff"])
def test_a_refused_pull_switches_to_the_second_source(tmp_path, reason):
    r, calls = _run(tmp_path, "", reason)
    assert r.returncode == 0, r.stderr
    assert calls == ["--context k3d-x -n argocd set image deploy/argocd-redis redis=mirror.gcr.io/library/redis:8.2.3-alpine"]


@pytest.mark.parametrize(("available", "reason", "image"), [
    ("1", "", ECR),                                         # Redis runs
    ("", "ContainerCreating", ECR),                         # still pulling
    ("", "ImagePullBackOff", "example.com/redis:1"),        # another source: nothing known to switch to
])
def test_otherwise_the_image_stays(tmp_path, available, reason, image):
    r, calls = _run(tmp_path, available, reason, image)
    assert r.returncode == 0, r.stderr
    assert calls == []


@pytest.mark.parametrize("name", ["migrate.sh", "clusters.sh", "external-namespace.sh"])
def test_the_scripts_that_wire_argo_cd_use_it(name):
    text = (E2E / name).read_text()
    assert "lib/redis-fallback.sh" in text and "\n  e2e_redis_fallback kk" in text
