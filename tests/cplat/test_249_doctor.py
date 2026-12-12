"""Spec 249 acceptance tests, `/platform:doctor` in a cluster repo (AC-249.6): each namespace whose pull secret was made by hand is
listed with the step that removes it, a cluster without a conflict gets one OK row, and no Secret data is ever read.

Contract: design.md section 7. kubectl is a PATH stub for everything but the two calls of the contract, which `doctor.run` answers from
a table (`intercept`); `doctor.check_repo` runs for real on a Copier render of templates/cluster-gitops."""
import re
from types import SimpleNamespace

import pytest

import doctor
from cluster_fixtures import base, cluster_repo, git_repo, render_ok, soft, stubs
from support_201 import HOME, kube_stub, multi, run_render, todo, user_settings
from support_249 import ES, OPS, PULL

LOCAL_CTX, HOME_CTX = "ctx-local", "ctx-home"
HAND = "Secret ghcr-pull in {ns} was made by hand, not by the platform; the platform leaves it alone"
FIX = ("kubectl --context {ctx} -n {ns} delete secret ghcr-pull "
       "(the platform's Secret replaces it within two minutes; running pods keep running)")
PLATFORM = "cluster-gitops"


def cluster_state():
    return {"k8s": "1.31.4", "argo": "2.13.1", "bundle": "v1.2.0", "gateway": ["traefik.io/gateway-controller"], "apps": {}}


def intercept(monkeypatch, namespaces: dict[str, list[str]], secrets: dict[str, dict[str, str]], fail=()):
    """Answer `kubectl get namespaces -l ...` and `kubectl get secrets -A --field-selector ...` per context: namespaces[ctx] lists the
    labelled namespaces, secrets[ctx] maps a namespace to the managed-by label of its Secret (an empty string: no label)."""
    real = doctor.run
    calls: list[list[str]] = []

    def context(cmd):
        return cmd[cmd.index("--context") + 1] if "--context" in cmd else ""

    def fake(cmd, *a, **k):
        is_ns = cmd and cmd[0] == "kubectl" and "namespaces" in cmd and "-l" in cmd
        is_secret = cmd and cmd[0] == "kubectl" and "secrets" in cmd and any(str(c).startswith("--field-selector") for c in cmd)
        if not (is_ns or is_secret):
            return real(cmd, *a, **k)
        calls.append(list(cmd))
        ctx = context(cmd)
        if ctx in fail:
            return SimpleNamespace(stdout="", stderr="Error from server (Forbidden)", returncode=1)
        if is_ns:
            return SimpleNamespace(stdout=" ".join(namespaces.get(ctx, namespaces.get("", []))), stderr="", returncode=0)
        table = secrets.get(ctx, secrets.get("", {}))
        return SimpleNamespace(stdout="".join(f"{ns} {mb}\n" for ns, mb in table.items()), stderr="", returncode=0)
    monkeypatch.setattr(doctor, "run", fake)
    return calls


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path / "w")
    stubs(tmp_path, monkeypatch)
    run_render(repo, multi(operators=OPS, pullSecret=PULL, systems=todo()))    # not asserted: the tests show what is missing
    soft(git_repo, repo, tmp_path)
    user_settings(tmp_path, monkeypatch, f"kube_contexts: {{local: {LOCAL_CTX}, home: {HOME_CTX}}}\n")
    kube_stub(tmp_path, monkeypatch, reachable=(LOCAL_CTX, HOME_CTX), state={LOCAL_CTX: cluster_state(), HOME_CTX: cluster_state()})
    return repo


def rows(repo):
    return {c["name"]: c for c in doctor.check_repo(repo)}


def pull_rows(r):
    return {n: c for n, c in r.items() if n.startswith("pull secret")}


def test_ac_249_6_a_hand_made_secret_is_one_warning_per_namespace_with_the_step_that_removes_it(world, monkeypatch):  # AC-249.6
    spaces = ["todo-dev", "todo-staging", "todo-prod"]
    intercept(monkeypatch, {LOCAL_CTX: spaces, HOME_CTX: spaces},
              {LOCAL_CTX: {"todo-dev": PLATFORM, "todo-staging": ""}, HOME_CTX: {"todo-dev": PLATFORM, "todo-prod": PLATFORM}})
    r = pull_rows(rows(world))
    row = r.get("pull secret todo-staging (local)", {})
    assert row.get("status") == "warn", sorted(r)
    assert row.get("detail") == HAND.format(ns="todo-staging")
    assert row.get("fix") == FIX.format(ctx=LOCAL_CTX, ns="todo-staging")
    assert "pull secret (local)" not in r, "a cluster with a conflict gets no OK row"


def test_ac_249_6_a_cluster_without_a_conflict_gets_one_ok_row_counting_its_namespaces(world, monkeypatch):  # AC-249.6
    spaces = ["todo-dev", "todo-staging", "todo-prod"]
    intercept(monkeypatch, {LOCAL_CTX: spaces, HOME_CTX: spaces},
              {LOCAL_CTX: {"todo-dev": PLATFORM}, HOME_CTX: {"todo-dev": PLATFORM, "todo-prod": PLATFORM}})
    r = pull_rows(rows(world))
    assert set(r) == {"pull secret (local)", "pull secret (home)"}
    local, home = r.get("pull secret (local)", {}), r.get("pull secret (home)", {})
    assert (local.get("status"), local.get("detail")) == ("ok", "ghcr-pull for ghcr.io in 1 of 3 system namespace(s)")
    assert (home.get("status"), home.get("detail")) == ("ok", "ghcr-pull for ghcr.io in 2 of 3 system namespace(s)")


