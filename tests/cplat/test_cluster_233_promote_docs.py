"""Spec 233 acceptance tests, external operators and promotion/update (AC-233.6) and the release's documents (AC-233.8).

Contract: docs/specs/233-.../design.md. The promotion and update harnesses are the ones of spec 227 (support_227): a cluster repo
(local, home) in git with a bare origin, kubectl answering per context, the smoke run replaced at its seam. The external declarations are
written after the world is built, then committed, so that a missing feature fails inside the test body."""
import json
import re

import yaml

from cluster_fixtures import git, script
from support_227 import HOME, LOCAL, ROOT, changed, pr_creates, promote, promote_world, run_update, snap, update_world

CPG, ES = "cloudnative-pg", "external-secrets"
STORE = {"name": "platform-secrets", "external": True}
BRANCH = "cluster/promote-home-5.1.0"
HOME_EXC = {"operators": {CPG: {"external": "0.29.1"}, ES: {"external": "2.12.0"}}, "secretStore": STORE}


def declare(repo, cluster, exceptions):
    """Write an exception file, render, and commit it on main."""
    path = repo / "clusters" / cluster / "cluster.yaml"
    path.write_text(yaml.safe_dump(exceptions, sort_keys=False))
    p = script(repo, "render.py")
    assert p.returncode == 0, p.stdout + p.stderr
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-s", "-m", "declare external operators")
    return path.read_bytes()


def home_tree(repo):
    top = repo / "rendered" / HOME
    return {p.relative_to(top).as_posix(): p.read_text() for p in sorted(top.rglob("*")) if p.is_file()}


# ---------------- AC-233.6: promotion ----------------

def test_ac_233_6_a_promotion_keeps_the_exception_file_and_the_promoted_tree_holds_no_external_resource(shared_renders, tmp_path, monkeypatch, capsys):  # AC-233.6
    repo, s, _ = promote_world(shared_renders, tmp_path, monkeypatch, later={HOME: "4.12.0"})
    declared = declare(repo, HOME, HOME_EXC)
    code, out, err = promote(repo, capsys, HOME, "--component-dir", f"api={tmp_path}")
    assert code == 0, out + err
    assert len(pr_creates(s)) == 1
    files = changed(repo, BRANCH)
    assert "clusters/home/cluster.yaml" not in files, "promotion writes only release.yaml and the tree"
    assert all(f == "clusters/home/release.yaml" or f.startswith(("rendered/home/", ".platform/releases/4.12.0/")) for f in files), files
    git(repo, "checkout", "-q", BRANCH)
    assert (repo / "clusters/home/cluster.yaml").read_bytes() == declared
    tree = home_tree(repo)
    assert "operators/cloudnative-pg.yaml" not in tree and "operators/external-secrets.yaml" not in tree and "operators/secret-store.yaml" not in tree
    assert yaml.safe_load(tree["external.yaml"]) == {"operators": {CPG: "0.29.1", ES: "2.12.0"}, "secretStore": "platform-secrets"}
    assert not [k for k, v in tree.items() if "operator-cloudnative-pg" in v or "ClusterSecretStore" in v]
    assert script(repo, "render.py", "--check").returncode == 0
    git(repo, "checkout", "-q", "main")


def test_ac_233_6_the_health_gate_counts_only_the_rendered_operators(shared_renders, tmp_path, monkeypatch, capsys):  # AC-233.6
    # local runs cloudnative-pg outside the repo, so no `operator-cloudnative-pg` application exists there
    repo, s, calls = promote_world(shared_renders, tmp_path, monkeypatch, later={HOME: "4.12.0"}, apps={})
    declare(repo, LOCAL, {"operators": {CPG: {"external": "0.29.1"}}})
    code, out, err = promote(repo, capsys, HOME, "--component-dir", f"api={tmp_path}")
    assert code == 0, out + err
    assert "NOT PROMOTED" not in out and len(pr_creates(s)) == 1


def test_ac_233_6_a_cluster_counts_as_promoted_when_only_its_external_declaration_differs(shared_renders, tmp_path, monkeypatch, capsys):  # AC-233.6
    repo, s, calls = promote_world(shared_renders, tmp_path, monkeypatch)
    declare(repo, HOME, {"operators": {CPG: {"external": "0.29.1"}}})
    assert not (repo / "rendered/home/operators/cloudnative-pg.yaml").exists() and (repo / "rendered/local/operators/cloudnative-pg.yaml").exists()
    code, out, err = promote(repo, capsys, HOME)
    assert code == 0, out + err
    assert "home already runs what local runs (platform 5.1.0); no pull request" in out
    assert pr_creates(s) == [] and calls == []


