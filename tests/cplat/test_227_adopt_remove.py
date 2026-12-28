"""Spec 227 acceptance tests, adopting and removing extras at the file level: a document adopted into extras is carried unchanged and
without a finalizer (AC-227.4; the cluster steps are a guide matter, checked by AC-227.8), and a removed extra prints one UNMANAGED
line and leaves the extras root in place (AC-227.5).

Contract: design.md, "The root is sticky", "Output lines (success)"."""
import shutil

import pytest
import yaml

from cluster_fixtures import cluster_repo
from support_201 import multi, setup
from support_227 import HOME, LOCAL, UNMANAGED, app, extra, lines, load, ok_render, one, put, root_doc, rtree, snap


@pytest.fixture()
def repo(shared_renders, tmp_path):
    return cluster_repo(shared_renders, tmp_path)


# ---------------- AC-227.4: an adopted document is carried unchanged ----------------

ADOPTED = """# adopted from the system repo's environments/lan
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: arc-controller
  namespace: argocd
  labels:
    app.kubernetes.io/part-of: runners
  annotations:
    note: "kept as it was"
spec:
  project: default
  source:
    repoURL: oci://ghcr.io/actions/actions-runner-controller-charts
    chart: gha-runner-scale-set-controller
    targetRevision: 0.9.3
  destination:
    server: https://kubernetes.default.svc
    namespace: arc-systems
  syncPolicy:
    automated: {prune: true, selfHeal: true}
    syncOptions: [CreateNamespace=true]
    retry: {limit: 5}
"""


@pytest.mark.parametrize("cluster", [None, HOME], ids=["one-cluster", "clusters"])
def test_ac_227_4_an_adopted_document_is_carried_byte_for_byte_with_its_name_namespace_and_spec(repo, cluster):  # AC-227.4
    if cluster:
        setup(repo, multi())
    else:
        put(repo, "cluster.yaml", one())
    extra(repo, cluster, "arc-controller.yaml", ADOPTED)
    ok_render(repo)
    carried = rtree(repo, cluster)["extras/arc-controller.yaml"]
    assert carried == ADOPTED, "comments, labels, annotations and the spec are not touched"
    doc = yaml.safe_load(carried)
    assert (doc["metadata"]["name"], doc["metadata"]["namespace"]) == ("arc-controller", "argocd")


def test_ac_227_4_the_carried_document_and_the_root_hold_no_finalizer(repo):  # AC-227.4
    put(repo, "cluster.yaml", one())
    extra(repo, None, "arc-controller.yaml", ADOPTED)
    ok_render(repo)
    t = rtree(repo)
    for name, text in t.items():
        for doc in yaml.safe_load_all(text):
            if isinstance(doc, dict) and doc.get("kind") == "Application":
                assert not (doc.get("metadata") or {}).get("finalizers"), name
    assert load(repo, "rendered/operators/platform-extras.yaml") == root_doc("rendered")


def test_ac_227_4_the_adopted_extra_has_no_prune_false_annotation_added_by_the_render(repo):  # AC-227.4
    put(repo, "cluster.yaml", one())
    extra(repo, None, "arc-controller.yaml", ADOPTED)
    ok_render(repo)
    carried = yaml.safe_load(rtree(repo)["extras/arc-controller.yaml"])
    assert "argocd.argoproj.io/sync-options" not in carried["metadata"]["annotations"]
    assert set(carried["metadata"]["annotations"]) == {"note"}


# ---------------- AC-227.5: removing an extra ----------------

def unmanaged(p) -> list[str]:
    return [ln for ln in lines(p.stdout) if ln.startswith("UNMANAGED:")]


def test_ac_227_5_removing_one_extra_prints_one_unmanaged_line_and_keeps_the_others(repo):  # AC-227.5
    put(repo, "cluster.yaml", one())
    extra(repo, None, "runner.yaml", app("runner"))
    keep = extra(repo, None, "lgtm.yaml", app("lgtm"))
    first = ok_render(repo)
    assert not unmanaged(first), "nothing was removed by the first render"
    assert "extras/runner.yaml" in rtree(repo)
    (repo / "extras" / "runner.yaml").unlink()
    p = ok_render(repo)
    assert unmanaged(p) == [UNMANAGED.format(c=HOME, a="runner")], p.stdout
    t = rtree(repo)
    assert "extras/runner.yaml" not in t and t["extras/lgtm.yaml"] == keep
    assert "extras/runner.yaml" not in load(repo, "rendered/kustomization.yaml")["resources"]
    assert lines(p.stdout)[-1].startswith("rendered ("), "the UNMANAGED line comes before the summary"


def test_ac_227_5_the_line_is_printed_only_by_the_render_that_removes_it(repo):  # AC-227.5
    put(repo, "cluster.yaml", one())
    extra(repo, None, "runner.yaml", app("runner"))
    ok_render(repo)
    (repo / "extras" / "runner.yaml").unlink()
    assert len(unmanaged(ok_render(repo))) == 1
    assert unmanaged(ok_render(repo)) == []


