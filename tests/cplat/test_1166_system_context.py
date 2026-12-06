"""#1166: a wait for a system's environment reads the system's own cluster, not a current context another session switched.

Journey 30: `cplat instance promote ... --to staging --smoke --refresh` (no --context) waited 9 minutes on `truenas-k8s`, the
current context another session had chosen. That cluster runs another system that also has an `addon-postgres-dev` app, so the
"is this the system's cluster" check passed on it. Seams: the world of spec 143 (`test_143_envwait`), with an Argo CD per kube
context.
"""
import json
import subprocess

import pytest

import appship_state
import promote
from test_143_envwait import World, app

LOCAL = "k3d-shop-local"          # the cluster `cluster-up` makes for system shop
OTHER = "truenas-k8s"             # another system's cluster, the current context


class Clusters:
    """`envwait.kubectl` over several clusters: `apps[context]` is that cluster's Argo CD applications."""

    def __init__(self, current, apps, kubeconfig):
        self.current, self.apps, self.kubeconfig = current, apps, kubeconfig
        self.calls: list[list[str]] = []

    def __call__(self, args, context=None, check=False):
        self.calls.append([context or "", *args])
        if args[:2] == ["config", "current-context"]:
            return subprocess.CompletedProcess(args, 0, self.current + "\n", "")
        if args[:2] == ["config", "get-contexts"]:
            return subprocess.CompletedProcess(args, 0, "".join(f"{c}\n" for c in self.kubeconfig), "")
        if "annotate" in args:
            return subprocess.CompletedProcess(args, 0, "", "")
        if "applications" in args and "get" in args:
            items = [{"metadata": {"name": n}, "status": st} for n, st in self.apps.get(context or self.current, {}).items()]
            return subprocess.CompletedProcess(args, 0, json.dumps({"items": items}), "")
        return subprocess.CompletedProcess(args, 1, "", f"unexpected kubectl {args}")

    def read_from(self) -> set[str]:
        return {c[0] for c in self.calls if "applications" in c and "get" in c}


@pytest.fixture()
def w(tmp_path, monkeypatch, capsys):
    return World(tmp_path, monkeypatch, capsys)


def _clusters(w, monkeypatch, kubeconfig):
    other = {"addon-postgres-dev": app("f" * 40), "stock-manager-dev": app("f" * 40)}   # another system's apps
    k = Clusters(OTHER, {OTHER: other, LOCAL: w.ready()}, kubeconfig)
    monkeypatch.setattr("envwait.kubectl", k)
    return k


def test_the_wait_reads_the_systems_local_cluster_not_the_current_context(w, monkeypatch):
    """No --context and no setting: the wait reads k3d-<system>-local, which the kubeconfig has, and never the current one."""
    k = _clusters(w, monkeypatch, [OTHER, LOCAL])
    rc, out, err, _ = w.wait("--env", "dev", context=False)
    assert rc == 0, (out, err)
    assert k.read_from() == {LOCAL}


def test_the_context_the_system_ship_run_recorded_wins(w, monkeypatch):
    """The system ship state names the system's cluster: that context is read, without asking the kubeconfig."""
    k = _clusters(w, monkeypatch, [OTHER])
    k.apps["k3d-recorded"] = k.apps.pop(LOCAL)
    appship_state.state_path(w.repo).write_text(json.dumps({"spec": "001", "phase": "repos", "context": "k3d-recorded"}))
    rc, out, err, _ = w.wait("--env", "dev", context=False)
    assert rc == 0, (out, err)
    assert k.read_from() == {"k3d-recorded"}


def test_another_systems_cluster_is_refused_at_once(w, monkeypatch):
    """No cluster of the system is known and the current context runs another system with an app of the same resource name
    (`addon-postgres-dev`): the wait stops at once, naming the context, instead of waiting out its timeout there."""
    _clusters(w, monkeypatch, [OTHER])
    rc, out, err, _ = w.wait("--env", "dev", context=False)
    assert rc != 0 and w.t["slept"] == 0, (out, err)
    assert f"{OTHER} (the current context) is not the cluster of system shop" in err


def test_promote_smoke_waits_on_the_systems_cluster(w, monkeypatch):
    """`instance promote --smoke` without --context hands the wait no context; the wait still reads the system's cluster."""
    k = _clusters(w, monkeypatch, [OTHER, LOCAL])
    import envwait
    seen = {}
    real = envwait.system_wait

    def spy(repo, ns, command):
        seen["context"] = ns.context
        return real(repo, ns, command)
    monkeypatch.setattr(envwait, "system_wait", spy)
    ns = promote.argparse.Namespace(to="staging", pr=False, dry_run=False, all=False, app=None, context=None, refresh=True,
                                    timeout=60.0)
    staged = w.repo / "applications" / "shop" / "system.yaml"
    staged.write_text(staged.read_text().replace("instances: {dev: {}}", "instances: {dev: {}, staging: {}}"))
    w.head = w.commit("sha-" + "4f2a91c" + "0" * 33)
    k.apps[LOCAL] = {**w.ready(), "todo-api-staging": app(w.head, images=[w.image])}
    monkeypatch.setattr(promote, "component_clone", lambda repo, slug: (_ for _ in ()).throw(promote.PlatformError("offline")))
    code = promote._smoke_staging(ns, w.repo, w.repo / "applications" / "shop", ["todo-api"])
    assert seen["context"] is None
    assert k.read_from() == {LOCAL}
    assert code == 3          # READY on the system's cluster; the smoke itself is not run offline
