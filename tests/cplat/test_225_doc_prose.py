"""Spec 225 (PR 2): readability, replaced terms and the glossary on the reader pages (AC-225.7, AC-225.8).

The checker runs on fixture pages inside a scratch repository root with a fixture style guide and glossary written by
the test, so the rules need no page of the real docs. The problem lines are the ones of design.md. A few tests read the
real style guide, glossary and site configuration, and run the checker over the real reader pages.
"""
import re
import subprocess
import sys

import pytest

from system_fixtures import ROOT
from test_225_doc_samples import check, load_script, mini_root, write_page

# ---------------- fixtures ----------------

STYLE = """# Writing the docs

Rules for the people who write the docs.

## Terms

| Replaced | Use instead |
|---|---|
| addon, add-on | resource |
| product spec | system spec |

## Glossary terms

- System
- Resource instance
"""

GLOSSARY = """# Glossary

Plain words for the terms the docs use.

## System

Also: workspace.
Home: docs/model.md
A system groups components that ship together.

## System spec

A system spec describes one change to a system.

## Resource instance

A resource instance is one running copy of a resource in an environment.

## Resource

Also: backing service, registry.
A resource is a thing a component needs, such as a database.
"""

SYNC = ("export const pages = [\n" + "".join(
    f"  {{ src: 'docs/{n}' }},\n" for n in ("page.md", "shapes.md", "GLOSSARY.md", "model.md", "STYLE-GUIDE.md")) + "]\n")

HEAD = "# Page\n\nA short lead.\n\n## Next\n\n"  # the first body line is line 7
FILLER = "".join("- Do this now.\n" for _ in range(40))  # 40 short sentences keep the page mean low
PAGE = "docs/page.md"


def s(n):
    """One sentence of n words."""
    return " ".join(["Word"] + ["word"] * (n - 1)) + "."


def prose_root(tmp_path, style=STYLE, glossary=GLOSSARY):
    root = mini_root(tmp_path)
    (root / "site" / "scripts" / "sync-docs.mjs").write_text(SYNC)
    if style is not None:
        (root / "docs" / "STYLE-GUIDE.md").write_text(style)
    if glossary is not None:
        (root / "docs" / "GLOSSARY.md").write_text(glossary)
    return root


def strict(root, text, name=PAGE):
    write_page(root, text, name)
    return check(root, "--strict", name)


def body(text):
    return HEAD + text + "\n\n" + FILLER


def next_line(text):
    return len(text.splitlines()) + 1


def first_use(page, anchor, line, target):
    return rf"{re.escape(page)}:{line}: first use of '[^']+' needs a link to the glossary \({re.escape(target)}#{anchor}\)"


# ---------------- AC-225.7: the lead ----------------

def test_a_page_without_a_lead_fails_ac_225_7(tmp_path):  # AC-225.7
    rc, out = strict(prose_root(tmp_path), "# Page\n\n## Next\n\n" + FILLER)
    assert rc == 1, out
    assert "docs/page.md:1: no lead paragraph before the first heading" in out, out


def test_a_lead_of_three_sentences_fails_ac_225_7(tmp_path):  # AC-225.7
    text = "# Page\n\nOne two. Three four. Five six.\n\n## Next\n\n" + FILLER
    rc, out = strict(prose_root(tmp_path), text)
    assert rc == 1, out
    assert "docs/page.md:3: lead has 3 sentences and 6 words (at most 2 and 50)" in out, out


def test_a_lead_holds_50_words_but_not_51_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    rc, out = strict(root, f"# Page\n\n{s(25)} {s(26)}\n\n## Next\n\n{FILLER}")
    assert rc == 1 and "docs/page.md:3: lead has 2 sentences and 51 words (at most 2 and 50)" in out, out
    rc, out = strict(root, f"# Page\n\n{s(25)} {s(25)}\n\n## Next\n\n{FILLER}")
    assert "lead has" not in out and "no lead" not in out, out


