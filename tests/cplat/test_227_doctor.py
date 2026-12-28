"""Spec 227 acceptance tests, `/platform:doctor` and the extras (AC-227.7): per cluster every extra with its sync and health state,
and one warning per case: missing from the cluster, not Synced Healthy, also managed by another Argo CD application.

Contract: design.md, "Doctor rows (AC-227.7)". kubectl is a PATH stub that answers per `--context` (support_227.kube_stub_227);
`doctor.check_repo` runs for real on a Copier render of templates/cluster-gitops."""
import pytest

import doctor
from cluster_fixtures import cluster_repo, git_repo, soft, stubs
from support_201 import multi, setup, user_settings
from support_227 import HOME, LOCAL, NAME, app, extra, kube_stub_227, live, ok_render, one, put

LOCAL_CTX, HOME_CTX = "ctx-local", "ctx-home"
CURRENT = "the-wrong-current-context"
OPERATORS = {"operator-cloudnative-pg": "Synced Healthy"}


def local_apps():
    return [
        live("platform-extras", resources=["a", "b", "d", "e"]),
        live("a"),
        live("b", "OutOfSync", "Degraded"),
        live("d"),
        live("e", "OutOfSync", "Progressing"),
        live("old-root", resources=["d", "e"]),
        live("other-root", resources=["e"]),
        live("third-root", resources=["a-file"]),
    ]


def state(raw):
    return {"apps": OPERATORS, "raw_apps": raw, "k8s": "1.31.4", "argo": "2.13.1", "bundle": "v1.2.0", "gateway": ["traefik.io/gateway-controller"]}


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path / "w")
    stubs(tmp_path, monkeypatch)
    setup(repo, multi())
    for n in "abcde":
        extra(repo, LOCAL, f"{n}.yaml", app(n))
    put(repo, "clusters/home/extras/.gitkeep", "")
    soft(ok_render, repo)
    soft(git_repo, repo, tmp_path)
    user_settings(tmp_path, monkeypatch, f"kube_contexts: {{local: {LOCAL_CTX}, home: {HOME_CTX}}}\n")

    def kube(local=None, home=None, reachable=(LOCAL_CTX, HOME_CTX)):
        return kube_stub_227(tmp_path, monkeypatch, reachable=reachable,
                             state={LOCAL_CTX: state(local_apps() if local is None else local), HOME_CTX: state([] if home is None else home)})
    return repo, kube


def found(repo, contexts=None) -> list[dict]:
    return doctor.check_repo(repo, contexts) if contexts else doctor.check_repo(repo)


def extras_rows(rows, cluster) -> list[dict]:
    return [r for r in rows if r["name"].endswith(f"({cluster})") and r["name"].startswith(("extra ", "extras ("))]


def by_name(rows, name) -> list[dict]:
    return [r for r in rows if r["name"] == name]


def test_ac_227_7_an_extra_that_is_synced_and_healthy_is_listed_ok(world):  # AC-227.7
    repo, kube = world
    kube()
    rows = by_name(found(repo), "extra a (local)")
    assert [(r["status"], r["detail"]) for r in rows] == [("ok", "Synced, Healthy")]


def test_ac_227_7_an_extra_missing_from_the_cluster_is_one_warning_naming_it(world):  # AC-227.7
    repo, kube = world
    kube()
    rows = by_name(found(repo), "extra c (local)")
    assert len(rows) == 1
    assert rows[0]["status"] == "warn" and rows[0]["detail"] == f"not in the cluster: no application c in the context {LOCAL_CTX}"
    assert rows[0]["fix"] == f"kubectl --context {LOCAL_CTX} -n argocd get application platform-extras -o yaml"


def test_ac_227_7_an_extra_that_is_not_synced_healthy_is_one_warning_with_its_state(world):  # AC-227.7
    repo, kube = world
    kube()
    rows = [r for r in by_name(found(repo), "extra b (local)")]
    assert len(rows) == 1
    assert rows[0]["status"] == "warn" and rows[0]["detail"] == "OutOfSync, Degraded"
    assert rows[0]["fix"] == f"kubectl --context {LOCAL_CTX} -n argocd get application b -o yaml"


def test_ac_227_7_an_extra_another_application_also_manages_is_one_warning_naming_the_manager(world):  # AC-227.7
    repo, kube = world
    kube()
    warns = [r for r in by_name(found(repo), "extra d (local)") if r["status"] == "warn"]
    assert len(warns) == 1
    assert warns[0]["detail"] == "also managed by the Argo CD application old-root"
    assert warns[0]["fix"] == 'take d out of the repo the other application syncs (docs/CLUSTERS.md, "Adopt a running application")'


def test_ac_227_7_both_the_state_and_a_second_manager_can_apply_to_one_extra(world):  # AC-227.7
    repo, kube = world
    kube()
    warns = [r["detail"] for r in by_name(found(repo), "extra e (local)") if r["status"] == "warn"]
    assert sorted(warns) == ["OutOfSync, Progressing", "also managed by the Argo CD application old-root, other-root"]


