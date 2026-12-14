"""Spec 246 acceptance tests, `/platform:doctor` and `cplat cluster new` know `lgtm` in a cluster repo (AC-246.1).

Contract: design.md ("cplat"). kubectl is faked by replacing `doctor.run` for the `get deploy` queries (as test_cluster_125_doctor.py
does); every other command runs for real on a Copier render of templates/cluster-gitops."""
from types import SimpleNamespace

import pytest
import yaml

import cplat
import doctor
from cluster_fixtures import ORG, base, cluster_repo, git_repo, platform_module, render_ok, soft, stubs
from support_201 import HOME, LOCAL, kube_stub, multi, run_render, user_settings

SELECTOR = "app=lgtm"
LOCAL_CTX, HOME_CTX = "ctx-local", "ctx-home"


def pin() -> str:
    return platform_module("render_246_doctor").LGTM_IMAGE.split("@")[0].rsplit(":", 1)[-1]


def fake_kubectl(monkeypatch, tag: str | None, calls: list | None = None):
    """The Deployment labelled app=lgtm runs `tag` (None: not installed); other kubectl calls go to the real `run`."""
    monkeypatch.setattr(doctor.shutil, "which", lambda t: f"/usr/bin/{t}")
    real = doctor.run

    def fake(cmd, *a, **k):
        if cmd[0] == "kubectl" and "deploy" in cmd:
            if calls is not None:
                calls.append(cmd)
            if SELECTOR in cmd:
                out = f"grafana/otel-lgtm:{tag}@sha256:{'a' * 64}" if tag else ""
                return SimpleNamespace(stdout=out, stderr="", returncode=0)
            return SimpleNamespace(stdout="", stderr="", returncode=0)
        if cmd[0] == "kubectl" and "current-context" in cmd:
            return SimpleNamespace(stdout="k3d-home-local", stderr="", returncode=0)
        if cmd[0] == "kubectl" and "--context" not in cmd:
            return SimpleNamespace(stdout="", stderr='Error from server (NotFound): x not found', returncode=1)
        return real(cmd, *a, **k)
    monkeypatch.setattr(doctor, "run", fake)


class Rows(dict):
    def __getitem__(self, name):
        assert name in self, f"doctor has a row '{name}' (rows: {sorted(self)})"
        return super().__getitem__(name)


def rows(repo, contexts=None):
    found = doctor.check_repo(repo, contexts) if contexts else doctor.check_repo(repo)
    return Rows((c["name"], c) for c in found)


@pytest.fixture()
def single(shared_renders, tmp_path):
    r = cluster_repo(shared_renders, tmp_path / "w")
    soft(render_ok, r, base(operators=["lgtm"]))
    soft(git_repo, r, tmp_path)
    return r


def test_ac_246_1_a_listed_lgtm_at_the_pinned_version_is_ok(single, monkeypatch):  # AC-246.1
    calls: list = []
    fake_kubectl(monkeypatch, pin(), calls)
    r = rows(single)
    assert r["operator lgtm"]["status"] == "ok", r
    assert r["operator lgtm"]["detail"] == f"installed {pin()}, expected {pin()} (cluster.yaml)"
    assert any(SELECTOR in c for c in calls)
    assert "cluster.yaml" not in r, "no 'unreadable or not valid' row"


def test_ac_246_1_a_missing_lgtm_warns_with_the_bootstrap_fix(single, monkeypatch):  # AC-246.1
    fake_kubectl(monkeypatch, None)
    row = rows(single)["operator lgtm"]
    assert row["status"] == "warn"
    assert row["detail"] == f"not installed in the current kube context, expected {pin()} (cluster.yaml)"
    assert "devbox run bootstrap" in row["fix"]


def test_ac_246_1_a_different_lgtm_version_warns_with_the_sync_fix(single, monkeypatch):  # AC-246.1
    fake_kubectl(monkeypatch, "0.1.0")
    row = rows(single)["operator lgtm"]
    assert row["status"] == "warn" and row["detail"] == f"installed 0.1.0, expected {pin()} (cluster.yaml)"
    assert row["fix"] == "sync operator-lgtm in Argo CD"


def test_ac_246_1_a_cluster_repo_with_clusters_gets_a_row_per_cluster(shared_renders, tmp_path, monkeypatch):  # AC-246.1
    repo = cluster_repo(shared_renders, tmp_path / "w")
    run_render(repo, multi(operators=["lgtm"]))
    soft(git_repo, repo, tmp_path)
    user_settings(tmp_path, monkeypatch, f"kube_contexts: {{local: {LOCAL_CTX}, home: {HOME_CTX}}}\n")
    state = {"k8s": "1.31.4", "argo": "2.13.1", "bundle": "v1.2.0", "gateway": ["traefik.io/gateway-controller"], "apps": {}}
    kube_stub(tmp_path, monkeypatch, reachable=(LOCAL_CTX, HOME_CTX), state={LOCAL_CTX: state, HOME_CTX: state})
    real = doctor.run

    def fake(cmd, *a, **k):
        if cmd[0] == "kubectl" and "deploy" in cmd and SELECTOR in cmd:
            return SimpleNamespace(stdout=f"grafana/otel-lgtm:{pin()}@sha256:{'a' * 64}", stderr="", returncode=0)
        return real(cmd, *a, **k)
    monkeypatch.setattr(doctor, "run", fake)
    r = rows(repo)
    for c in (LOCAL, HOME):
        assert r[f"operator lgtm ({c})"]["status"] == "ok", sorted(r)
        assert r[f"operator lgtm ({c})"]["detail"] == f"installed {pin()}, expected {pin()} (cluster.yaml)"
    assert not [n for n, row in r.items() if "versions" in row["detail"] and "unreadable" in row["detail"]]


# ---------------- cplat cluster new --operators lgtm ----------------

def run(*argv, capsys):
    try:
        rc = cplat.main(["cluster", *map(str, argv)])
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def test_ac_246_1_cluster_new_accepts_lgtm_as_an_operator(tmp_path, monkeypatch, capsys):  # AC-246.1
    stubs(tmp_path, monkeypatch)
    (tmp_path / "out").mkdir()
    rc, out, err = run("new", "demo", "--org", ORG, "--dir", tmp_path / "out", "--skip-tasks", "--operators", "kyverno,lgtm", capsys=capsys)
    assert rc == 0, out + err
    doc = yaml.safe_load((tmp_path / "out" / "demo" / "cluster.yaml").read_text())
    assert doc["operators"] == ["kyverno", "lgtm"]


def test_ac_246_1_the_hint_for_an_unknown_operator_lists_lgtm(tmp_path, monkeypatch, capsys):  # AC-246.1
    stubs(tmp_path, monkeypatch)
    rc, out, err = run("new", "demo", "--org", ORG, "--dir", tmp_path / "out", "--skip-tasks", "--operators", "nope", capsys=capsys)
    assert rc == 1 and "--operators: 'nope' is not an operator" in err, out + err
    assert "kyverno, lgtm, metrics-server" in err
