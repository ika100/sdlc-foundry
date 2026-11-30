"""Spec 227 acceptance tests, delivery (AC-227.8): the cluster guide's section on extras, the changed `lgtm` sentence, the ADR, the
changelog entry and the plugin version. Also the steps of adopting a running application in the guide's order (AC-227.4).

Contract: design.md ("ADR") and the plan's task t4. The tests follow test_201_delivery.py."""
import json
import re

from support_201 import ROOT

DOCS = ROOT / "docs"
SLUG = "cluster-repo-extras-and-the-rendered-tree"
FINALIZER = "resources-finalizer.argocd.argoproj.io"


def read(path) -> str:
    assert path.exists(), f"{path.relative_to(ROOT)} exists"
    return path.read_text()


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def section(text: str, title: str) -> str:
    """The text under the heading `title` up to the next heading of the same or a higher level."""
    m = re.search(rf"^(#+) {re.escape(title)}\s*$", text, re.M)
    assert m, f"docs/CLUSTERS.md has a heading '{title}'"
    level = len(m.group(1))
    rest = text[m.end():]
    end = re.search(rf"^#{{1,{level}}} ", rest, re.M)
    return rest[:end.start()] if end else rest


def guide() -> str:
    return read(DOCS / "CLUSTERS.md")


def extras() -> str:
    return section(guide(), "Extras")


def test_ac_227_8_the_guide_has_a_section_on_extras_that_says_where_they_live(): # AC-227.8
    low = flat(extras()).lower()
    for needle in ("clusters/<name>/extras/", "`extras/`", "rendered/", "subfolder"):
        assert needle in low, needle


def test_ac_227_8_the_guide_says_what_fails_the_render():  # AC-227.8
    low = flat(extras()).lower()
    for needle in ("not valid yaml", "finalizer", "externalsecret", "stringdata", "namespace", "duplicate", "platform-extras", "devbox run check"):
        assert needle in low, needle
    assert "any source" in low and "project" in low, "A9 and A10: sources and projects"
    assert "retry" in low, "give extras a syncPolicy.retry"
    assert "property_operators: install" in flat(extras()), "an LGTM extra beside a system's own LGTM needs other names and namespaces"


def test_ac_227_8_the_guide_gives_the_adoption_steps_in_order():  # AC-227.8
    sub = flat(section(guide(), "Adopt a running application"))
    assert FINALIZER in sub and "Prune=false" in sub
    assert "old owner" in sub.lower()
    take_out = re.search(r"(take|taking) it out of the old owner|out of the old owner'?s? repo", sub, re.I)
    assert take_out, "the step of taking the document out of the old owner's repo"
    order = [sub.index(FINALIZER), sub.index("Prune=false"), take_out.start(), sub.index("devbox run render"), sub.index("/platform:doctor")]
    assert order == sorted(order), "the finalizer goes first, then the old owner lets go, then the cluster's extras, then the check"
    assert sub.count("Prune=false") >= 2, "added in the old owner's repo, absent from the document that goes into extras"
    assert "kubectl" in sub and "Synced" in sub and "Healthy" in sub
    assert re.search(r"cascade|delete", sub, re.I), "it says why this order rules out a delete cascade"

def test_ac_227_8_the_guide_says_removing_an_extra_deletes_nothing_and_how_to_delete_what_stays():  # AC-227.8
    sub = flat(section(guide(), "Remove an extra"))
    assert "UNMANAGED:" in sub and "kubectl delete" in sub
    assert re.search(r"deletes? (only )?the `?Application`?( object)?", sub, re.I) or "deletes nothing" in sub.lower()


def test_ac_227_8_the_guide_says_promotion_does_not_carry_extras():  # AC-227.8
    low = flat(extras()).lower()
    assert "/cluster:promote" in low and re.search(r"(does not|never) (carry|copy|touch|change)", low), low
    assert "first cluster" in low and ("separate pr" in low or "its own pr" in low), "an extra is upgraded on the first cluster first, then by hand"


