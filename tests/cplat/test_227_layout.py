"""Spec 227 acceptance tests, the renderer and the extras directories: one tree per listed cluster (AC-227.1) and the Application
documents carried into each cluster's tree beside the `platform-extras` root (AC-227.2).

Contract: design.md, "Layout" and "render.py functions". The cluster repo is a shared Copier render of templates/cluster-gitops
(cluster_fixtures); `scripts/render.py` runs as a script, like `devbox run render`."""
import json
import subprocess
import sys

import pytest

from cluster_fixtures import cluster_repo, render
from support_201 import SERVER, multi, setup, todo
from support_227 import (HOME, LOCAL, app, extra, load, lines, ok_render, one, pin_later, put, root_doc, rtree, snap, whole)

OPS = ["cloudnative-pg", "external-secrets"]


@pytest.fixture()
def repo(shared_renders, tmp_path):
    return cluster_repo(shared_renders, tmp_path)


# ---------------- AC-227.1: one rendered tree per listed cluster ----------------

def test_ac_227_1_each_listed_cluster_gets_its_own_tree_under_rendered(repo):  # AC-227.1
    setup(repo, multi(operators=OPS))
    ok_render(repo)
    want = {"operators-root.yaml", "systems-root.yaml", "kustomization.yaml", "operators/cloudnative-pg.yaml",
            "operators/external-secrets.yaml", "operators/secret-store.yaml", "systems/.gitkeep"}
    for c in (LOCAL, HOME):
        assert set(rtree(repo, c)) == want, c
    assert not (repo / "rendered" / "operators-root.yaml").exists(), "no tree outside the cluster directories"


def test_ac_227_1_every_setting_defined_once_appears_the_same_in_each_tree(repo):  # AC-227.1
    setup(repo, multi(operators=OPS, secretStore={"name": "shared-store", "provider": {"fake": {"data": []}}}))
    ok_render(repo)
    a, b = rtree(repo, LOCAL), rtree(repo, HOME)
    assert a and set(a) == set(b)
    for name in ("operators/cloudnative-pg.yaml", "operators/external-secrets.yaml", "operators/secret-store.yaml"):
        assert a[name] == b[name], name
    assert a["operators-root.yaml"] == b["operators-root.yaml"].replace("rendered/home/", "rendered/local/")
    assert load(repo, "rendered/home/operators-root.yaml")["spec"]["source"]["path"] == "rendered/home/operators"


def test_ac_227_1_a_repo_without_clusters_writes_one_tree_at_rendered(repo):  # AC-227.1
    ok_render(repo, one(operators=OPS))
    assert {"operators-root.yaml", "systems-root.yaml", "kustomization.yaml", "operators/cloudnative-pg.yaml", "systems/.gitkeep"} <= set(rtree(repo))
    assert load(repo, "rendered/operators-root.yaml")["spec"]["source"]["path"] == "rendered/operators"
    assert load(repo, "rendered/systems-root.yaml")["spec"]["source"]["path"] == "rendered/systems"


def good_then_fails(repo, bad, message, exceptions=None, listed=None):
    """A valid render first (it writes rendered/<c>/), then the bad input: one `ERROR: cluster.yaml: ...` line, exit 1, nothing written."""
    setup(repo, multi())
    ok_render(repo)
    assert rtree(repo, LOCAL), "the valid render wrote rendered/local/"
    setup(repo, bad, exceptions, listed)
    before = whole(repo)
    p = render(repo, None)
    assert p.returncode == 1, p.stdout + p.stderr
    assert lines(p.stderr) == [f"ERROR: cluster.yaml: {message}"], p.stderr
    assert whole(repo) == before, "a failed render must not write files"


UNKNOWN = "cluster, owner, server, org, operators, secretStore, gateway, pullSecret, clusters, systems"


@pytest.mark.parametrize("override, message", [
    ({"bogus": 1}, f"unknown key 'bogus' (allowed: {UNKNOWN})"),
    ({"clusters": [LOCAL, 3]}, "clusters must be a list of cluster names"),
    ({"clusters": ["Bad_Name", HOME]}, "clusters: 'Bad_Name' must be a lowercase DNS label of at most 40 characters"),
    ({"clusters": [LOCAL, "x" * 41]}, f"clusters: '{'x' * 41}' must be a lowercase DNS label of at most 40 characters"),
    ({"clusters": [LOCAL, LOCAL]}, "clusters: 'local' is listed twice"),
    ({"server": 3}, "server must be an http(s) URL"),
    ({"owner": ""}, "owner is required: a non-empty string"),
])
def test_ac_227_1_a_bad_cluster_yaml_fails_with_one_line_naming_it(repo, override, message):  # AC-227.1
    good_then_fails(repo, {**multi(), **override}, message)


def test_ac_227_1_a_missing_required_key_fails_with_one_line(repo):  # AC-227.1
    doc = multi()
    del doc["cluster"]
    good_then_fails(repo, doc, "cluster is required")