def test_a_site_page_lead_comes_after_the_front_matter_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    page = "site/src/content/docs/guide.md"
    rc, out = strict(root, f"---\ntitle: Guide\n---\n\nOne two. Three four. Five six.\n\n## Next\n\n{FILLER}", page)
    assert rc == 1 and re.search(rf"{re.escape(page)}:\d+: lead has 3 sentences and 6 words", out), out


def test_the_lead_of_a_splash_page_is_the_hero_tagline_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    page = "site/src/content/docs/home.md"
    front = "---\ntitle: Home\ntemplate: splash\nhero:\n  tagline: {}\n---\n\n"
    text = front.format("One two. Three four. Five six.") + "First body. Second body. Third body.\n\n## Next\n\n" + FILLER
    rc, out = strict(root, text, page)
    assert rc == 1 and re.search(rf"{re.escape(page)}:\d+: lead has 3 sentences and 6 words", out), out
    # a short tagline is the lead: the body's own first paragraph is not checked as one
    text = front.format("A short tagline.") + "First body. Second body. Third body.\n\n## Next\n\n" + FILLER
    rc, out = strict(root, text, page)
    assert "lead has" not in out, out
    assert (root / "scripts" / "docprose.py").is_file(), "scripts/docprose.py does not exist yet"


# ---------------- AC-225.7: sentences, mean, paragraphs ----------------

def test_a_sentence_of_36_words_fails_and_35_passes_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    rc, out = strict(root, body(s(36)))
    assert rc == 1, out
    assert 'docs/page.md:7: sentence of 36 words (at most 35): "Word word word word word word word word…"' in out, out
    rc, out = strict(root, body(s(35)))
    assert "sentence of" not in out, out


def test_the_mean_sentence_length_is_checked_per_page_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    items = "".join(f"- {s(30)}\n" for _ in range(4))
    rc, out = strict(root, f"{HEAD}{items}")
    assert rc == 1, out
    assert "docs/page.md:1: mean sentence length 24.6 words (at most 20)" in out, out
    rc, out = strict(root, f"{HEAD}{items}\n{FILLER}")
    assert "mean sentence length" not in out, out


def test_a_paragraph_of_101_words_fails_and_100_passes_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    rc, out = strict(root, body(" ".join([s(25)] * 3 + [s(26)])))
    assert rc == 1 and "docs/page.md:7: paragraph of 101 words (at most 100)" in out, out
    rc, out = strict(root, body(" ".join([s(25)] * 4)))
    assert "paragraph of" not in out, out


def test_each_list_item_is_its_own_paragraph_ac_225_7(tmp_path):  # AC-225.7
    items = "".join(f"- {s(25)} {s(25)}\n" for _ in range(3))  # 50 words each, 150 together
    root = prose_root(tmp_path)
    rc, out = strict(root, f"{HEAD}{items}\n{FILLER}")
    assert "paragraph of" not in out, out
    rc, out = strict(root, f"{HEAD}{s(25)} {s(25)}\n{s(25)} {s(26)}\n\n{FILLER}")
    assert rc == 1 and "docs/page.md:7: paragraph of 101 words (at most 100)" in out, out


def test_abbreviations_decimals_and_versions_do_not_split_a_sentence_ac_225_7(tmp_path):  # AC-225.7
    start = "Use tools, e.g. Docker or Podman, i.e. Compose vs. Kind, etc. Then version 5.2.1 and 1.5 times"
    pad = lambda n: start + " " + " ".join(["word"] * (n - len(start.split()))) + "."  # noqa: E731
    assert len(pad(36).split()) == 36
    root = prose_root(tmp_path)
    rc, out = strict(root, body(pad(36)))
    assert rc == 1 and "docs/page.md:7: sentence of 36 words (at most 35)" in out, out
    rc, out = strict(root, body(pad(35)))
    assert "sentence of" not in out, out


