"""Spec 228 acceptance tests, the documents: the external-components guide with the ordered CRD steps (AC-228.7, guide structure only: the
live-cluster half, that no CRD and no custom resource is deleted, is checked by hand on a cluster), the system.yaml reference, the
gitops-app guide for agents, ADR-029 and the changelog fragment (AC-228.8), and what a namespace move leaves behind (AC-228.9).

The steps and command names are the interface a person follows, so the order is pinned by the command each step runs; the prose
around them is not."""
import re
from pathlib import Path

from changelog_support import changelog_entry

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs" / "EXTERNAL-COMPONENTS.md"
RENDER = ROOT / "templates" / "gitops-app" / "scripts" / "render.py"
AGENT_GUIDE = ROOT / "templates" / "gitops-app" / "CLAUDE.md.jinja"
ADR = ROOT / "docs" / "adr" / "029-external-services.md"
CLUSTERS = ROOT / "docs" / "CLUSTERS.md"


def text(path: Path) -> str:
    assert path.is_file(), f"missing {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def position(doc: str, pattern: str, start: int = 0) -> int:
    m = re.search(pattern, doc[start:], re.S)
    assert m, f"the guide has no step matching {pattern!r} after position {start}"
    return start + m.start()


# ---------------- AC-228.7: the steps of the guide, in order ----------------

def test_the_guide_gives_the_crd_steps_in_their_order():  # AC-228.7
    doc = text(GUIDE)
    # interface: a person types these commands and keys, so the steps are pinned by them
    annotate = position(doc, r"kubectl annotate crd\b.*?argocd\.argoproj\.io/sync-options=Prune=false")
    turn_on = position(doc, r"skipCrds", annotate)
    take_over = position(doc, r"tracking-id-", turn_on)
    assert annotate < turn_on < take_over
    # the last step checks the Application and that the CRDs are unchanged; `position` finds each only after the take-over step
    position(doc, r"Synced\s+Healthy|Synced/Healthy", take_over)
    position(doc, r"kubectl get crd", take_over)


def test_the_guide_keeps_the_crds_in_the_first_environment_of_the_cluster():  # AC-228.7
    doc = text(GUIDE).lower()
    assert "promotion order" in doc  # interface: the rule names the order the guide must state
    assert "first environment" in doc and "crd" in doc


# ---------------- AC-228.8: the reference, the agent guide, ADR-029, the changelog ----------------

def test_the_system_file_format_comment_documents_both_keys_with_the_example():  # AC-228.8
    doc = text(RENDER).split('"""')[1]
    for needle in ("envNamespace", "skipCrds", "ai-ops-dev", "ai-ops-staging"):
        assert needle in doc, f"the format comment of render.py does not mention {needle}"
    assert_two_clusters_example(doc)


def assert_two_clusters_example(doc: str) -> None:
    """The example of dev and staging on one cluster (local) and prod on another (home)."""
    assert re.search(r"cluster:\s*local", doc) and re.search(r"cluster:\s*home", doc), "no example with the clusters local and home"


def test_the_agent_guide_names_both_keys_and_links_the_guide():  # AC-228.8
    doc = text(AGENT_GUIDE)
    assert "envNamespace" in doc and "skipCrds" in doc
    assert "EXTERNAL-COMPONENTS.md" in doc
    assert_two_clusters_example(doc)


def test_the_guide_has_the_example_of_two_environments_on_one_cluster_and_prod_on_another():  # AC-228.8
    doc = text(GUIDE)
    for needle in ("envNamespace", "skipCrds", "ai-ops-dev", "ai-ops-staging", "environments", "cluster"):
        assert needle in doc, f"the guide does not mention {needle}"
    assert re.search(r"cluster:\s*local", doc) and re.search(r"cluster:\s*home", doc)


def test_the_guide_says_a_namespace_change_is_not_a_data_move():  # AC-228.8
    doc = text(GUIDE).lower()
    assert "not a data move" in doc  # interface: the sentence the spec asks the guide to say


def test_the_guide_is_linked_where_environments_share_a_cluster():  # AC-228.8
    assert "EXTERNAL-COMPONENTS.md" in text(CLUSTERS)


def test_adr_029_records_the_per_environment_namespace_in_an_amendment():  # AC-228.8
    doc = text(ADR)
    assert "228" in doc and "envNamespace" in doc and "skipCrds" in doc


def test_the_changelog_lists_a_minor_entry_that_is_not_breaking():  # AC-228.8
    entries = changelog_entry("skipCrds", fragment="228-*.added.md")
    assert entries, "no changelog fragment 228-*.added.md (or released entry) mentions skipCrds"
    assert all("BREAKING" not in e for e in entries)
    assert any("envNamespace" in e and "**Action:**" in e for e in entries)


# ---------------- AC-228.9: what a namespace move leaves behind ----------------

def test_the_guide_says_what_a_move_leaves_and_how_to_release_the_kustomize_copy():  # AC-228.9
    doc = text(GUIDE)
    assert "UNMANAGED" in doc
    assert "retained-" in doc  # interface: the directory name a person deletes
    assert "by hand" in doc
