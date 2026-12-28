"""Spec 245 acceptance tests: the guide page for the roadmap (AC-245.8) is a file-existence, link and content check."""
import importlib.util
import re

from changelog_support import changelog_entry
from system_fixtures import ROOT

GUIDE = ROOT / "docs" / "planning-with-a-roadmap.md"
FORMAT = ROOT / "plugins" / "svc" / "skills" / "spec-format" / "references" / "spec.md"


def guide_text():
    assert GUIDE.is_file(), "docs/planning-with-a-roadmap.md does not exist"
    return GUIDE.read_text()


def _check_docs():
    spec = importlib.util.spec_from_file_location("check_docs", ROOT / "scripts" / "check-docs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_guide_page_exists_and_is_linked_from_the_dispatcher_guide_ac_245_8():  # AC-245.8
    assert GUIDE.is_file()
    dispatch = (ROOT / "docs" / "dispatch.md").read_text()
    assert re.search(r"\]\((\./)?planning-with-a-roadmap\.md(#[^)]*)?\)", dispatch), "docs/dispatch.md does not link the guide"


def test_the_guide_passes_the_docs_check_ac_245_8():  # AC-245.8
    guide_text()
    check_docs = _check_docs()
    cmds = check_docs.commands()
    plugins, recipes = check_docs.live_plugins(cmds), check_docs.recipes()
    assert check_docs.check_page(GUIDE, cmds, plugins, recipes) == []
    assert GUIDE in check_docs.pages([], plugins)


def test_the_guide_covers_the_file_format_ac_245_8():  # AC-245.8
    text = guide_text()
    for want in ("docs/roadmap.md", "## Now", "## Next", "## Later", "## Done", "- **<item-id>**: <goal>", "Open:", "kebab-case"):
        assert want in text, want


def test_the_guide_says_where_a_roadmap_lives_ac_245_8():  # AC-245.8
    text = guide_text().lower()
    assert "gitops" in text and "library" in text and "platform" in text


def test_the_guide_says_who_changes_the_roadmap_ac_245_8():  # AC-245.8
    text = guide_text().lower()
    assert "pull request" in text and "agent" in text and "generat" in text


def test_the_guide_covers_the_field_the_view_and_the_order_ac_245_8():  # AC-245.8
    text = guide_text()
    assert "roadmap:" in text and "cplat spec new" in text and "--roadmap" in text
    assert "cplat roadmap" in text and "cplat next" in text
    assert "[label:p0, label:bug, roadmap, label:p1, spec-order, oldest]" in text
    assert "all specs released: move the line to ## Done" in text


def test_the_guide_teaches_slicing_with_the_entry_point_last_ac_245_8():  # AC-245.8
    text = guide_text().lower()
    text = " ".join(text.split())
    assert "slice" in text and "entry point" in text
    assert "ship alone" in text, "each spec of a slice ships alone"
    assert "entry point last" in text, "the visible entry point is the last spec"
    assert "leave at any time" in text, "a release can leave at any time"
    assert "no flag" in text, "no flag is needed to hide half-done work"


def test_the_spec_format_reference_lists_roadmap_among_the_optional_fields_ac_245_8():  # AC-245.8
    lines = FORMAT.read_text().splitlines()
    found = [ln for ln in lines[4:20] if ln.startswith("roadmap:")]
    assert found and "optional" in found[0], "no `roadmap:` line in the front-matter block of the spec format"


def test_no_template_creates_the_roadmap_file_ac_245_8():  # AC-245.8
    assert GUIDE.is_file(), "the guide exists, and it is the only roadmap page: no template seeds docs/roadmap.md"
    assert [p for p in (ROOT / "templates").rglob("*") if p.name.startswith("roadmap")] == []
    for shape in (ROOT / "templates").iterdir():
        text = " ".join(p.read_text() for p in shape.glob("copier.yml"))
        assert "docs/roadmap.md" not in text


def test_the_change_has_a_changelog_entry_ac_245_8():  # AC-245.8
    assert changelog_entry(re.compile(r"cplat roadmap")), "no changelog fragment or entry names `cplat roadmap`"