def test_inline_code_counts_as_one_word_and_link_urls_not_at_all_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    long_url = "https://example.com/" + "/".join(["segment"] * 30)
    ok = f"{s(30)[:-1]} `one two three four five six seven eight` [link text]({long_url})."  # 30 + 1 + 2 = 33 words
    rc, out = strict(root, body(ok))
    assert "sentence of" not in out, out
    wordy = f"{s(30)[:-1]} one two three four five six seven eight [link text]({long_url})."  # 40 words
    rc, out = strict(root, body(wordy))
    assert rc == 1 and "docs/page.md:7: sentence of 40 words (at most 35)" in out, out


def test_blockquote_markers_are_stripped_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    rc, out = strict(root, body(f"> {s(36)}"))
    assert rc == 1 and 'docs/page.md:7: sentence of 36 words (at most 35): "Word word' in out, out


def test_code_tables_headings_comments_and_html_are_not_prose_ac_225_7(tmp_path):  # AC-225.7
    long_text = " ".join(["addon"] * 60)
    text = (
        f"{HEAD}A normal sentence here.\n\n"
        f"### A heading about the addon {long_text}\n\n"
        f"| Column | {long_text} |\n|---|---|\n| addon | {long_text} |\n\n"
        f"```text\n{long_text}. {long_text}\n```\n\n"
        f"<!-- {long_text} -->\n\n"
        f"<p>{long_text}</p>\n\n"
        f"![{long_text}](diagram.svg)\n\n"
        "Inline `addon` code and a [link](https://example.com/addon) are fine.\n\n"
        f"{FILLER}")
    root = prose_root(tmp_path)
    rc, out = strict(root, text)
    assert not re.search(r"is replaced|sentence of|paragraph of|mean sentence", out), out
    extra = next_line(text) + 1  # the appended sentence follows one blank line
    rc, out = strict(root, text + "\nAn addon sentence.\n")
    assert rc == 1 and out.count("is replaced") == 1, out
    assert f"docs/page.md:{extra}: 'addon' is replaced: use 'resource'" in out, out


# ---------------- AC-225.7: replaced terms ----------------

def test_a_replaced_term_names_the_term_to_use_instead_ac_225_7(tmp_path):  # AC-225.7
    text = body("We ship an addon today.\n\nTry the Add-on first.\n\nOur Product spec is short.")
    rc, out = strict(prose_root(tmp_path), text)
    assert rc == 1, out
    assert "docs/page.md:7: 'addon' is replaced: use 'resource'" in out, out
    assert re.search(r"docs/page\.md:9: 'add-on' is replaced: use 'resource'", out, re.I), out
    assert re.search(r"docs/page\.md:11: 'product spec' is replaced: use 'system spec'", out, re.I), out


def test_a_replaced_term_needs_a_whole_word_ac_225_7(tmp_path):  # AC-225.7
    root = prose_root(tmp_path)
    rc, out = strict(root, body("An addon ships.\n\nThe addons ship.\n\nThe addonization ships.\n\nA broadaddon ships."))
    assert "docs/page.md:7: 'addon' is replaced: use 'resource'" in out, out
    assert re.search(r"docs/page\.md:9: '[^']*addon[^']*' is replaced: use 'resource'", out), out  # the plural is a use
    assert out.count("is replaced") == 2, out  # addonization and broadaddon are not


def test_the_style_guide_may_quote_the_terms_it_bans_ac_225_7(tmp_path):  # AC-225.7
    style = STYLE + "\nNever write addon or a product spec in prose.\n"
    root = prose_root(tmp_path, style=style)
    write_page(root, body("An addon here."))
    rc, out = check(root, "--strict", PAGE, "docs/STYLE-GUIDE.md")
    assert "docs/page.md:7: 'addon' is replaced: use 'resource'" in out, out
    assert "STYLE-GUIDE.md" not in out, out


# ---------------- AC-225.7 / AC-225.8: the real docs ----------------