def test_ac_227_8_the_guide_describes_the_move_to_rendered_and_the_bootstrap_step():  # AC-227.8
    text = flat(guide())
    assert re.search(r"`cluster/` to `rendered/`|`cluster/`.{0,40}`rendered/`", text), "the move is described"
    assert "devbox run bootstrap" in section(guide(), "Extras") or "devbox run bootstrap" in text
    assert "once" in text.lower() and "rendered/<name>/" in text
    assert "one tree per cluster under `rendered/<name>/`" in text and "`rendered/systems/<system>.yaml`" in text, "the guide names the new paths"


def test_ac_227_8_the_lgtm_sentence_says_a_platform_operator():  # AC-227.8
    text = flat(guide())
    assert "never installs `lgtm` as a platform operator" in text
    assert not re.search(r"never installs (it|`lgtm`)(?! as a platform operator)", text)


def test_ac_227_8_an_adr_records_extras_per_cluster_the_rendered_tree_and_the_bootstrap_step():  # AC-227.8
    adr = next(iter((DOCS / "adr").glob(f"*-{SLUG}.md")), None)
    assert adr is not None, f"an ADR named *-{SLUG}.md exists"
    text = flat(adr.read_text())
    for needle in ("ADR-060", "ADR-114", "extras", "per cluster", "platform-extras", "promotion", "rendered/", "devbox run bootstrap"):
        assert needle in text, needle
    assert re.search(r"promotion (leaves|does not)", text, re.I)
    index = read(DOCS / "adr" / "README.md")
    assert adr.name in index


def test_ac_227_8_the_change_is_listed_in_a_minor_changelog_section_not_marked_breaking():  # AC-227.8
    fragment = DOCS / "changelog.d" / "227-cluster-extras.added.md"
    if fragment.exists():
        text = fragment.read_text()
        assert "227" in text and not re.search(r"\bBREAKING\b", text), "no BREAKING marker"
        assert "**Action:**" in text and "devbox run bootstrap" in text and "rendered/" in text
        assert "1.7.0" in text, "the cluster plugin version is named"
        return
    changelog = read(DOCS / "CHANGELOG.md")
    hits = [m for m in re.finditer(r"^## \[(\d+)\.(\d+)\.(\d+)\][^\n]*\n(.*?)(?=^## \[)", changelog, re.M | re.S) if "spec 227" in m.group(4)]
    assert hits, "released: a version section of CHANGELOG.md lists spec 227"
    assert hits[0].group(3) == "0" and not re.search(r"\bBREAKING\b", hits[0].group(0)), "a minor section, not marked BREAKING"


def test_ac_227_8_the_cluster_plugin_is_versioned_in_its_manifest_and_the_marketplace():  # AC-227.8
    manifest = json.loads(read(ROOT / "plugins" / "cluster" / ".claude-plugin" / "plugin.json"))
    market = json.loads(read(ROOT / ".claude-plugin" / "marketplace.json"))
    listed = next(p for p in market["plugins"] if p["name"] == "cluster")
    assert tuple(int(x) for x in manifest["version"].split(".")) >= (1, 7, 0), "the cluster plugin gets a minor bump: 1.6.0 -> 1.7.0"
    assert listed["version"] == manifest["version"]


def test_ac_227_8_the_plugin_readme_and_the_template_texts_name_extras_and_the_rendered_tree():  # AC-227.8
    readme = flat(read(ROOT / "plugins" / "cluster" / "README.md"))
    assert "extras" in readme.lower() and "CLUSTERS.md" in readme
    tpl = ROOT / "templates" / "cluster-gitops"
    for name in ("CLAUDE.md.jinja", "README.md.jinja"):
        text = flat(read(tpl / name))
        assert "rendered/" in text and "extras" in text, name
    assert "rendered/" in read(tpl / "cluster.yaml.jinja")