def test_ac_249_6_each_cluster_is_read_in_its_own_context(world, monkeypatch):  # AC-249.6
    calls = intercept(monkeypatch, {LOCAL_CTX: ["todo-dev"], HOME_CTX: ["todo-prod"]},
                      {LOCAL_CTX: {"todo-dev": ""}, HOME_CTX: {"todo-prod": PLATFORM}})
    r = pull_rows(rows(world))
    assert "pull secret todo-dev (local)" in r and "pull secret todo-prod (home)" not in r
    assert r.get("pull secret (home)", {}).get("detail") == "ghcr-pull for ghcr.io in 1 of 1 system namespace(s)"
    assert {c[c.index("--context") + 1] for c in calls} == {LOCAL_CTX, HOME_CTX}
    assert any("app.kubernetes.io/managed-by=gitops-app" in c for c in calls if "namespaces" in c)
    assert any("metadata.name=ghcr-pull" in " ".join(c) for c in calls if "secrets" in c)


def test_ac_249_6_doctor_reads_no_secret_data(world, monkeypatch):  # AC-249.6
    calls = intercept(monkeypatch, {LOCAL_CTX: ["todo-dev"], HOME_CTX: ["todo-dev"]}, {LOCAL_CTX: {"todo-dev": ""}, HOME_CTX: {}})
    rows(world)
    secret_calls = [c for c in calls if "secrets" in c]
    assert secret_calls, "doctor asks for the Secrets named after the pull secret"
    for c in secret_calls:
        text = " ".join(c)
        assert "jsonpath" in text and ".data" not in text, text
        assert not re.search(r"(-o|--output)[ =](json|yaml)", text), text


def test_ac_249_6_a_failing_kubectl_is_one_warning_for_that_cluster(world, monkeypatch):  # AC-249.6
    intercept(monkeypatch, {LOCAL_CTX: ["todo-dev"], HOME_CTX: ["todo-dev"]}, {LOCAL_CTX: {}, HOME_CTX: {}}, fail=(HOME_CTX,))
    r = pull_rows(rows(world))
    assert r.get("pull secret (home)", {}).get("status") == "warn", sorted(r)
    assert r["pull secret (home)"]["detail"] == f"cannot read namespaces or secrets in the context {HOME_CTX}"
    assert r.get("pull secret (local)", {}).get("status") == "ok"


def test_ac_249_6_a_cluster_without_a_pull_secret_gets_no_row_and_no_call(shared_renders, tmp_path, monkeypatch):  # AC-249.6
    repo = cluster_repo(shared_renders, tmp_path / "w")
    stubs(tmp_path, monkeypatch)
    run_render(repo, multi(operators=OPS, systems=todo()), {HOME: {"pullSecret": PULL}})    # only home declares one
    soft(git_repo, repo, tmp_path)
    user_settings(tmp_path, monkeypatch, f"kube_contexts: {{local: {LOCAL_CTX}, home: {HOME_CTX}}}\n")
    kube_stub(tmp_path, monkeypatch, reachable=(LOCAL_CTX, HOME_CTX), state={LOCAL_CTX: cluster_state(), HOME_CTX: cluster_state()})
    calls = intercept(monkeypatch, {LOCAL_CTX: ["todo-dev"], HOME_CTX: ["todo-prod"]},
                      {LOCAL_CTX: {"todo-dev": ""}, HOME_CTX: {"todo-prod": PLATFORM}})
    r = pull_rows(rows(repo))
    assert set(r) == {"pull secret (home)"}, sorted(r)
    assert {c[c.index("--context") + 1] for c in calls} == {HOME_CTX}


def test_ac_249_6_a_repo_with_one_cluster_lists_each_namespace_without_a_suffix(shared_renders, tmp_path, monkeypatch):  # AC-249.6
    repo = cluster_repo(shared_renders, tmp_path / "w")
    stubs(tmp_path, monkeypatch)
    soft(render_ok, repo, base(operators=[ES], pullSecret=PULL, systems={"todo": {"repo": "acme/todo-gitops"}}))
    soft(git_repo, repo, tmp_path)
    kube_stub(tmp_path, monkeypatch)
    intercept(monkeypatch, {"": ["todo-dev", "todo-staging"]}, {"": {"todo-dev": PLATFORM, "todo-staging": ""}})
    r = pull_rows(rows(repo))
    assert set(r) == {"pull secret todo-staging"}
    row = r.get("pull secret todo-staging", {})
    assert row.get("status") == "warn" and row.get("detail") == HAND.format(ns="todo-staging")
    assert "-n todo-staging delete secret ghcr-pull (the platform's Secret replaces it within two minutes; running pods keep running)" in \
        row.get("fix", "")
