"""#1691: the local cluster is named after the cluster repo, so cplat finds it by the system's Argo CD application."""
import pytest

import localcluster
import localport

HOME = "k3d-acme-cluster-local"
OTHER = "k3d-castle-local"


@pytest.fixture
def cluster(monkeypatch):
    localcluster.reset()
    calls = []

    def start(contexts, runs):
        def kubectl(args):
            calls.append(args)
            if args[0] == "config":
                return "\n".join(contexts) + "\n"
            ctx, app = args[1], args[6]
            return f"application.argoproj.io/{app}\n" if app in runs.get(ctx, ()) else ""
        monkeypatch.setattr(localcluster, "_kubectl", kubectl)
        return calls
    yield start
    localcluster.reset()


def test_the_cluster_repos_cluster_is_found_by_the_systems_root_application(cluster):
    cluster([OTHER, HOME, "prod-eu"], {HOME: ["shop-root"], OTHER: ["castle-root"], "prod-eu": ["shop-root"]})
    assert localcluster.context("shop") == HOME


def test_a_cluster_named_after_the_system_wins_without_a_question(cluster):
    calls = cluster(["k3d-shop-local", HOME], {HOME: ["shop-root"]})
    assert localcluster.context("shop") == "k3d-shop-local" and len(calls) == 1


@pytest.mark.parametrize("runs", [{}, {HOME: ["shop-root"], OTHER: ["shop-root"]}])
def test_no_match_or_two_matches_are_never_guessed(cluster, runs):
    cluster([OTHER, HOME], runs)
    assert localcluster.context("shop") is None


def test_the_answer_is_asked_once_per_call_of_cplat(cluster):
    calls = cluster([HOME], {HOME: ["shop-root"]})
    assert [localcluster.context("shop", {HOME}) for _ in range(3)] == [HOME] * 3 and len(calls) == 1


def test_the_local_port_is_the_one_of_the_cluster_that_runs_the_system(cluster, monkeypatch):
    cluster([OTHER, HOME], {HOME: ["shop-root"]})
    monkeypatch.setattr(localport, "docker_port", lambda name: {"acme-cluster-local": 8090}.get(name))
    assert localport.lookup("shop") == 8090 and localport.lookup("other") is None


def test_a_failing_kubectl_gives_none(monkeypatch):
    localcluster.reset()
    monkeypatch.setattr(localcluster, "_kubectl", lambda args: None)
    assert localcluster.context("shop") is None and localcluster.context(None) is None
