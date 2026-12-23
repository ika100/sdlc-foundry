"""Unit tests of the docs navigation rule and the identity counting (spec 260, AC-260.2, AC-260.15).

They drive `scripts/docnav.py` and `scripts/docidentity.py` on small strings and fixture folders, so the slug
derivation, the `autogenerate` membership, the redirect exception and the counting need no built site.
"""
import json
import sys

import pytest

from system_fixtures import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import docidentity  # noqa: E402
import docnav  # noqa: E402

CONFIG = """export default { integrations: [starlight({ title: 'x', sidebar: [
  // a comment with a [bracket and a { brace
  { label: 'A', items: [{ slug: 'a' }, { label: 'Sub', items: [{ slug: 'deep' }] }] },
  { label: 'B', items: [{ autogenerate: { directory: 'auto' } }, { label: 'Home', link: '/' }] },
] })] };
"""


@pytest.mark.parametrize("rel,front,slug", [
    ("index.mdx", "", ""),
    ("problem.md", "", "problem"),
    ("concepts/index.md", "", "concepts"),
    ("scenarios/ship-a-product.md", "slug: scenarios/ship-a-system\n", "scenarios/ship-a-system"),
    ("c.md", "slug: 'cc'\n", "cc"),
])
def test_slug_comes_from_the_front_matter_or_the_path(rel, front, slug):
    text = f"---\ntitle: T\n{front}---\nbody\n" if front else "body\n"
    assert docnav.page_slug(rel, text) == slug


def test_groups_are_the_top_level_objects_and_nested_slugs_belong_to_them():
    parsed = [docnav.membership(g) for g in docnav.groups(CONFIG)]
    assert len(parsed) == 2
    assert parsed[0] == ({"a", "deep"}, [])
    assert parsed[1] == (set(), ["auto"])


def test_autogenerate_covers_the_pages_under_its_directory_only():
    parsed = [docnav.membership(g) for g in docnav.groups(CONFIG)]
    assert docnav.groups_of("auto/x", parsed) == 1
    assert docnav.groups_of("auto", parsed) == 1  # Starlight lists the directory's index page too
    assert docnav.groups_of("automatic/x", parsed) == 0
    assert docnav.groups_of("deep", parsed) == 1


def test_redirected_slugs_are_exempt_from_the_nav_rule(tmp_path):
    (tmp_path / "site" / "scripts").mkdir(parents=True)
    docs = tmp_path / "site" / "src" / "content" / "docs"
    docs.mkdir(parents=True)
    (tmp_path / "site" / "astro.config.mjs").write_text(CONFIG)
    (tmp_path / "site" / "redirects.mjs").write_text("export const redirects = { 'old': 'a', 'x/y': 'a' };\n")
    for name in ("a", "old", "lost"):
        (docs / f"{name}.md").write_text("x")
    assert docnav.redirected(tmp_path) == {"old", "x/y"}
    assert docnav.check_nav(tmp_path) == [
        "site/astro.config.mjs: page 'lost' (site/src/content/docs/lost.md) is in no sidebar group"]


def test_identity_counts_home_paths_and_owner_mentions(tmp_path):
    (tmp_path / ".claude-plugin").mkdir()
    (tmp_path / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"owner": {"name": "Zed Example", "email": "zed@example.org"}}))
    assert docidentity.count("A clean page.", tmp_path) == 0
    assert docidentity.count("Open /Users/alice/dev and /home/bob/x. By Zed Example.", tmp_path) == 3


def test_identity_missing_baseline_checks_nothing(tmp_path):
    page = tmp_path / "docs" / "p.md"
    page.parent.mkdir()
    page.write_text("Path /Users/alice/dev.\n")
    assert docidentity.check(tmp_path, [page]) == []