PROSE_PROBLEM = re.compile(r"no lead paragraph|lead has \d+ sentences|sentence of \d+ words|mean sentence length|"
                           r"paragraph of \d+ words|is replaced: use")
GLOSSARY_PROBLEM = re.compile(r"first use of '|no entry for '")


def real_check_docs():
    p = subprocess.run([sys.executable, "scripts/check-docs.py", "--strict"], cwd=ROOT, capture_output=True, text=True)
    return p.stdout + p.stderr


def test_the_real_reader_pages_meet_the_readability_bar_ac_225_7():  # AC-225.7
    assert (ROOT / "docs" / "STYLE-GUIDE.md").is_file(), "docs/STYLE-GUIDE.md does not exist yet"
    bad = [line for line in real_check_docs().splitlines() if PROSE_PROBLEM.search(line)]
    assert not bad, "\n".join(bad[:30])


def test_the_real_reader_pages_link_the_first_use_of_each_term_ac_225_8():  # AC-225.8
    assert (ROOT / "docs" / "GLOSSARY.md").is_file(), "docs/GLOSSARY.md does not exist yet"
    bad = [line for line in real_check_docs().splitlines() if GLOSSARY_PROBLEM.search(line)]
    assert not bad, "\n".join(bad[:30])


def test_prose_and_glossary_problems_fail_without_strict_ac_225_8(tmp_path):  # AC-225.7, AC-225.8
    root = prose_root(tmp_path)
    write_page(root, body(f"{s(36)}\n\nThe system ships today."))
    rc, out = check(root, PAGE)
    assert rc == 1, out
    assert "sentence of 36 words" in out and "first use of" in out, out
    assert not [line for line in out.splitlines() if line.startswith("WARN") and re.search(r"sentence of|first use", line)], out


# ---------------- AC-225.8: the style guide, the glossary, the site ----------------