def test_ac_227_7_the_extras_root_and_unrelated_applications_are_not_second_managers(world):  # AC-227.7
    repo, kube = world
    kube()
    rows = found(repo)
    assert [r["status"] for r in by_name(rows, "extra a (local)")] == ["ok"], "platform-extras lists a, third-root lists another name"


def test_ac_227_7_a_cluster_with_an_empty_extras_root_shows_none(world):  # AC-227.7
    repo, kube = world
    kube()
    rows = by_name(found(repo), "extras (home)")
    assert [(r["status"], r["detail"]) for r in rows] == [("ok", "none")]
    assert not [r for r in extras_rows(found(repo), HOME) if r["name"].startswith("extra ")]


def test_ac_227_7_one_applications_list_is_read_per_cluster(world):  # AC-227.7
    repo, kube = world
    log = kube()
    found(repo)
    calls = [ln for ln in log.read_text().splitlines() if "get applications -o json" in ln]
    assert [c for c in calls if f"--context {LOCAL_CTX} -n argocd get applications -o json" in c] and len(calls) == 2, calls
    assert sorted(c.split("--context ")[1].split()[0] for c in calls) == sorted([LOCAL_CTX, HOME_CTX])


def test_ac_227_7_an_unreachable_cluster_stays_one_warning_with_no_extras_rows(world, tmp_path, monkeypatch):  # AC-227.7
    repo, kube = world
    user_settings(tmp_path, monkeypatch, f"kube_contexts: {{local: {LOCAL_CTX}, home: dead-ctx}}\n")
    kube(reachable=(LOCAL_CTX,))
    rows = found(repo)
    assert len(by_name(rows, "cluster home")) == 1 and by_name(rows, "cluster home")[0]["status"] == "warn"
    assert by_name(rows, "extra a (local)"), "the reachable cluster's extras are still listed"
    assert not extras_rows(rows, HOME)


def test_ac_227_7_the_context_passed_on_the_command_line_is_used(world, tmp_path, monkeypatch):  # AC-227.7
    repo, kube = world
    user_settings(tmp_path, monkeypatch, None)
    kube()
    rows = found(repo, {LOCAL: LOCAL_CTX, HOME: HOME_CTX})
    assert [r["status"] for r in by_name(rows, "extra a (local)")] == ["ok"]


# ---------------- a repo without clusters ----------------

@pytest.fixture()
def one_repo(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path / "w")
    stubs(tmp_path, monkeypatch)
    put(repo, "cluster.yaml", one())
    extra(repo, None, "a.yaml", app("a"))
    extra(repo, None, "b.yaml", app("b"))
    soft(ok_render, repo)
    soft(git_repo, repo, tmp_path)
    user_settings(tmp_path, monkeypatch, None)
    return repo


def test_ac_227_7_a_repo_without_clusters_lists_the_extras_in_the_current_context(one_repo, tmp_path, monkeypatch):  # AC-227.7
    kube_stub_227(tmp_path, monkeypatch, reachable=(CURRENT,), state={CURRENT: state([live("a"), live("b", "OutOfSync", "Healthy")])})
    rows = found(one_repo)
    assert [(r["status"], r["detail"]) for r in by_name(rows, f"extra a ({NAME})")] == [("ok", "Synced, Healthy")]
    b = by_name(rows, f"extra b ({NAME})")
    assert len(b) == 1 and b[0]["status"] == "warn" and b[0]["detail"] == "OutOfSync, Healthy"
    assert b[0]["fix"] == f"kubectl --context {CURRENT} -n argocd get application b -o yaml"


def test_ac_227_7_a_repo_without_clusters_warns_once_when_the_applications_cannot_be_read(one_repo, tmp_path, monkeypatch):  # AC-227.7
    kube_stub_227(tmp_path, monkeypatch, reachable=(), state={})
    rows = found(one_repo)
    unread = by_name(rows, f"extras ({NAME})")
    assert len(unread) == 1 and unread[0]["status"] == "warn"
    assert unread[0]["detail"] == f"cannot read the Argo CD applications in the context {CURRENT}"
    assert not [r for r in rows if r["name"].startswith("extra ")]


def test_ac_227_7_a_repo_that_never_had_extras_gets_no_extras_rows(shared_renders, tmp_path, monkeypatch):  # AC-227.7
    repo = cluster_repo(shared_renders, tmp_path / "w")
    stubs(tmp_path, monkeypatch)
    put(repo, "cluster.yaml", one())
    extra(repo, None, "a.yaml", app("a"))
    ok_render(repo)
    assert (repo / "rendered" / "operators" / "platform-extras.yaml").is_file(), "the extras root was rendered"
    (repo / "extras" / "a.yaml").unlink()
    (repo / "extras").rmdir()
    for p in (repo / "rendered" / "extras").glob("*"):
        p.unlink()
    (repo / "rendered" / "extras").rmdir()
    (repo / "rendered" / "operators" / "platform-extras.yaml").unlink()
    soft(git_repo, repo, tmp_path)
    user_settings(tmp_path, monkeypatch, None)
    kube_stub_227(tmp_path, monkeypatch, reachable=(CURRENT,), state={CURRENT: state([live("a")])})
    assert not [r for r in found(repo) if r["name"].startswith(("extra ", "extras ("))]