# ---------------- AC-233.6: /platform:update ----------------

def test_ac_233_6_a_platform_update_leaves_the_exception_file_and_the_cluster_without_external_resources(shared_renders, tmp_path, monkeypatch):  # AC-233.6
    repo = update_world(shared_renders, tmp_path, monkeypatch, legacy=False)
    declared = declare(repo, HOME, HOME_EXC)
    before_local = snap(repo, "clusters/local")
    run_update(repo)
    assert (repo / "clusters/home/cluster.yaml").read_bytes() == declared
    assert snap(repo, "clusters/local") == before_local
    tree = home_tree(repo)
    assert "operators/cloudnative-pg.yaml" not in tree and "operators/external-secrets.yaml" not in tree and "operators/secret-store.yaml" not in tree
    assert yaml.safe_load(tree["external.yaml"])["operators"] == {CPG: "0.29.1", ES: "2.12.0"}
    assert script(repo, "render.py", "--check").returncode == 0


# ---------------- AC-233.8: the release's documents ----------------

def section(text: str, needle: str) -> str:
    """The body of the `## ` section of the guide whose heading holds `needle`."""
    parts = re.split(r"(?m)^## ", text)
    for part in parts:
        if part.splitlines() and needle in part.splitlines()[0].lower():
            return part
    raise AssertionError(f"no '## ' section with {needle!r} in its heading")


def test_ac_233_8_the_cluster_guide_has_a_section_on_operators_and_stores_provided_outside_the_repo():  # AC-233.8
    guide = (ROOT / "docs" / "CLUSTERS.md").read_text()
    body = section(guide, "provided outside").lower()
    assert "external" in body and "secretstore" in body.replace(" ", "")
    assert re.search(r"external: \"?<?x\.y\.z|external: \"\d+\.\d+\.\d+\"", body), "shows how an operator is declared"
    assert "external: true" in body, "shows how the secret store is declared"
    assert "clusters/<" in body or "exception" in body, "says how a declaration is made per cluster"
    assert "patch" in body and ("minor" in body or "major" in body), "says what check does with the version"
    assert "bootstrap" in body and "promot" in body and ("never" in body or "does not" in body), "says bootstrap and promotion never touch them"
    assert "helmchart" in body and "helm uninstall" in body and "crd" in body, "says why deleting a k3s HelmChart removes the operator's CRDs"
    assert "data" in body or "volume" in body


def test_ac_233_8_the_cluster_yaml_the_template_ships_names_the_external_form():  # AC-233.8
    text = (ROOT / "templates" / "cluster-gitops" / "cluster.yaml.jinja").read_text()
    operators_comment = text.split("operators: [", 1)[0].rsplit("\n\n", 1)[-1]
    assert re.search(r"<op>: \{external: \"<x\.y\.z>\"\}|\{external: \"", operators_comment), operators_comment
    store_comment = text.split("secretStore:", 1)[0].rsplit("\n\n", 1)[-1]
    assert "external: true" in store_comment or text.count("external: true") >= 2, "the secretStore comment names external: true"
    assert text.count("external: true") >= 2, "both branches (a store is set, none is set) name it"


def test_ac_233_8_a_shipped_cluster_yaml_comment_names_the_external_form(shared_renders, tmp_path):  # AC-233.8
    from cluster_fixtures import cluster_repo
    repo = cluster_repo(shared_renders, tmp_path)
    text = (repo / "cluster.yaml").read_text()
    assert 'external: "' in text and "external: true" in text


def test_ac_233_8_a_changelog_fragment_lists_the_change_as_added_and_not_breaking():  # AC-233.8
    fragments = sorted((ROOT / "docs" / "changelog.d").glob("*.added.md"))
    mine = [f for f in fragments if re.search(r"external", f.read_text(), re.I) and re.search(r"operator", f.read_text(), re.I)
            and re.search(r"secret store|secretstore|outside", f.read_text(), re.I)]
    assert mine, "no .added.md fragment in docs/changelog.d describes operators provided outside the cluster repo"
    assert all("BREAKING" not in f.read_text() for f in mine)


def test_ac_233_8_the_cluster_plugin_is_versioned_in_its_manifest_and_the_marketplace():  # AC-233.8
    manifest = json.loads((ROOT / "plugins" / "cluster" / ".claude-plugin" / "plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    entry = next(p for p in market["plugins"] if p["name"] == "cluster")
    as_tuple = lambda v: tuple(int(x) for x in v.split("."))   # noqa: E731
    assert as_tuple(manifest["version"]) >= (1, 8, 0), "a minor bump over 1.7.0"
    assert entry["version"] == manifest["version"]