def test_ac_227_1_a_listed_cluster_without_its_directory_fails_with_one_line(repo):  # AC-227.1
    good_then_fails(repo, multi(), "clusters: 'home' has no clusters/home/cluster.yaml (create it; empty when the cluster has no exceptions)",
                    listed=[LOCAL])


def test_ac_227_1_a_cluster_directory_that_is_not_listed_fails_with_one_line(repo):  # AC-227.1
    setup(repo, multi())
    ok_render(repo)
    assert rtree(repo, LOCAL)
    (repo / "clusters" / "edge").mkdir()
    (repo / "clusters" / "edge" / "cluster.yaml").write_text("")
    before = whole(repo)
    p = render(repo, None)
    assert p.returncode == 1 and whole(repo) == before
    assert len(lines(p.stderr)) == 1 and "clusters/edge/ belongs to no cluster in clusters (listed: local, home)" in p.stderr, p.stderr


@pytest.mark.parametrize("cluster", [LOCAL, None], ids=["clusters", "one-cluster"])
def test_ac_227_1_render_never_writes_changes_or_deletes_a_file_in_an_extras_directory(repo, cluster):  # AC-227.1
    if cluster:
        setup(repo, multi(operators=OPS))
    else:
        put(repo, "cluster.yaml", one(operators=OPS))
    d = "clusters/local/extras" if cluster else "extras"
    extra(repo, cluster, "runner.yaml", app("runner"))
    put(repo, f"{d}/values/runner.yaml", "replicas: 2   # a hand-written comment\n")
    put(repo, f"{d}/values/notes.txt", "keep me\n")
    cfg = snap(repo, "cluster.yaml", "clusters")
    before = snap(repo, d)
    assert len(before) == 3
    ok_render(repo)
    assert (repo / "rendered").is_dir(), "rendered/ was written"
    assert snap(repo, d) == before, "every file of the extras directory is as the person left it"
    assert snap(repo, "cluster.yaml", "clusters") == cfg
    ok_render(repo)
    assert snap(repo, d) == before


@pytest.mark.parametrize("cluster", [LOCAL, None], ids=["clusters", "one-cluster"])
def test_ac_227_1_a_render_with_unchanged_input_changes_no_file(repo, cluster):  # AC-227.1
    if cluster:
        setup(repo, multi(operators=OPS, systems=todo()))
    else:
        put(repo, "cluster.yaml", one(operators=OPS))
    extra(repo, cluster, "runner.yaml", app("runner"))
    extra(repo, cluster, "lgtm.yaml", app("lgtm"))
    first = ok_render(repo)
    assert "rendered (" in first.stdout and (repo / tree_root(cluster) / "extras" / "runner.yaml").is_file()
    before = whole(repo)
    p = ok_render(repo)
    assert lines(p.stdout)[-1] == "rendered (0 file(s) changed)", p.stdout
    assert whole(repo) == before
    check = render(repo, None, "--check")
    assert check.returncode == 0 and "OK: up to date" in check.stdout, check.stdout + check.stderr


def tree_root(cluster):
    return "rendered/local" if cluster else "rendered"


# ---------------- AC-227.2: the extras in each cluster's tree ----------------

def test_ac_227_2_an_application_in_a_one_cluster_repo_is_carried_to_the_tree_with_the_extras_root(repo):  # AC-227.2
    put(repo, "cluster.yaml", one())
    text = extra(repo, None, "runner.yaml", app("runner"))
    ok_render(repo)
    t = rtree(repo)
    assert t["extras/runner.yaml"] == text, "carried byte for byte: same name, namespace and spec"
    assert load(repo, "rendered/operators/platform-extras.yaml") == root_doc("rendered")
    assert "operators/.gitkeep" not in t, "the extras root takes the place of operators/.gitkeep"
    res = load(repo, "rendered/kustomization.yaml")["resources"]
    assert res[:2] == ["operators-root.yaml", "systems-root.yaml"]
    assert res[-2:] == ["operators/platform-extras.yaml", "extras/runner.yaml"], res


def test_ac_227_2_the_kustomization_lists_the_extras_root_and_every_file_in_name_order(repo):  # AC-227.2
    put(repo, "cluster.yaml", one())
    for n in ("zeta", "alpha", "mid"):
        extra(repo, None, f"{n}.yml" if n == "mid" else f"{n}.yaml", app(n))
    ok_render(repo)
    res = load(repo, "rendered/kustomization.yaml")["resources"]
    assert res[res.index("operators/platform-extras.yaml"):] == ["operators/platform-extras.yaml", "extras/alpha.yaml", "extras/mid.yml",
                                                                  "extras/zeta.yaml"]


def test_ac_227_2_the_root_uses_the_clusters_own_server_and_tree(repo):  # AC-227.2
    setup(repo, multi())
    extra(repo, HOME, "runner.yaml", app("runner"))
    ok_render(repo)
    doc = load(repo, "rendered/home/operators/platform-extras.yaml")
    assert doc == root_doc("rendered/home", SERVER)
    assert doc["spec"]["syncPolicy"]["automated"] == {"prune": True, "selfHeal": True, "allowEmpty": True}
    assert "finalizers" not in doc["metadata"], "pruning an extra must never cascade"