def style_terms(text):
    """(replaced rows as (replaced cells, instead cell), the glossary terms the guide lists)."""
    terms = re.search(r"^## Terms\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert terms, "docs/STYLE-GUIDE.md has no '## Terms' section"
    rows = []
    for line in terms.group(1).splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 2 and not set(line) <= set("|-: ") and cells[0] != "Replaced":
            rows.append(([c.strip().strip("`").lower() for c in cells[0].split(",")], cells[1]))
    listed = re.search(r"^## Glossary terms\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    items = re.findall(r"^\s*[-*]\s+(.+?)\s*$", listed.group(1), re.M) if listed else []
    return rows, items


def glossary_entries(text):
    entries = {}
    for m in re.finditer(r"^## (.+?)\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        lines = [x.strip() for x in m.group(2).splitlines() if x.strip()]
        also = next((x[5:] for x in lines if x.startswith("Also:")), "")
        sentences = " ".join(x for x in lines if not x.startswith(("Also:", "Home:")))
        entries[m.group(1).strip()] = ([a.strip().rstrip(".").lower() for a in also.split(",") if a.strip()], sentences)
    return entries


def test_the_style_guide_states_the_rules_with_their_numbers_ac_225_8():  # AC-225.8
    path = ROOT / "docs" / "STYLE-GUIDE.md"
    assert path.is_file(), "docs/STYLE-GUIDE.md does not exist yet"
    text = path.read_text()
    rules = {}
    for m in re.finditer(r"^\s*(?:#+\s*)?(?:Rule\s+)?([1-6])[.)]\s+(.*(?:\n(?!\s*(?:#+\s*)?(?:Rule\s+)?[1-6][.)]\s|\s*\n|#).*)*)", text, re.M):
        rules[m.group(1)] = m.group(2).lower()
    assert set(rules) == set("123456"), f"rules 1 to 6 not all numbered, found {sorted(rules)}"
    number = lambda n, r: re.search(rf"(?<![\w.]){n}(?![\w.])", r)  # noqa: E731
    lead = next((r for r in rules.values() if "lead" in r), "")
    assert number(2, lead) and number(50, lead), f"the lead rule lacks 2 and 50: {lead}"
    for word, limit in (("sentence", 35), ("mean", 20), ("paragraph", 100)):
        rule = next((r for r in rules.values() if word in r and number(limit, r)), None)
        assert rule, f"no numbered rule states the {word} limit {limit}"
    assert any("term" in r or "replace" in r for r in rules.values()), "no numbered rule on replaced terms"
    assert any("glossary" in r for r in rules.values()), "no numbered rule on the glossary first use"


def test_the_style_guide_lists_the_replaced_terms_ac_225_8():  # AC-225.8
    path = ROOT / "docs" / "STYLE-GUIDE.md"
    assert path.is_file(), "docs/STYLE-GUIDE.md does not exist yet"
    rows, _ = style_terms(path.read_text())
    assert any({"addon", "add-on"} <= set(r) and i.lower() == "resource" for r, i in rows), rows
    assert any("product spec" in r and i.lower() == "system spec" for r, i in rows), rows


def test_the_glossary_defines_every_term_of_the_style_guide_ac_225_8():  # AC-225.8
    style, glossary = ROOT / "docs" / "STYLE-GUIDE.md", ROOT / "docs" / "GLOSSARY.md"
    assert style.is_file() and glossary.is_file(), "docs/STYLE-GUIDE.md or docs/GLOSSARY.md does not exist yet"
    rows, items = style_terms(style.read_text())
    entries = glossary_entries(glossary.read_text())
    known = {h.lower() for h in entries} | {a for also, _ in entries.values() for a in also}
    wanted = {i for _, i in rows} | set(items)
    assert not {t for t in wanted if t.lower() not in known}, f"no entry for {sorted(t for t in wanted if t.lower() not in known)}"
    domain = {"System", "Component", "API", "Resource", "Resource instance", "Cluster", "Environment", "Instance", "Spec", "Shape"}
    assert domain <= set(entries), f"missing entries {sorted(domain - set(entries))}"
    assert domain <= set(items), f"not listed under '## Glossary terms': {sorted(domain - set(items))}"
    model = (ROOT / "docs" / "DOMAIN-MODEL.md").read_text().lower()
    assert not [i for _, i in rows if i.lower() not in model], "a 'Use instead' term is not in docs/DOMAIN-MODEL.md"


def test_every_glossary_entry_is_one_or_two_plain_sentences_ac_225_8():  # AC-225.8
    path = ROOT / "docs" / "GLOSSARY.md"
    assert path.is_file(), "docs/GLOSSARY.md does not exist yet"
    entries = glossary_entries(path.read_text())
    assert entries, "the glossary has no entries"
    for term, (_, text) in entries.items():
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text.strip())
        assert 1 <= len(sentences) <= 2 and text.strip(), f"{term}: {len(sentences)} sentences"


def test_the_site_publishes_the_glossary_under_reference_ac_225_8():  # AC-225.8
    sync = (ROOT / "site" / "scripts" / "sync-docs.mjs").read_text()
    assert re.search(r"src:\s*'docs/GLOSSARY\.md'[^}]*slug:\s*'reference/glossary'", sync), "sync-docs.mjs does not publish it"
    astro = (ROOT / "site" / "astro.config.mjs").read_text()
    group = re.search(r"label:\s*'Reference',\s*items:\s*\[(.*?)\n\s*\],\s*\n\s*\}", astro, re.S)
    assert group, "no Reference group in the sidebar"
    assert re.search(r"slug:\s*['\"]reference/glossary['\"]", group.group(1)), "the Reference group does not list reference/glossary"


# ---------------- AC-225.8: the first-use link ----------------

def test_an_unlinked_first_use_fails_on_a_docs_page_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    rc, out = strict(root, body("The system ships today."))
    assert rc == 1, out
    assert re.search(first_use(PAGE, "system", 7, "GLOSSARY.md"), out, re.I), out
    linked = body("The [system](GLOSSARY.md#system) ships today.\n\nThe system ships again.")
    rc, out = strict(root, linked)
    assert "first use of" not in out, out


def test_an_unlinked_first_use_names_the_readme_target_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    rc, out = strict(root, body("The system ships today."), "README.md")
    assert rc == 1 and re.search(first_use("README.md", "system", 7, "docs/GLOSSARY.md"), out, re.I), out
    rc, out = strict(root, body("The [system](docs/GLOSSARY.md#system) ships today."), "README.md")
    assert "first use of" not in out, out


def test_an_unlinked_first_use_names_the_site_target_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    page = "site/src/content/docs/guide.md"
    front = "---\ntitle: Guide\n---\n\nA short lead.\n\n## Next\n\n"
    rc, out = strict(root, front + "The system ships today.\n", page)
    assert rc == 1 and re.search(first_use(page, "system", 9, "/sdlc-foundry/reference/glossary/"), out, re.I), out
    for target in ("/sdlc-foundry/reference/glossary/#system", "https://ika100.github.io/sdlc-foundry/reference/glossary/#system"):
        rc, out = strict(root, front + f"The [system]({target}) ships today.\n", page)
        assert "first use of" not in out, (target, out)


def test_the_absolute_site_links_work_on_a_docs_page_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    rc, out = strict(root, body("The system ships today."))
    assert "first use of" in out, out
    for target in ("/sdlc-foundry/reference/glossary/#system", "https://ika100.github.io/sdlc-foundry/reference/glossary/#system"):
        rc, out = strict(root, body(f"The [system]({target}) ships today."))
        assert "first use of" not in out, (target, out)


def test_a_link_to_another_target_is_not_a_use_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    for target in ("GLOSSARY.md#systems", "GLOSSARY.md", "https://example.com/system", "GLOSSARY.md#resource"):
        text = body(f"The [system]({target}) ships today.\n\nThe system ships again.")
        rc, out = strict(root, text)
        assert rc == 1 and re.search(first_use(PAGE, "system", 9, "GLOSSARY.md"), out, re.I), (target, out)
        assert not re.search(r"docs/page\.md:7: first use", out), (target, out)


@pytest.mark.parametrize("text,anchor", [
    ("The Systems ship today.", "system"),
    ("A SYSTEM ships today.", "system"),
    ("Check the workspaces today.", "system"),
    ("Many registries exist today.", "resource"),
    ("Two backing services run.", "resource"),
    ("A resource runs today.", "resource"),
])
def test_plural_case_and_alias_forms_match_ac_225_8(tmp_path, text, anchor):  # AC-225.8
    rc, out = strict(prose_root(tmp_path), body(text))
    assert rc == 1 and re.search(first_use(PAGE, anchor, 7, "GLOSSARY.md"), out, re.I), out


def test_only_a_whole_word_is_a_use_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    rc, out = strict(root, body("An ecosystem is systematic.\n\nThe system ships today."))
    assert re.search(first_use(PAGE, "system", 9, "GLOSSARY.md"), out, re.I), out
    assert "docs/page.md:7: first use" not in out, out


def test_the_first_use_is_the_one_that_needs_the_link_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    rc, out = strict(root, body("The system ships today.\n\nThe [system](GLOSSARY.md#system) ships again."))
    assert rc == 1 and re.search(first_use(PAGE, "system", 7, "GLOSSARY.md"), out, re.I), out
    assert not re.search(r"docs/page\.md:9: first use", out), out


def test_the_longest_term_wins_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    rc, out = strict(root, body("A resource instance runs today."))
    assert rc == 1 and out.count("first use of") == 1, out
    assert re.search(first_use(PAGE, "resource-instance", 7, "GLOSSARY.md"), out, re.I), out
    text = body("A [resource instance](GLOSSARY.md#resource-instance) runs today.\n\nA resource needs care.")
    rc, out = strict(root, text)
    assert out.count("first use of") == 1 and re.search(first_use(PAGE, "resource", 9, "GLOSSARY.md"), out, re.I), out


def test_code_headings_alt_text_and_other_links_are_not_uses_ac_225_8(tmp_path):  # AC-225.8
    text = (
        f"{HEAD}A `system` in code and a [system](https://example.com/x) elsewhere.\n\n"
        "See ![system diagram](diagram.svg) for the picture.\n\n"
        "### The system heading\n\n"
        "```text\nthe system runs\n```\n\n"
        f"{FILLER}")
    root = prose_root(tmp_path)
    rc, out = strict(root, text)
    assert "first use of" not in out, out
    last = next_line(text) + 1  # the appended sentence follows one blank line
    rc, out = strict(root, text + "\nNow the system is used.\n")
    assert rc == 1 and re.search(first_use(PAGE, "system", last, "GLOSSARY.md"), out, re.I), out


def test_the_glossary_and_the_home_page_of_a_term_are_exempt_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path)
    write_page(root, body("The system and the resource ship today."), "docs/model.md")
    rc, out = check(root, "--strict", "docs/model.md", "docs/GLOSSARY.md")
    assert rc == 1, out
    assert re.search(first_use("docs/model.md", "resource", 7, "GLOSSARY.md"), out, re.I), out
    assert not re.search(r"first use of '[^']*(system|workspace)", out, re.I), out
    assert "docs/GLOSSARY.md" not in out, out


def test_a_style_guide_term_without_an_entry_fails_ac_225_8(tmp_path):  # AC-225.8
    without = GLOSSARY.replace("## System spec\n\nA system spec describes one change to a system.\n\n", "")
    root = prose_root(tmp_path, glossary=without)
    write_page(root, body("A plain page."))
    rc, out = check(root, "--strict", PAGE, "docs/GLOSSARY.md")
    assert rc == 1, out
    assert re.search(r"docs/GLOSSARY\.md: no entry for 'system spec' of the style guide", out, re.I), out
    assert out.count("no entry for") == 1, out


def test_an_entry_the_style_guide_does_not_name_needs_no_link_ac_225_8(tmp_path):  # AC-225.8
    extra = GLOSSARY + "\n## Dispatcher\n\nThe dispatcher starts runs from a policy file.\n"
    root = prose_root(tmp_path, glossary=extra)
    rc, out = strict(root, body("The dispatcher starts the [system](GLOSSARY.md#system) runs."))
    assert "first use of" not in out, out
    rc, out = strict(prose_root(tmp_path / "unlisted", style=None, glossary=extra), body("The dispatcher runs."))
    assert re.search(first_use(PAGE, "dispatcher", 7, "GLOSSARY.md"), out, re.I), out


def test_a_missing_style_guide_or_glossary_does_not_crash_ac_225_8(tmp_path):  # AC-225.8
    root = prose_root(tmp_path, style=None, glossary=None)
    rc, out = strict(root, body("The system and the addon ship today."))
    assert "Traceback" not in out, out
    assert (root / "scripts" / "docprose.py").is_file(), "scripts/docprose.py does not exist yet"
    root = prose_root(tmp_path / "second", glossary=None)
    rc, out = strict(root, body("The system and the addon ship today."))
    assert "Traceback" not in out, out


def test_docprose_parses_the_style_guide_and_the_glossary_ac_225_8(tmp_path):  # AC-225.8
    docprose = load_script("docprose")
    root = prose_root(tmp_path)
    entries = docprose.glossary(root / "docs" / "GLOSSARY.md")
    by_term = {e.term: e for e in entries}
    assert {"System", "System spec", "Resource instance", "Resource"} <= set(by_term)
    assert by_term["System"].anchor == "system" and by_term["Resource instance"].anchor == "resource-instance"
    assert "workspace" in by_term["System"].aliases and "registry" in by_term["Resource"].aliases
    assert by_term["System"].home == "docs/model.md"
