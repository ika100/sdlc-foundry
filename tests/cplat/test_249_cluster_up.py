"""Spec 249 acceptance tests, `devbox run cluster-up` (scripts/cluster-up.sh): no pull secret made by hand in any namespace, the user's
token written only into the default local secret store, and one line when no pull secret is declared (AC-249.7, replaces AC-125.15).

Contract: design.md section 5. k3d, docker, helm, curl, gh and kubectl are PATH stubs that log their arguments, so the test reads the
calls and never needs a cluster."""
import re
import sys

from waiting import with_prelude
import pytest

from cluster_fixtures import ORG, base, cluster_repo, render_ok, script, soft, stubs, sys_doc, system_repo
from support_249 import ES, EXTERNAL_STORE, VAULT

TOKEN = "tok-read-packages-4711"
ENV = {"LOCAL_HTTP_PORT": "8098", "STUB_PORT": "8098", "PULL_TOKEN": TOKEN}
ALPHA = f"{ORG}/alpha-gitops"


RECORD = '''#!{py}
import os, sys
for a in sys.argv[1:]:
    if a.startswith("--from-file=token="):
        with open(os.environ["TOKEN_LOG"], "a") as f:
            f.write(open(a.split("=", 2)[2]).read() + "\\n")
os.execv("{base}", ["{base}", *sys.argv[1:]])
'''


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path)
    s = stubs(tmp_path, monkeypatch, extra=("k3d", "docker", "helm", "curl"))
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha"))
    kubectl = s["bin"] / "kubectl"      # records what the --from-file=token= argument holds, then behaves as the stub
    base = s["bin"] / "kubectl-base"
    base.write_text(kubectl.read_text())
    base.chmod(0o755)
    kubectl.write_text(with_prelude(RECORD.replace("{py}", sys.executable).replace("{base}", str(base))))
    s["tokens"] = tmp_path / "tokens.log"
    monkeypatch.setenv("TOKEN_LOG", str(s["tokens"]))
    return repo, s


def declare(repo, **more):
    soft(render_ok, repo, base(operators=[ES], systems={"alpha": {"repo": ALPHA}}, **more))


def up(repo):
    p = script(repo, "cluster-up.sh", env=ENV)
    return p, p.stdout + p.stderr


def by_hand(log: str) -> list[str]:
    return [ln for ln in log.splitlines() if re.search(r"docker-registry|imagePullSecrets|ghcr-pull|create (namespace|ns) \S+-(dev|staging|prod)", ln)]


def test_ac_249_7_without_a_pull_secret_cluster_up_says_so_in_one_line_and_makes_none(world):  # AC-249.7
    repo, s = world
    declare(repo)
    p, out = up(repo)
    assert p.returncode == 0, out
    assert len([ln for ln in out.splitlines() if "private images need pullSecret in cluster.yaml" in ln]) == 1, out
    assert "No pull secret: private images need pullSecret in cluster.yaml" in out
    assert not by_hand(s["kube_log"].read_text())
    assert "secrets-store" not in s["kube_log"].read_text()


def test_ac_249_7_it_writes_the_users_token_into_the_default_local_store_and_makes_no_pull_secret_by_hand(world):  # AC-249.7
    repo, s = world
    declare(repo, pullSecret={"key": "ghcr-read"})
    p, out = up(repo)
    assert p.returncode == 0, out
    log = s["kube_log"].read_text()
    writes = [ln for ln in log.splitlines() if "secrets-store" in ln and "secret generic ghcr-read" in ln]
    assert len(writes) == 1 and "--context k3d-home-local" in writes[0], log
    assert f"username={ORG}" in writes[0] and "--from-file=token=" in writes[0]
    assert not by_hand(log), "no ghcr-pull, docker-registry Secret, imagePullSecrets patch or hand-made namespace"
    assert "Pull secret: wrote your token (PULL_TOKEN, default gh auth token) into the local secret store entry ghcr-read; " \
           "Argo CD syncs ghcr-pull into every system namespace" in out


def test_ac_249_7_the_token_is_never_printed_nor_passed_as_an_argument(world):  # AC-249.7
    repo, s = world
    declare(repo, pullSecret={"key": "ghcr-read"})
    p, out = up(repo)
    assert p.returncode == 0, out
    assert TOKEN not in out, "never printed"
    assert TOKEN not in s["kube_log"].read_text(), "kubectl gets it through a process substitution, not an argument"
    assert "--from-literal=token" not in s["kube_log"].read_text()
    assert (s["tokens"].read_text() if s["tokens"].exists() else "").split() == [TOKEN], "the --from-file=token= file holds PULL_TOKEN"


def test_ac_249_7_the_local_store_is_written_before_the_bootstrap(world):  # AC-249.7
    repo, s = world
    declare(repo, pullSecret={"key": "ghcr-read"})
    p, out = up(repo)
    assert p.returncode == 0, out
    kube = [ln for ln in s["kube_log"].read_text().splitlines() if ln.startswith("kubectl ")]
    write = next(i for i, ln in enumerate(kube) if "secret generic ghcr-read" in ln)
    boot = next(i for i, ln in enumerate(kube) if "rendered/operators-root.yaml" in ln)
    assert write < boot


@pytest.mark.parametrize("store", [VAULT, EXTERNAL_STORE], ids=["provider", "external"])
def test_ac_249_7_another_store_gets_no_write_and_one_line_that_says_where_to_store_the_token(world, store):  # AC-249.7
    repo, s = world
    declare(repo, secretStore=store, pullSecret={"key": "ghcr-read"})
    p, out = up(repo)
    assert p.returncode == 0, out
    assert "Pull secret: store a read:packages token in the secret store under ghcr-read (username, token); " \
           "cluster-up writes only the default local store" in out
    log = s["kube_log"].read_text()
    assert "secret generic ghcr-read" not in log and not by_hand(log)


def test_ac_249_7_a_second_run_reuses_the_cluster_and_writes_the_same_entry(world):  # AC-249.7
    repo, s = world
    declare(repo, pullSecret={"key": "ghcr-read"})
    assert up(repo)[0].returncode == 0 and up(repo)[0].returncode == 0
    log = s["kube_log"].read_text()
    assert len([ln for ln in log.splitlines() if "secret generic ghcr-read" in ln]) == 2 and "ghcr-pull" not in log