def test_ac_227_2_each_cluster_of_a_repo_with_clusters_gets_only_its_own_extras(repo):  # AC-227.2
    setup(repo, multi())
    a = extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    b = extra(repo, HOME, "runner.yaml", app("runner"))
    extra(repo, HOME, "lgtm.yaml", app("lgtm", metadata={"labels": {"version": "old"}}))
    ok_render(repo)
    local, home = rtree(repo, LOCAL), rtree(repo, HOME)
    assert local["extras/lgtm.yaml"] == a and "extras/runner.yaml" not in local
    assert home["extras/runner.yaml"] == b and "version: old" in home["extras/lgtm.yaml"]
    assert load(repo, "rendered/local/operators/platform-extras.yaml") == root_doc("rendered/local")
    assert load(repo, "rendered/home/operators/platform-extras.yaml") == root_doc("rendered/home")


def test_ac_227_2_adding_an_extra_to_one_cluster_changes_no_other_cluster_tree(repo):  # AC-227.2
    setup(repo, multi())
    extra(repo, HOME, "runner.yaml", app("runner"))
    ok_render(repo)
    home = snap(repo, "rendered/home")
    assert home
    extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    ok_render(repo)
    assert "extras/lgtm.yaml" in rtree(repo, LOCAL)
    assert snap(repo, "rendered/home") == home


def test_ac_227_2_a_cluster_behind_the_first_still_gets_its_extras(repo):  # AC-227.2
    setup(repo, multi())
    pin_later(repo)
    a = extra(repo, HOME, "runner.yaml", app("runner"))
    extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    p = ok_render(repo)
    assert any(ln.startswith("BEHIND: cluster home") for ln in lines(p.stdout)), "home is rendered by its kept renderer"
    home = rtree(repo, HOME)
    assert home["operators-root.yaml"].startswith("# kept: rendered/home"), "the kept renderer drew the tree"
    assert home["extras/runner.yaml"] == a
    assert load(repo, "rendered/home/operators/platform-extras.yaml") == root_doc("rendered/home")
    res = load(repo, "rendered/home/kustomization.yaml")["resources"]
    assert res[-2:] == ["operators/platform-extras.yaml", "extras/runner.yaml"]
    assert "extras/lgtm.yaml" not in home


def test_ac_227_2_a_cluster_behind_the_first_renders_without_an_error_when_it_has_no_extras(repo):  # AC-227.2
    setup(repo, multi())
    pin_later(repo)
    extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    ok_render(repo)
    home = rtree(repo, HOME)
    assert "operators/platform-extras.yaml" not in home and not [k for k in home if k.startswith("extras/")]
    assert "extras/lgtm.yaml" in rtree(repo, LOCAL)


def test_ac_227_2_a_repo_without_extras_renders_as_before_apart_from_the_trees_name(repo):  # AC-227.2
    ok_render(repo, one(operators=OPS))
    t = rtree(repo)
    assert set(t) == {"operators-root.yaml", "systems-root.yaml", "kustomization.yaml", "operators/cloudnative-pg.yaml",
                      "operators/external-secrets.yaml", "operators/secret-store.yaml", "systems/.gitkeep"}, "no new file"
    assert load(repo, "rendered/kustomization.yaml")["resources"] == [
        "operators-root.yaml", "systems-root.yaml", "operators/cloudnative-pg.yaml", "operators/external-secrets.yaml",
        "operators/secret-store.yaml"]
    assert [k for k in whole(repo) if "platform-extras" in k or "/extras/" in k] == []
    # byte for byte as an earlier release wrote it, with the tree's name substituted (the tree path and the two roots' `path:`)
    # `--render-cluster` (version 1) is the earlier release's renderer of one tree and does not change
    spec = {"version": 1, "tree": "cluster", "repo_url": "https://github.com/acme/home", "server": SERVER, "operators": OPS, "store": None,
            "systems": []}
    p = subprocess.run([sys.executable, "scripts/render.py", "--render-cluster"], cwd=repo, input=json.dumps(spec), capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    legacy = {k.removeprefix("cluster/"): v for k, v in json.loads(p.stdout)["files"].items()}
    assert {k: v.replace("rendered/", "cluster/") for k, v in t.items()} == legacy, "nothing but the tree's name changed"
    assert t["operators-root.yaml"] != legacy["operators-root.yaml"], "the root's path: value is the one change"


def test_ac_227_2_a_repo_without_extras_gets_no_extras_root_and_prints_no_extras_line(repo):  # AC-227.2
    setup(repo, multi(operators=OPS, systems=todo()))
    p = ok_render(repo)
    assert rtree(repo, LOCAL), "rendered/local/ was written"
    assert not [k for k in whole(repo) if "platform-extras" in k]
    assert not [ln for ln in lines(p.stdout) if ln.startswith(("EXTRAS", "UNMANAGED"))]
