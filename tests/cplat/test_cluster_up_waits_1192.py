"""#1192 and #1193: `devbox run cluster-up` (scripts/local-cluster.sh, gitops-app and cluster-gitops).

#1192: devbox's bash has no `compgen`, so the Postgres pre-pull never saw a cluster repo's rendered/<cluster>/operators/ layout and
printed "compgen: command not found" on every run. A bash with the builtin disabled (BASH_ENV) stands in for devbox's bash.

#1193: the waits (Traefik's CRD job, every operator and Argo CD rollout) go on while their namespace progresses (a pod still pulling
or creating, or one more container ready), fail after CLUSTER_WAIT_TIMEOUT seconds without progress or CLUSTER_WAIT_MAX in all, and
then name the pods that are not ready and the command to re-run.

Seam: the real script against fake `k3d`, `gh`, `docker` and a `kubectl` whose `rollout status` of argocd-server fails a set number
of times while `get pods` answers a scripted pod list.
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from waiting import with_prelude

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
PG = "ghcr.io/cloudnative-pg/postgresql:17.11-202610260819-standard-trixie@sha256:" + "e" * 64
ARGO = "quay.io/argoproj/argocd:v3.4.12"
# #1530: the tests that must wait past the idle window use one of IDLE seconds and pause POLL seconds between polls, so that
# FAILS failed rollouts take FAILS * POLL > IDLE seconds by the pauses alone, however fast the runner is, while one poll
# (pause plus a few fake processes) stays far below the window, however slow it is. A 1 s window failed on a loaded runner:
# bash's SECONDS counts whole seconds, so a second boundary between two progress checks already counted as 1 s idle.
IDLE, POLL, FAILS = 5, 0.25, 25
assert FAILS * POLL > IDLE + 1
PAST_IDLE = {"CLUSTER_WAIT_TIMEOUT": str(IDLE), "CLUSTER_WAIT_MAX": "60", "CLUSTER_WAIT_POLL": str(POLL)}

FAKE_KUBECTL = """#!/bin/sh
echo "$*" >> "$KLOG"
case "$*" in
  *"rollout status deploy/argocd-server"*)
    n=$(cat "$FAILS" 2>/dev/null || echo 0)
    if [ "$n" -gt 0 ]; then echo $((n - 1)) > "$FAILS"; echo "error: timed out waiting for the condition" >&2; exit 1; fi
    exit 0 ;;
  *"get pods"*)
    [ -z "$GROW" ] || echo "p$(wc -l < "$PODS" | tr -d ' ') true Running ready:1" >> "$PODS"
    cat "$PODS" 2>/dev/null; exit 0 ;;
  *metrics.k8s.io*) echo True ;;
esac
exit 0
"""
FAKE_DOCKER = """#!/bin/sh
echo "$*" >> "$DLOG"
case "$1" in
  port) echo "0.0.0.0:8123" ;;
  ps) case "$*" in *k3d.role=server*) echo "k3d-demo-local-server-0" ;; esac ;;