def test_ac_227_5_the_name_is_the_applications_name_not_the_files(repo):  # AC-227.5
    put(repo, "cluster.yaml", one())
    extra(repo, None, "01-controller.yaml", app("arc-controller"))
    extra(repo, None, "keep.yaml", app("keep"))
    ok_render(repo)
    (repo / "extras" / "01-controller.yaml").unlink()
    assert unmanaged(ok_render(repo)) == [UNMANAGED.format(c=HOME, a="arc-controller")]


def test_ac_227_5_one_line_for_each_removed_extra_of_a_file_with_several_applications(repo):  # AC-227.5
    put(repo, "cluster.yaml", one())
    extra(repo, None, "all.yaml", "---\n".join(yaml.safe_dump(app(n)) for n in ("b-two", "a-one")))
    extra(repo, None, "keep.yaml", app("keep"))
    ok_render(repo)
    (repo / "extras" / "all.yaml").unlink()
    assert unmanaged(ok_render(repo)) == [UNMANAGED.format(c=HOME, a="a-one"), UNMANAGED.format(c=HOME, a="b-two")]


def test_ac_227_5_the_last_extra_leaves_the_root_and_an_empty_extras_directory(repo):  # AC-227.5
    put(repo, "cluster.yaml", one())
    extra(repo, None, "runner.yaml", app("runner"))
    ok_render(repo)
    shutil.rmtree(repo / "extras")    # git drops an emptied directory
    p = ok_render(repo)
    assert unmanaged(p) == [UNMANAGED.format(c=HOME, a="runner")]
    t = rtree(repo)
    assert t["extras/.gitkeep"] == "", "an empty directory the root can sync, so it prunes the last Application"
    assert "extras/runner.yaml" not in t
    assert load(repo, "rendered/operators/platform-extras.yaml") == root_doc("rendered"), "the root is not pruned: its children would stay unmanaged"
    res = load(repo, "rendered/kustomization.yaml")["resources"]
    assert "operators/platform-extras.yaml" in res and not [r for r in res if r.startswith("extras/")], res
    assert "operators/.gitkeep" not in t
    again = ok_render(repo)
    assert lines(again.stdout)[-1] == "rendered (0 file(s) changed)" and unmanaged(again) == []


def test_ac_227_5_an_extras_directory_with_only_a_gitkeep_keeps_the_root(repo):  # AC-227.5
    put(repo, "cluster.yaml", one())
    put(repo, "extras/.gitkeep", "")
    ok_render(repo)
    t = rtree(repo)
    assert "operators/platform-extras.yaml" in t and t["extras/.gitkeep"] == ""
    assert "extras/.gitkeep" not in load(repo, "rendered/kustomization.yaml")["resources"]


def test_ac_227_5_a_repo_that_never_had_extras_gets_no_root_and_no_gitkeep(repo):  # AC-227.5
    put(repo, "cluster.yaml", one())
    ok_render(repo)
    assert rtree(repo), "rendered/ was written"
    assert "operators/platform-extras.yaml" not in rtree(repo) and "extras/.gitkeep" not in rtree(repo)


def test_ac_227_5_removing_an_extra_of_one_cluster_changes_no_other_cluster(repo):  # AC-227.5
    setup(repo, multi())
    extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    extra(repo, HOME, "runner.yaml", app("runner"))
    ok_render(repo)
    home = snap(repo, "rendered/home")
    assert home
    (repo / "clusters/local/extras/lgtm.yaml").unlink()
    p = ok_render(repo)
    assert unmanaged(p) == [UNMANAGED.format(c=LOCAL, a="lgtm")]
    assert snap(repo, "rendered/home") == home


def test_ac_227_5_unmanaged_lines_follow_the_cluster_order_then_the_name(repo):  # AC-227.5
    setup(repo, multi())
    for c in (HOME, LOCAL):
        extra(repo, c, "z.yaml", app("zed"))
        extra(repo, c, "a.yaml", app("alpha"))
    ok_render(repo)
    for c in (HOME, LOCAL):
        for f in ("z.yaml", "a.yaml"):
            (repo / "clusters" / c / "extras" / f).unlink()
    assert unmanaged(ok_render(repo)) == [UNMANAGED.format(c=c, a=a) for c in (LOCAL, HOME) for a in ("alpha", "zed")]


def test_ac_227_5_a_cluster_that_is_no_longer_listed_gives_no_unmanaged_line(repo):  # AC-227.5
    setup(repo, multi(clusters=(LOCAL, HOME, "edge")))
    extra(repo, "edge", "runner.yaml", app("runner"))
    ok_render(repo)
    assert "extras/runner.yaml" in rtree(repo, "edge")
    shutil.rmtree(repo / "clusters" / "edge")
    setup(repo, multi())
    p = ok_render(repo)
    assert unmanaged(p) == [], "the cluster is gone from the repo; its Argo CD is not told to prune anything"