esac
exit 0
"""


def cluster_up(tmp_path, template="gitops-app", fails=0, pods="", env=None, files=None):
    """Run `local-cluster.sh up` on a reused cluster; returns (returncode, output, kubectl calls, docker calls)."""
    skeleton = tmp_path / "gitops"
    (skeleton / "applications" / "demo").mkdir(parents=True)
    (skeleton / "scripts").mkdir()
    renderer = "render.py" if template == "gitops-app" else "system_render.py"
    for f in ("local-cluster.sh", "ports.sh", renderer):
        shutil.copy(TEMPLATES / template / "scripts" / f, skeleton / "scripts" / f)
    (skeleton / ".copier-answers.yml").write_text("github_org: acme\n")
    for rel, text in (files or {}).items():
        (skeleton / rel).parent.mkdir(parents=True, exist_ok=True)
        (skeleton / rel).write_text(text)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("k3d", "gh", "helm"):
        (bin_dir / tool).write_text(with_prelude("#!/bin/sh\nexit 0\n"))
    (bin_dir / "kubectl").write_text(with_prelude(FAKE_KUBECTL))
    (bin_dir / "docker").write_text(with_prelude(FAKE_DOCKER))
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    klog, dlog, tmp = tmp_path / "kubectl.log", tmp_path / "docker.log", tmp_path / "tmp"
    klog.touch()
    dlog.touch()
    tmp.mkdir()
    (tmp_path / "fails").write_text(str(fails))
    (tmp_path / "pods").write_text(pods)
    environ = {k: v for k, v in os.environ.items() if k not in ("LOCAL_HTTP_PORT", "PREPULL_POSTGRES") and not k.startswith("CLUSTER_WAIT")}
    environ |= {"PATH": f"{bin_dir}:{os.environ['PATH']}", "GH_TOKEN": "x", "WITH_ESO": "0", "WITH_CNPG": "0", "WITH_LGTM": "0",
                "WITH_KYVERNO": "0", "WITH_ARGO": "1", "LOCAL_CLUSTER": "demo-local", "TMPDIR": str(tmp),
                "KLOG": str(klog), "DLOG": str(dlog), "FAILS": str(tmp_path / "fails"), "PODS": str(tmp_path / "pods"),
                "CLUSTER_WAIT_CHUNK": "1", "CLUSTER_WAIT_POLL": "0.05", **(env or {})}
    run = subprocess.run(["bash", str(skeleton / "scripts" / "local-cluster.sh"), "up"], capture_output=True, text=True,
                         env=environ, cwd=skeleton, timeout=120)
    return run.returncode, run.stdout + run.stderr, klog.read_text().splitlines(), dlog.read_text().splitlines()


# ---------------- #1192: no compgen ----------------

@pytest.mark.parametrize("template", ["gitops-app", "cluster-gitops"])
def test_a_rendered_cluster_operator_is_seen_by_a_bash_without_compgen_1192(tmp_path, template):
    no_compgen = tmp_path / "no-compgen.sh"
    no_compgen.write_text("enable -n compgen 2>/dev/null || true\n")       # what devbox's minimal bash is like
    code, out, _, docker = cluster_up(tmp_path, template, env={"BASH_ENV": str(no_compgen)},
                                      files={"rendered/home/operators/cloudnative-pg.yaml": "kind: Application\n",
                                             "applications/demo/addons/dev/postgres/cluster.yaml": f"kind: Cluster\nspec:\n  imageName: {PG}\n"})
    assert code == 0, out[-1500:]
    assert "compgen" not in out
    assert "Pre-pulling the Postgres image in the background" in out


@pytest.mark.parametrize("template", ["gitops-app", "cluster-gitops"])
def test_the_script_uses_no_completion_builtins_1192(template):
    text = (TEMPLATES / template / "scripts" / "local-cluster.sh").read_text()
    assert "compgen" not in text and "complete -" not in text


# ---------------- #1193: waits on progress ----------------

def test_a_rollout_that_is_still_pulling_keeps_waiting_past_the_idle_window_1193(tmp_path):
    pods = f"argocd-server-7d9 false ContainerCreating {ARGO}\n"
    began = time.monotonic()
    code, out, calls, _ = cluster_up(tmp_path, fails=FAILS, pods=pods, env=PAST_IDLE)
    assert code == 0, out[-1500:]
    assert time.monotonic() - began > IDLE                                  # the wait went on past the idle window
    tries = [c for c in calls if "rollout status deploy/argocd-server" in c]
    assert len(tries) == FAILS + 1 and all("--timeout=1s" in c for c in tries)
    assert "Cluster k3d-demo-local is ready" in out


def test_a_rollout_without_progress_fails_naming_the_pods_and_the_rerun_1193(tmp_path):
    pods = f"argocd-server-7d9 false CrashLoopBackOff {ARGO}\nargocd-redis-1 true Running redis:8\n"
    code, out, _, _ = cluster_up(tmp_path, fails=10_000, pods=pods, env={"CLUSTER_WAIT_TIMEOUT": "1", "CLUSTER_WAIT_MAX": "60"})
    assert code == 1
    assert "without progress (CLUSTER_WAIT_TIMEOUT)" in out and "namespace argocd" in out
    assert f"argocd-server-7d9  CrashLoopBackOff  {ARGO}" in out and "argocd-redis-1" not in out
    assert "re-run 'devbox run cluster-up': it reuses cluster demo-local" in out
    assert "kubectl --context k3d-demo-local -n argocd get pods,events" in out


def test_a_pull_that_never_ends_stops_at_the_cap_and_names_the_image_1193(tmp_path):
    pods = f"argocd-server-7d9 false ImagePullBackOff {ARGO}\n"
    code, out, _, _ = cluster_up(tmp_path, fails=10_000, pods=pods, env={"CLUSTER_WAIT_TIMEOUT": "60", "CLUSTER_WAIT_MAX": "1"})
    assert code == 1
    assert "after 1 s (CLUSTER_WAIT_MAX)" in out and ARGO in out and "still pulling" in out
    assert "devbox run cluster-up" in out


def test_one_more_ready_container_counts_as_progress_1193(tmp_path):
    """Each poll finds one more ready container (GROW) and no pull: the wait goes on past the idle window."""
    began = time.monotonic()
    code, out, _, _ = cluster_up(tmp_path, fails=FAILS, pods=f"argocd-server-7d9 false Running {ARGO}\n",
                                 env=PAST_IDLE | {"GROW": "1"})
    assert code == 0, out[-1500:]
    assert time.monotonic() - began > IDLE                                  # the wait went on past the idle window


def test_no_fixed_rollout_timeouts_are_left_1193():
    text = (TEMPLATES / "gitops-app" / "scripts" / "local-cluster.sh").read_text()
    assert "--timeout=300s" not in text and "--timeout=240s" not in text
    assert text.count("wait_ready ") >= 20
