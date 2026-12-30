"""Spec 260: the client-facing structure of the docs site (AC-260.1 to AC-260.15).

The tests read the files the contract names (the sidebar of `site/astro.config.mjs`, `site/redirects.mjs`,
`site/tests/urls-before.txt`, the page files, `docs/PERFORMANCE.md`) and drive the new check modules
(`docnav`, `docfigures`, `docidentity`, the page-length rule of `docprose`) on fixture pages in a scratch repository
root. No test builds the site. Modules that do not exist yet are imported inside the test, so a missing module fails
that test only.
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from changelog_support import changelog_entry
from system_fixtures import ROOT
from waiting import with_prelude
from test_225_doc_look import check_dist, dist
from test_225_doc_prose import GLOSSARY, STYLE
from test_225_doc_samples import check, mini_root, write_page

SITE = ROOT / "site"
DOCS = SITE / "src" / "content" / "docs"
CONFIG = SITE / "astro.config.mjs"
SPEC_DIR = ROOT / "docs" / "specs" / "260-client-facing-docs-site-structure"
WATCH = "site/src/content/docs/get-started/watch-a-run.mdx"
SPEC_START_COMMIT = "cd6e476d"  # `docs(spec): start building 260`: the pages were unchanged there
# sha256 of watch-a-run.mdx at the merge base, before this change (AC-225.12 freeze, AC-260.14)
WATCH_SHA256 = "db449b9bb717f01d0c03f8a06c77d4bb6de49b851335b62c758295cec9adda06"
GENERATED_PREFIXES = ("guides/", "reference/", "community/")
CLI_NOUNS = "platform|spec|component|system|resource|instance|api|issue|feedback|pr|adr|quiet|dispatch"


# ---------------- helpers ----------------

def read(path):
    path = Path(path)
    assert path.is_file(), f"{path.relative_to(ROOT).as_posix()} does not exist yet"
    return path.read_text(encoding="utf-8")


def script(name):
    """Import `scripts/<name>.py`; a missing module fails the calling test with a clear message."""
    path = ROOT / "scripts" / f"{name}.py"
    assert path.is_file(), f"scripts/{name}.py does not exist yet"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


def node_json(code, *args):
    p = subprocess.run(["node", "--input-type=module", "-e", code, *args], cwd=SITE, capture_output=True, text=True,
                       timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def sidebar_text(config_text):
    """The `sidebar: [ ... ]` literal of an Astro config, found by bracket matching (strings and comments skipped)."""
    start = config_text.index("sidebar:")
    i = config_text.index("[", start)
    depth, j, quote = 0, i, None
    while j < len(config_text):
        c = config_text[j]
        if quote:
            if c == "\\":
                j += 1
            elif c == quote:
                quote = None
        elif config_text.startswith("//", j):
            j = config_text.index("\n", j)
        elif c in "'\"`":
            quote = c
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return config_text[i:j + 1]
        j += 1
    raise AssertionError("sidebar literal not closed")


def sidebar():
    return node_json("process.stdout.write(JSON.stringify(" + sidebar_text(read(CONFIG)) + "))")


def group(label, items=None):
    items = sidebar() if items is None else items
    found = [g for g in items if g.get("label") == label]
    assert found, f"no sidebar group '{label}' in {[g.get('label') for g in items]}"
    return found[0]


def slugs_of(items):
    out = []
    for it in items:
        if "slug" in it:
            out.append(it["slug"])
        out += slugs_of(it.get("items", []))
    return out


def front_matter(path):
    return yaml.safe_load(read(path).split("---")[1])


def body_of(path):
    return read(path).split("---", 2)[2]


def sync_pairs():
    return dict(re.findall(r"src:\s*'([^']+)',\s*slug:\s*'([^']*)'", read(SITE / "scripts" / "sync-docs.mjs")))


def redirects():
    path = SITE / "redirects.mjs"
    assert path.is_file(), "site/redirects.mjs does not exist yet"
    return node_json("import(process.argv[1]).then((m) => process.stdout.write(JSON.stringify(m.redirects)));",
                     path.as_uri())


def page_slugs():
    """Every slug the site serves: hand-written pages, synced pages, generated reference pages, ADR pages."""
    out = set(sync_pairs().values())
    for f in DOCS.rglob("*.md*"):
        rel = f.relative_to(DOCS).as_posix()
        if f.suffix not in (".md", ".mdx") or rel.startswith(GENERATED_PREFIXES) or rel.startswith("get-started.md"):
            continue
        fm = re.match(r"---\n(.*?)\n---", f.read_text(encoding="utf-8"), re.S)
        slug = (yaml.safe_load(fm.group(1)) or {}).get("slug") if fm else None
        slug = slug or re.sub(r"\.mdx?$", "", rel)
        out.add("" if slug == "index" else re.sub(r"/index$", "", slug))
    out |= {f"reference/{n}" for n in re.findall(r"write\('(\w+)\.md'", read(SITE / "scripts" / "generate-reference.mjs"))}
    return out


def is_adr(slug):
    return slug.startswith("reference/adr")


def prose_words(text):
    text = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.S)
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"<!--.*?-->|\{/\*.*?\*/\}", " ", text, flags=re.S)
    text = re.sub(r"^(import|export) .*$", " ", text, flags=re.M)
    attrs = " ".join(re.findall(r'\b(?:title|description)="([^"]*)"', text))
    text = re.sub(r"</?[A-Za-z][^>]*>", " ", text)
    text = re.sub(r"\]\([^)]*\)", "] ", text)
    return len(re.findall(r"[A-Za-z0-9][\w'’.,%-]*", text + " " + attrs))


def sections(text):
    """Heading line -> text under it, for `##` headings."""
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts), 2)}


def prose_page(paragraphs, front="", fence=""):
    sentence = "The agents write the spec and the code for each change."
    para = " ".join([sentence] * 4)
    lead = "This page shows how the platform builds a change from a spec."
    return f"---\ntitle: Page\n{front}---\n\n{lead}\n\n" + "\n\n".join([para] * paragraphs) + fence


# ---------------- AC-260.1: navigation ----------------

def test_sidebar_has_the_eight_top_level_groups_in_order_ac_260_1():  # AC-260.1
    assert [g["label"] for g in sidebar()] == [
        "Overview", "Why sdlc-foundry", "Get started", "Concepts", "Scenarios", "Guides", "Reference",
        "For maintainers"]
    assert slugs_of(group("Get started")["items"]) == ["get-started", "get-started/local-cluster",
                                                      "get-started/watch-a-run"]


def test_sidebar_why_group_holds_the_seven_pages_ac_260_1():  # AC-260.1
    items = group("Why sdlc-foundry")["items"]
    assert [i["label"] for i in items] == [
        "The problem", "What you get", "Is it for you?", "Security and trust", "Proof: measured runs",
        "Compared with others", "Vision and roadmap"]
    assert [i["slug"] for i in items] == ["problem", "value", "fit", "trust", "proof", "compare", "vision"]


def test_sidebar_concepts_has_the_delivery_flow_first_ac_260_1():  # AC-260.1
    items = group("Concepts")["items"]
    assert {"autogenerate": {"directory": "concepts"}} in items
    page = DOCS / "concepts" / "delivery-flow.md"
    sidebar_meta = front_matter(page).get("sidebar") or {}
    assert sidebar_meta.get("label") == "The delivery flow" and sidebar_meta.get("order") == 1


def test_sidebar_guides_subgroups_and_their_pages_ac_260_1():  # AC-260.1
    subs = group("Guides")["items"]
    assert [s["label"] for s in subs] == ["Build", "Run", "Automate", "Adopt", "Tools"]
    assert [slugs_of(s["items"]) for s in subs] == [
        ["guides/how-it-works", "guides/reviewing-a-spec", "guides/spec-documents", "guides/roadmap"],
        ["guides/autonomy", "guides/alerts", "guides/upgrades", "guides/backup-and-restore", "guides/clusters",
         "guides/external-components", "guides/self-hosted-runners"],
        ["guides/unattended-delivery", "guides/run-gates", "guides/auto-merge", "guides/dispatch", "guides/dispatch-remote"],
        ["guides/adopting", "guides/migrate-from-4x", "guides/troubleshooting"],
        ["guides/notifications", "guides/live-usage"],
    ]


def test_sidebar_reference_scenarios_and_overview_pages_ac_260_1():  # AC-260.1
    assert slugs_of(group("Reference")["items"]) == [
        "reference/commands", "reference/cplat", "reference/configuration", "reference/shapes",
        "reference/domain-model", "reference/run-records", "reference/glossary", "reference/changelog"]
    scenarios = {i.get("slug"): i["label"] for i in group("Scenarios")["items"] if "slug" in i}
    assert scenarios.get("guides/user-journey") == "Ship a system from zero"
    assert "scenarios/ship-a-system" not in scenarios
    assert "community/support" in slugs_of(group("Overview")["items"])
    maintainers = slugs_of(group("For maintainers")["items"])
    assert "reference/performance" in maintainers


# ---------------- AC-260.2: every page in exactly one group ----------------

NAV_CONFIG = """export default { integrations: [starlight({ sidebar: [
  { label: 'A', items: [{ slug: 'a' }, { slug: 'b' }, { slug: 'cc' }] },
  { label: 'B', items: [{ slug: 'b' }, { autogenerate: { directory: 'auto' } }] },
] })] };
"""


def nav_root(tmp_path):
    root = mini_root(tmp_path)
    (root / "site" / "astro.config.mjs").write_text(NAV_CONFIG)
    (root / "site" / "redirects.mjs").write_text("export const redirects = { 'old': 'a' };\n")
    (root / "site" / "scripts" / "generate-reference.mjs").write_text("// no generated pages\n")
    docs = root / "site" / "src" / "content" / "docs"
    for name, text in {"index.mdx": "x", "a.md": "x", "b.md": "x", "orphan.md": "x", "old.md": "x",
                       "c.md": "---\nslug: cc\n---\nx", "auto/x.md": "x", "reference/adr/001.md": "x"}.items():
        (docs / name).parent.mkdir(parents=True, exist_ok=True)
        (docs / name).write_text(text)
    return root


def test_nav_rule_names_a_page_in_no_group_or_two_groups_ac_260_2(tmp_path):  # AC-260.2
    docnav = script("docnav")
    problems = docnav.check_nav(nav_root(tmp_path))
    text = "\n".join(problems)
    assert re.search(r"site/astro\.config\.mjs: page 'orphan' \(.*orphan\.md\) is in no sidebar group", text)
    assert re.search(r"site/astro\.config\.mjs: page 'b' \(.*b\.md\) is in 2 sidebar groups", text)
    for fine in ("'a'", "'cc'", "'old'", "'auto/x'", "''", "'index'", "'reference/adr/001'"):
        assert f"page {fine} " not in text, fine


def test_nav_rule_runs_in_check_docs_without_paths_ac_260_2(tmp_path):  # AC-260.2
    root = nav_root(tmp_path)
    code, out = check(root)
    assert code != 0
    assert "page 'orphan'" in out and "is in no sidebar group" in out


def test_real_site_has_every_page_in_one_group_ac_260_2():  # AC-260.2
    docnav = script("docnav")
    assert docnav.check_nav(ROOT) == []


# ---------------- AC-260.3: recorded URLs ----------------

def recorded_urls():
    path = SITE / "tests" / "urls-before.txt"
    return [ln for ln in read(path).splitlines() if ln.strip()]


def test_recorded_url_list_is_complete_and_sorted_ac_260_3():  # AC-260.3
    urls = recorded_urls()
    assert len(urls) > 150, "the recorded list holds every page of the last build before this change (212 pages)"
    assert urls == sorted(urls) and len(set(urls)) == len(urls)
    assert all(u.startswith("/sdlc-foundry/") and u.endswith("/") for u in urls)
    for known in ("/sdlc-foundry/", "/sdlc-foundry/guides/user-journey/", "/sdlc-foundry/scenarios/ship-a-system/",
                  "/sdlc-foundry/guides/domain-model/", "/sdlc-foundry/guides/autonomy-levels/",
                  "/sdlc-foundry/guides/adopting/", "/sdlc-foundry/get-started/watch-a-run/"):
        assert known in urls, known


def test_redirects_module_maps_the_moved_pages_ac_260_3():  # AC-260.3
    found = redirects()
    assert found["scenarios/ship-a-system"] == "guides/user-journey"
    assert found["guides/domain-model"] == "reference/domain-model"
    assert found["guides/autonomy-levels"] == "compare"
    assert "base" not in json.dumps(found) and not any(k.startswith("/") or k.endswith("/") for k in found)


def test_every_recorded_url_still_serves_or_redirects_ac_260_3():  # AC-260.3
    slugs, moved = page_slugs(), redirects()
    lost = []
    for url in recorded_urls():
        slug = url.removeprefix("/sdlc-foundry/").strip("/")
        if slug == "404" or slug in slugs or slug in moved or is_adr(slug):
            continue
        lost.append(url)
    assert lost == []
    for old, new in moved.items():
        assert new in slugs and old not in slugs, f"{old} -> {new}"


def test_check_dist_fails_a_recorded_url_that_is_missing_ac_260_3(tmp_path):  # AC-260.3
    d = dist(tmp_path)  # the fixture creates every recorded URL; remove one the site must keep serving
    gone = d / "guides" / "user-journey" / "index.html"
    assert gone.is_file(), "the dist fixture holds every recorded URL"
    gone.unlink()
    code, lines = check_dist(d)
    text = "\n".join(lines)
    assert code != 0
    assert re.search(r"/sdlc-foundry/guides/user-journey/: recorded URL returns not found", text), text


def test_check_dist_accepts_a_dist_with_every_recorded_url_ac_260_3(tmp_path):  # AC-260.3
    urls = recorded_urls()
    assert urls, "site/tests/urls-before.txt does not exist yet"
    d = dist(tmp_path)
    for url in urls:
        target = d / url.removeprefix("/sdlc-foundry/").strip("/") / "index.html"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text((d / "index.html").read_text())
    code, lines = check_dist(d)
    assert not [ln for ln in lines if "recorded URL" in ln], lines


# ---------------- AC-260.4: the landing page ----------------

INDEX = DOCS / "index.mdx"


def test_landing_hero_names_both_halves_and_has_three_actions_ac_260_4():  # AC-260.4
    hero = front_matter(INDEX)["hero"]
    tagline = hero["tagline"].lower()
    assert "agent" in tagline and "kubernetes" in tagline and "gitops" in tagline
    assert [(a["text"], a["link"]) for a in hero["actions"]] == [
        ("Quickstart", "/sdlc-foundry/get-started/"),
        ("See a full run", "/sdlc-foundry/proof/"),
        ("Is it for you?", "/sdlc-foundry/fit/"),
    ]


def test_landing_has_at_most_three_differentiators_and_one_need_line_ac_260_4():  # AC-260.4
    body = body_of(INDEX)
    different = sections(body).get("What makes it different")
    assert different is not None, "no '## What makes it different' section"
    assert 1 <= len(re.findall(r"^\s*[-*]\s+", different, re.M)) <= 3
    assert "/sdlc-foundry/compare/" in different
    assert len(re.findall(r"^\*\*You need\*\*", body, re.M)) == 1
    assert "<LinkCard" not in body and "<LinkButton" not in body


def test_landing_prose_is_at_most_600_words_ac_260_4():  # AC-260.4
    hero = front_matter(INDEX)["hero"]
    words = prose_words(body_of(INDEX)) + len(re.findall(r"\w+", hero["title"] + " " + hero["tagline"]))
    assert words <= 600, f"landing page holds {words} words of prose"


# ---------------- AC-260.5: run figures come from generated data ----------------

def fig(tmp_path, text, rel="site/src/content/docs/index.mdx"):
    page = tmp_path / "page.mdx"
    page.write_text(text)
    return script("docfigures").check_figures(page, rel)


@pytest.mark.parametrize("line,match", [
    ("A run takes 84 min from start to prod.", "84 min"),
    ("It costs USD 12.93 per run.", "USD 1"),  # the design pattern `\bUSD\s*\d` matches the prefix only
    ("Tokens fell by -75 % since journey three.", "-75 %"),
    ("The platform has 11,000 tests.", "11,000 tests"),
    ("A run took 4 minutes of a person.", "4 minutes"),
    ("It found 0 defects.", "0 defects"),
])
def test_figures_rule_fails_a_hand_typed_run_figure_ac_260_5(tmp_path, line, match):  # AC-260.5
    problems = fig(tmp_path, f"---\ntitle: T\n---\n\nIntro.\n\n{line}\n")
    assert len(problems) == 1, problems
    assert problems[0].startswith("site/src/content/docs/index.mdx:7: run figure '")
    assert f"run figure '{match.lower()}" in problems[0].lower() and "typed by hand" in problems[0]


def test_figures_rule_accepts_generated_figures_versions_and_code_ac_260_5(tmp_path):  # AC-260.5
    text = ("---\ntitle: T\n---\n\nimport Measure from '../../components/Measure.astro';\n\n"
            'One run takes <Measure k="latest.minutes"/> min and <Measure k="latest.costUsd"/>.\n\n'
            "Version 5.42.1 shipped on 2026-12-18 at [the link](https://example.com/84-min/).\n\n"
            "```text\nbuilt in 84 min\n```\n\n<!-- 84 min -->\n")
    assert fig(tmp_path, text) == []


def test_figures_rule_runs_in_check_docs_on_the_landing_page_ac_260_5(tmp_path):  # AC-260.5
    root = mini_root(tmp_path)
    page = root / "site" / "src" / "content" / "docs" / "index.mdx"
    page.write_text("---\ntitle: T\n---\n\nA run takes 84 min.\n")
    code, out = check(root)
    assert code != 0 and "run figure '84 min' typed by hand" in out and "index.mdx:5" in out


def test_landing_and_proof_have_no_hand_typed_run_figure_ac_260_5():  # AC-260.5
    docfigures = script("docfigures")
    for name in ("index.mdx", "proof.mdx"):
        page = DOCS / name
        assert page.is_file(), f"site/src/content/docs/{name} does not exist yet"
        assert docfigures.check_figures(page, f"site/src/content/docs/{name}") == []
    assert "<Measure" in read(INDEX) and "tests.atLeast" in read(INDEX)


def test_performance_record_has_a_cost_table_ac_260_5():  # AC-260.5
    text = read(ROOT / "docs" / "PERFORMANCE.md")
    assert "**Cost** at API list prices" in text and "| # | Cost (USD) |" in text
    assert "homepage" not in text.split("## Recording a journey")[1]


def measured(markdown_path):
    code = ("import fs from 'node:fs'; import * as m from '" + (SITE / "scripts" / "measured.mjs").as_uri() + "';"
            "const md = fs.readFileSync(process.argv[1], 'utf8');"
            "process.stdout.write(JSON.stringify(m.journeys(m.parseTables(md))));")
    return node_json(code, str(markdown_path))


def test_measured_parser_reads_the_recorded_journeys_ac_260_5():  # AC-260.5
    assert (SITE / "scripts" / "measured.mjs").is_file(), "site/scripts/measured.mjs does not exist yet"
    journeys = {j["journey"]: j for j in measured(ROOT / "docs" / "PERFORMANCE.md")}
    assert journeys[51] == {"journey": 51, "minutes": 84, "personMinutes": 4, "tokensM": 22.8, "costUsd": 12.93,
                            "criteria": 40, "defects": 0}
    assert journeys[3]["minutes"] == 256 and journeys[3]["tokensM"] == 90.5 and journeys[3]["defects"] == 15


FIXTURE = """# Performance

## The journeys

| # | Date | Platform | Demo repos | Driven by | Recording |
|---|---|---|---|---|---|
| 7 | 2026-01-01 | 5.1.0 | `x7-*` | unattended | none |

## Time

| # | Part 1 (budget 20) | Journey working (budget 60) | Wall clock |
|---|---|---|---|
| 7 | 10 | ≈ 90 | 95 |
| 8 | 10 | not comparable: 205 | 205 |
| 9 | 10 | 70 | 70 |

## Tokens

| # | Total | Cache reads |
|---|---|---|
| 7 | 30.5 M (detail 1.0) | 20 M |
| 9 | 12 M | 8 M |

**Cost** at API list prices

| # | Cost (USD) |
|---|---|
| 7 | 20.10 |

## A person's involvement

| # | Inputs typed | Questions answered | Stops for a platform defect | Minutes of a person (decisions only) |
|---|---|---|---|---|
| 7 | 12 | 7 in 6 rounds | 0 | 5 |
| 9 | 12 | 3 | 0 | 2 |

## Quality

| # | Platform defects found | Acceptance criteria | Smoke at the end | Prod check | Restore drill |
|---|---|---|---|---|---|
| 7 | 2 | 30 in 3 specs | green | clean | passed |
| 9 | 0 | 10 | green | clean | passed |
"""


def test_measured_parser_edge_cases_ac_260_5(tmp_path):  # AC-260.5
    assert (SITE / "scripts" / "measured.mjs").is_file(), "site/scripts/measured.mjs does not exist yet"
    md = tmp_path / "perf.md"
    md.write_text(FIXTURE)
    journeys = {j["journey"]: j for j in measured(md)}
    assert sorted(journeys) == [7, 9], "the 'not comparable' row is skipped"
    assert journeys[7]["minutes"] == 90 and journeys[7]["tokensM"] == 30.5 and journeys[7]["costUsd"] == 20.1
    assert journeys[7]["personMinutes"] == 5 and journeys[7]["criteria"] == 30 and journeys[7]["defects"] == 2
    assert journeys[9]["costUsd"] is None, "a missing value is null"


def test_measure_components_and_the_data_file_are_wired_ac_260_5():  # AC-260.5
    for name in ("Measure", "JourneyTable"):
        assert (SITE / "src" / "components" / f"{name}.astro").is_file(), f"{name}.astro does not exist yet"
    assert "src/data/" in read(SITE / ".gitignore")
    assert "generate-measured.mjs" in read(SITE / "package.json")
    assert (SITE / "scripts" / "generate-measured.mjs").is_file()


@pytest.fixture(scope="module")
def measured_json(tmp_path_factory):
    """Run the real `generate-measured.mjs` in a scratch site over the real record, with a `uv` stub for the count."""
    if not (SITE / "scripts" / "generate-measured.mjs").is_file():
        return None  # the tests below fail with a clear message: a fixture error would hide the missing behaviour
    tmp = tmp_path_factory.mktemp("measured")
    (tmp / "site" / "scripts").mkdir(parents=True)
    for f in (SITE / "scripts").glob("*.mjs"):
        (tmp / "site" / "scripts" / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp / "site" / "package.json").write_text(read(SITE / "package.json"))
    if (SITE / "node_modules").exists():
        (tmp / "site" / "node_modules").symlink_to(SITE / "node_modules")
    for name in ("docs", "tests", "requirements-test.txt"):
        if (ROOT / name).exists():
            (tmp / name).symlink_to(ROOT / name)
    (tmp / "bin").mkdir()
    (tmp / "bin" / "uv").write_text(with_prelude("#!/bin/sh\necho '11873 tests collected in 1.20s'\n"))
    (tmp / "bin" / "uv").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp / 'bin'}:" + os.environ["PATH"]}
    env.pop("CI", None)
    p = subprocess.run(["node", "scripts/generate-measured.mjs"], cwd=tmp / "site", capture_output=True, text=True,
                       env=env, timeout=120)
    if p.returncode != 0:
        return p.stderr
    return json.loads((tmp / "site" / "src" / "data" / "measured.json").read_text(encoding="utf-8"))


def generated_measured(value):
    assert value is not None, "site/scripts/generate-measured.mjs does not exist yet"
    assert isinstance(value, dict), f"generate-measured.mjs failed: {value}"
    return value


def test_measured_data_latest_and_journeys_ac_260_5(measured_json):  # AC-260.5
    measured_json = generated_measured(measured_json)
    numbers = [j["journey"] for j in measured_json["journeys"]]
    assert measured_json["latest"]["journey"] == max(numbers) >= 51
    latest = measured_json["latest"]
    same = next(j for j in measured_json["journeys"] if j["journey"] == latest["journey"])
    assert {k: latest[k] for k in same} == same
    assert latest["parts"] and len(latest["parts"]) == 3
    assert isinstance(latest["date"], str) and isinstance(latest["platform"], str)


def test_measured_data_first_unattended_and_change_ac_260_5(measured_json):  # AC-260.5
    measured_json = generated_measured(measured_json)
    first = measured_json["firstUnattended"]
    assert first["journey"] == 3 and first["minutes"] == 256 and first["tokensM"] == 90.5 and first["defects"] == 15
    latest = measured_json["latest"]
    assert measured_json["change"]["minutesPercent"] == round((latest["minutes"] - 256) / 256 * 100)
    assert measured_json["change"]["tokensPercent"] == round((latest["tokensM"] - 90.5) / 90.5 * 100)


def test_measured_data_test_count_ac_260_5(measured_json):  # AC-260.5
    assert generated_measured(measured_json)["tests"] == {"count": 11873, "atLeast": 11000}


# ---------------- AC-260.6: Proof: measured runs ----------------

PROOF = DOCS / "proof.mdx"


def test_proof_page_has_the_table_latest_journey_and_method_ac_260_6():  # AC-260.6
    text = read(PROOF)
    parts = sections(text)
    assert "<JourneyTable" in parts["Every journey"]
    assert "<Measure" in parts["The latest journey"]
    method = re.sub(r"\s+", " ", parts["Method"]).strip()
    assert 1 <= len(re.findall(r"[.!?](?:\s|$)", method)) <= 5
    assert "/sdlc-foundry/reference/performance/" in text


def test_proof_page_names_no_demo_repository_or_account_ac_260_6():  # AC-260.6
    text = read(PROOF)
    assert not re.search(r"taskboard|demo (repo|org)|ika100|github\.com/", text, re.I)
    assert script("docidentity").count(text, ROOT) == 0
    assert "demo" not in read(SITE / "src" / "components" / "JourneyTable.astro").lower()


# ---------------- AC-260.7: Is it for you? ----------------

def test_fit_page_has_the_five_sections_ac_260_7():  # AC-260.7
    parts = sections(read(DOCS / "fit.md"))
    for heading in ("Who it fits", "Who it does not fit", "What you need", "Honest limits", "Maturity"):
        assert heading in parts and parts[heading].strip(), heading
    maturity = parts["Maturity"].lower()
    assert re.search(r"single[ -]maintainer", maturity) and "non-commercial" in maturity and "best-effort" in maturity
    for heading in ("Who it fits", "Who it does not fit"):
        assert re.search(r"^\s*[-*]\s+\S", parts[heading], re.M), f"'{heading}' holds no list items"


def test_value_page_lost_its_limits_and_links_to_fit_ac_260_7():  # AC-260.7
    assert (DOCS / "fit.md").is_file(), "fit.md does not exist yet"
    text = read(DOCS / "value.md")
    assert "Honest limits" not in sections(text) and not re.search(r"^#+ .*limits", text, re.M | re.I)
    assert "/sdlc-foundry/fit/#honest-limits" in text
    for other in (DOCS / "compare.md", DOCS / "vision" / "index.md", DOCS / "scenarios" / "harden-for-audit.md"):
        assert "value/#honest-limits" not in read(other), other.name


# ---------------- AC-260.8: Security and trust ----------------

def test_trust_page_sections_and_never_list_ac_260_8():  # AC-260.8
    text = read(DOCS / "trust.md")
    parts = sections(text)
    assert list(parts)[:3] == ["What needs your approval", "What the platform never does",
                               "Guard rails a reviewer asks about"]
    approval = parts["What needs your approval"]
    assert re.search(r"^\s*(?:[-*]|\d+\.)\s+\S", approval, re.M) or re.search(r"\]\(/sdlc-foundry/", approval)
    items = [i.lower() for i in re.findall(r"^\s*[-*]\s+(.*(?:\n(?!\s*[-*]\s).+)*)", parts["What the platform never does"], re.M)]
    assert len(items) >= 3
    assert any("outside gitops" in i for i in items), "no item: applies to a cluster outside GitOps"
    assert any(re.search(r"secret", i) and re.search(r"\bgit\b", i) for i in items), "no item: stores a secret in git"
    assert any("telemetry" in i for i in items), "no item: sends telemetry"
    assert "opentelemetry" in text.lower() and "endpoint you configure" in text.lower()
    assert "/sdlc-foundry/fit/#maturity" in text and "/sdlc-foundry/community/security/" in text


def test_trust_guard_rails_each_link_to_a_page_ac_260_8():  # AC-260.8
    parts = sections(read(DOCS / "trust.md"))
    rails = parts["Guard rails a reviewer asks about"]
    items = re.findall(r"^\s*[-*]\s+(.*(?:\n(?!\s*[-*]\s).+)*)", rails, re.M)
    assert len(items) >= 7
    for term in ("locked test", "budget", "digest", "pinned action", "image scan", "sbom", "scrubbed"):
        hit = [i for i in items if term in i.lower()]
        assert hit, term
        assert re.search(r"\]\(/sdlc-foundry/[^)]+\)", hit[0]), f"no link on the '{term}' item"
    slugs = page_slugs()
    for target in re.findall(r"\]\(/sdlc-foundry/([^)#]*)", read(DOCS / "trust.md")):
        slug = target.strip("/")
        assert slug in slugs or slug in redirects() or is_adr(slug) or slug.startswith("img/"), target


# ---------------- AC-260.9: The delivery flow ----------------

FLOW = DOCS / "concepts" / "delivery-flow.md"


def test_delivery_flow_page_has_one_diagram_and_decisions_ac_260_9():  # AC-260.9
    text = read(FLOW)
    images = re.findall(r"!\[([^\]]*)\]\(([^)]*)\)", text)
    assert len(images) == 1
    alt, target = images[0]
    assert target == "/sdlc-foundry/img/diagrams/delivery-flow.svg" and len(alt.split()) >= 4
    assert "Decisions that stay with you" in sections(text)


def test_delivery_flow_svg_follows_the_diagram_rules_ac_260_9():  # AC-260.9
    svg = read(ROOT / "docs" / "img" / "diagrams" / "delivery-flow.svg")
    assert svg.count("<style") == 1 and "dg-" in svg
    rest = re.sub(r"var\(--sl-color-[\w-]+,\s*#[0-9a-fA-F]{3,8}\)", "", svg)
    assert svg != rest
    # colours only in colour contexts (fill, stroke, color, stop-color, background), never a bare hex; ids are no colours
    plain = re.sub(r"url\(#[^)]*\)", "", rest)
    for m in re.finditer(r"""(?:fill|stroke|(?<![\w-])color|stop-color|background(?:-color)?)\s*[:=]\s*["']?([^;"'}]+)""",
                         plain):
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(", m.group(1)), m.group(0)
    assert re.search(r"!\[[^\]]+\]\(/sdlc-foundry/img/diagrams/delivery-flow\.svg\)", read(FLOW))
    tag = re.search(r"<svg\b[^>]*>", svg).group(0)
    assert "viewBox" in tag and not re.search(r"\s(width|height)=", tag)
    assert not re.search(r"<script|@import|https?://(?!www\.w3\.org/)", svg)


def test_merging_guide_links_to_the_flow_instead_of_repeating_ac_260_9():  # AC-260.9
    text = read(ROOT / "docs" / "auto-merge.md")
    assert "## In short" not in text
    assert "/sdlc-foundry/concepts/delivery-flow/" in text
    assert "## 1. When the platform merges on its own" in text and "## 2. The main flow" in text


# ---------------- AC-260.10: reference pages ----------------

def lib_call(fn, text):
    code = ("import {" + fn + " as f} from '" + (SITE / "scripts" / "lib.mjs").as_uri() + "';"
            "process.stdout.write(String(f(process.argv[1])));")
    p = subprocess.run(["node", "--input-type=module", "-e", code, text], cwd=SITE, capture_output=True, text=True,
                       timeout=60)
    assert p.returncode == 0, p.stderr
    return p.stdout


@pytest.mark.parametrize("text", [
    "scale (spec 121: the major version stays)",
    "an events API (spec 119: ships later)",
    "removed (none since spec 119)",
    "specs 119 and 121 changed it; see AC-119.3",
])
def test_plain_text_removes_spec_numbers_ac_260_10(text):  # AC-260.10
    out = lib_call("plainText", text)
    assert not re.search(r"\bspecs? \d{2,3}\b|\bAC-\d+\.\d+", out), out
    assert "()" not in out and "( )" not in out
    assert len(out.strip()) > 3


def py_list(name):
    """The strings of a `NAME = [...]` key list of the renderer."""
    m = re.search(rf"^{name} = \[(.*?)\]\s*(?:#.*)?$", read(ROOT / "templates" / "system" / "scripts" / "render.py"),
                  re.M)
    assert m, name
    return re.findall(r'"([^"]+)"', m.group(1))


@pytest.fixture(scope="module")
def generated_reference(tmp_path_factory):
    """Run the real generator in a scratch copy of the site, with a `uv` stub (the help output is not under test).

    The generator imports the site's `yaml` package. Without `npm ci` in `site/`, a small stand-in that parses with
    PyYAML is used, so the test needs no site install."""
    tmp = tmp_path_factory.mktemp("reference")
    (tmp / "site" / "scripts").mkdir(parents=True)
    for f in (SITE / "scripts").glob("*.mjs"):
        (tmp / "site" / "scripts" / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp / "site" / "package.json").write_text(read(SITE / "package.json"))
    if (SITE / "node_modules" / "yaml").is_dir():
        (tmp / "site" / "node_modules").symlink_to(SITE / "node_modules")
    else:
        shim = tmp / "site" / "node_modules" / "yaml"
        shim.mkdir(parents=True)
        (shim / "package.json").write_text('{"name": "yaml", "type": "module", "main": "index.js"}')
        (shim / "index.js").write_text(
            "import { spawnSync } from 'node:child_process';\n"
            "const parse = (text) => JSON.parse(spawnSync(process.env.PYYAML_PYTHON, ['-c',"
            " 'import sys, json, yaml; print(json.dumps(yaml.safe_load(sys.stdin.read()), default=str))'],"
            " { input: text, encoding: 'utf8' }).stdout);\n"
            "export default { parse };\nexport { parse };\n")
    for name in ("plugins", "templates", "shapes.yml", "scripts", "docs", ".claude-plugin"):
        if (ROOT / name).exists():
            (tmp / name).symlink_to(ROOT / name)
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    (bin_dir / "uv").write_text(with_prelude("#!/bin/sh\necho 'usage: stub'\n"))
    (bin_dir / "uv").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:" + os.environ["PATH"], "PYYAML_PYTHON": sys.executable}
    p = subprocess.run(["node", "scripts/generate-reference.mjs"], cwd=tmp / "site", capture_output=True, text=True,
                       env=env, timeout=120)
    assert p.returncode == 0, p.stderr
    return tmp / "site" / "src" / "content" / "docs" / "reference"


def headings(text, level):
    return [h.strip().strip("`") for h in re.findall(rf"^{'#' * level} (.+)$", text, re.M)]


def test_generated_configuration_page_has_a_heading_per_key_ac_260_10(generated_reference):  # AC-260.10
    text = (generated_reference / "configuration.md").read_text(encoding="utf-8")
    top = headings(text, 2)
    for key in py_list("TOP_KEYS"):
        assert key in top, f"no '## {key}' heading"
    nested = headings(text, 3)
    for path in ("environments.<env>.host", "environments.<env>.backup", "components.<component>.port",
                 "components.<component>.replicas"):
        assert path in nested, f"no '### {path}' heading"
    assert not re.search(r"\bspecs? \d{2,3}\b|\bAC-\d+\.\d+", text)


def test_generated_cplat_page_has_a_heading_per_command_ac_260_10(generated_reference):  # AC-260.10
    text = (generated_reference / "cplat.md").read_text(encoding="utf-8")
    shown = headings(text, 2)
    usage = re.search(r'"""([\s\S]*?)"""', read(ROOT / "scripts" / "cplat" / "cplat.py")).group(1)
    firsts = set(re.findall(r"^ {2}cplat ([a-z-]+)", usage, re.M))
    assert firsts
    for first in firsts:
        assert any(h == f"cplat {first}" or h.startswith(f"cplat {first} ") for h in shown), f"no heading for cplat {first}"
    assert not re.search(r"\bspecs? \d{2,3}\b|\bAC-\d+\.\d+", text)


def reference_check(tmp_path, args):
    root = mini_root(tmp_path)
    ref = root / "site" / "src" / "content" / "docs" / "reference"
    ref.mkdir(parents=True)
    (root / "site" / "scripts" / "generate-reference.mjs").write_text("write('configuration.md', 'x')\n")
    (ref / "configuration.md").write_text(
        "---\ntitle: Configuration\n---\n\nThe keys of the file.\n\n## scale\n\nSets the size (spec 143).\n")
    return check(root, *args)


def test_reference_pages_are_in_plain_language_scope_ac_260_10(tmp_path):  # AC-260.10
    code, out = reference_check(tmp_path, ["--generated"])
    assert code != 0
    assert "site/src/content/docs/reference/configuration.md:" in out
    assert "'spec 143' on a reader page: move it to a closing Background section" in out


def test_check_docs_plain_scope_lists_reference_and_new_pages_ac_260_10():  # AC-260.10
    text = read(ROOT / "scripts" / "check-docs.py")
    plain = text.split("PLAIN = [")[1].split("]")[0]
    for entry in ("site/src/content/docs/reference", "site/src/content/docs/proof.mdx",
                  "site/src/content/docs/fit.md", "site/src/content/docs/trust.md"):
        assert re.search(rf"""["']{re.escape(entry)}["']""", plain), entry
    assert "check-docs.py --generated" in read(ROOT / ".github" / "workflows" / "ci.yml")


# ---------------- AC-260.11: the Reference group ----------------

def test_reference_pages_come_from_their_docs_files_ac_260_11():  # AC-260.11
    pairs = sync_pairs()
    assert pairs.get("docs/DOMAIN-MODEL.md") == "reference/domain-model"
    assert pairs.get("docs/run-records.md") == "reference/run-records"
    assert (ROOT / "docs" / "run-records.md").is_file()
    assert "reference/shapes" in slugs_of(group("Reference")["items"])


def test_concept_pages_link_to_the_reference_pages_ac_260_11():  # AC-260.11
    shapes = read(DOCS / "concepts" / "shapes.md")
    assert "/sdlc-foundry/reference/shapes/" in shapes
    assert "<!-- generated: shapes -->\n" not in shapes, "the generated table region stays only on the Shapes page"
    assert len(re.findall(r"^\|.*\|\s*$", shapes, re.M)) < 3
    domain = read(DOCS / "concepts" / "domain-model.md")
    assert "/sdlc-foundry/reference/domain-model/" in domain and "/sdlc-foundry/guides/domain-model/" not in domain


def test_run_records_page_holds_the_split_sections_ac_260_11():  # AC-260.11
    parts = sections(read(ROOT / "docs" / "run-records.md"))
    for heading in ("Run records", "Budgets and repeated failures", "Failure summaries"):
        assert heading in parts, heading


# ---------------- AC-260.12: splits and page length ----------------

def test_unattended_delivery_is_a_setup_guide_ac_260_12():  # AC-260.12
    for name in ("run-records", "run-gates", "live-usage"):
        assert (ROOT / "docs" / f"{name}.md").is_file(), f"docs/{name}.md does not exist yet"
    parts = sections(read(ROOT / "docs" / "unattended-delivery.md"))
    for moved in ("Run records", "Budgets and repeated failures", "Live usage in Grafana (optional)",
                  "Deploy gate", "Failure summaries"):
        assert moved not in parts, moved
    assert "Run it without a terminal session" in parts and "One GitHub App instead of personal tokens" in parts
    gates = sections(read(ROOT / "docs" / "run-gates.md"))
    assert "Deploy gate" in gates and "Smoke in dev" in gates
    assert "Live usage in Grafana (optional)" in sections(read(ROOT / "docs" / "live-usage.md")) or \
        "Live usage in Grafana" in "".join(sections(read(ROOT / "docs" / "live-usage.md")))


def test_adopting_is_split_in_three_pages_ac_260_12():  # AC-260.12
    pairs = sync_pairs()
    assert pairs.get("docs/migrating-from-4x.md") == "guides/migrate-from-4x"
    assert pairs.get("docs/troubleshooting.md") == "guides/troubleshooting"
    adopting = read(ROOT / "docs" / "ADOPTING.md")
    assert "Existing repo (migration)" in sections(adopting)
    assert not any(h.startswith(("Migrating from 4.x", "Troubleshooting", "Unattended runs")) for h in sections(adopting))
    assert "### What moved where" in read(ROOT / "docs" / "migrating-from-4x.md")
    assert "Troubleshooting" in read(ROOT / "docs" / "troubleshooting.md")


@pytest.mark.parametrize("paragraphs,rel,limit", [
    (60, "docs/page.md", 2500),
    (16, "site/src/content/docs/index.mdx", 600),
])
def test_length_rule_counts_prose_words_ac_260_12(tmp_path, paragraphs, rel, limit):  # AC-260.12
    docprose = script("docprose")
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "STYLE-GUIDE.md").write_text(STYLE)
    (root / "docs" / "GLOSSARY.md").write_text(GLOSSARY)
    page = root / rel
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(prose_page(paragraphs))
    found = [t for _, t in docprose.check_prose(page, rel, root) if "words of prose" in t]
    assert len(found) == 1 and re.fullmatch(
        rf"{re.escape(rel)}:1: page has \d+ words of prose \(at most {limit}\)", found[0]), found


def test_length_rule_ignores_code_and_tables_ac_260_12(tmp_path):  # AC-260.12
    docprose = script("docprose")
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "STYLE-GUIDE.md").write_text(STYLE)
    (root / "docs" / "GLOSSARY.md").write_text(GLOSSARY)
    page = root / "docs" / "page.md"
    page.write_text(prose_page(20, fence="\n\n```text\n" + "word " * 3000 + "\n```\n"))
    probe = docprose.check_prose(page, "docs/page.md", root)
    assert not [t for _, t in probe if "words of prose" in t]
    table = "\n\n| Name | Meaning |\n|---|---|\n" + "| alpha beta gamma delta | epsilon zeta eta theta |\n" * 400
    page.write_text(prose_page(20, fence=table))
    assert not [t for _, t in docprose.check_prose(page, "docs/page.md", root) if "words of prose" in t]
    # the rule exists: the same page with the words as prose fails
    page.write_text(prose_page(60))
    assert [t for _, t in docprose.check_prose(page, "docs/page.md", root) if "words of prose" in t]


def test_check_docs_reports_a_long_page_with_its_count_ac_260_12(tmp_path):  # AC-260.12
    root = mini_root(tmp_path)
    (root / "docs" / "STYLE-GUIDE.md").write_text(STYLE)
    (root / "docs" / "GLOSSARY.md").write_text(GLOSSARY)
    write_page(root, prose_page(60))
    code, out = check(root, "--strict", "docs/page.md")
    assert code != 0
    assert re.search(r"docs/page\.md:1: page has \d{4} words of prose \(at most 2500\)", out), out


def test_no_reader_page_is_over_the_limit_ac_260_12():  # AC-260.12
    docprose, docsamples = script("docprose"), script("docsamples")
    problems = []
    for page in docsamples.reader_pages(ROOT):
        rel = page.relative_to(ROOT).as_posix()
        if rel in ("docs/PERFORMANCE.md", "docs/BASELINES.md") or rel.startswith("site/src/content/docs/reference/"):
            continue
        problems += [t for _, t in docprose.check_prose(page, rel, ROOT) if "words of prose" in t]
    assert problems == []
    style = read(ROOT / "docs" / "STYLE-GUIDE.md")
    assert "2,500" in style and "600" in style


# ---------------- AC-260.13: one canonical page each ----------------

def test_duplicate_pages_are_removed_and_redirected_ac_260_13():  # AC-260.13
    assert not (DOCS / "scenarios" / "ship-a-product.md").exists()
    assert not (ROOT / "docs" / "autonomy-levels.md").exists()
    moved = redirects()
    assert moved["scenarios/ship-a-system"] == "guides/user-journey"
    assert moved["guides/autonomy-levels"] == "compare"
    assert moved["guides/domain-model"] == "reference/domain-model"
    slugs = set(sync_pairs().values())
    assert not slugs & {"guides/autonomy-levels", "guides/domain-model"}


def test_autonomy_comparison_lives_in_compare_ac_260_13():  # AC-260.13
    assert "Autonomy compared" in sections(read(DOCS / "compare.md"))
    for path in (ROOT / "README.md", ROOT / "docs" / "autonomy.md"):
        assert "autonomy-levels.md" not in read(path), path.name


def test_changelog_entry_for_the_docs_structure_ac_260_13():  # AC-260.13
    assert changelog_entry("260-client-facing-docs-site-structure")


# ---------------- AC-260.14: Watch a real run stays byte-identical ----------------

def test_watch_a_real_run_is_byte_identical_ac_260_14():  # AC-260.14
    now = (ROOT / WATCH).read_bytes()
    assert hashlib.sha256(now).hexdigest() == WATCH_SHA256
    # only its sidebar place may change: it stays in exactly one group, which the nav rule checks
    assert [p for p in script("docnav").check_nav(ROOT) if "get-started/watch-a-run" in p] == []


# ---------------- AC-260.15: identity and style on changed pages ----------------

def identity_root(tmp_path, baseline):
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"owner": {"name": "Zed Example", "email": "zed@example.org"}}))
    (root / "scripts" / "docs-identity-baseline.json").write_text(json.dumps(baseline))
    return root


def test_identity_count_finds_home_paths_and_the_owner_ac_260_15(tmp_path):  # AC-260.15
    docidentity = script("docidentity")
    root = identity_root(tmp_path, {})
    assert docidentity.count("A clean page about runs.", root) == 0
    assert docidentity.count("See /Users/alice/dev for it.", root) == 1
    assert docidentity.count("Written by Zed Example. Mail zed@example.org. Path /home/bob/x.", root) == 3


def test_identity_check_fails_a_page_above_its_baseline_ac_260_15(tmp_path):  # AC-260.15
    docidentity = script("docidentity")
    root = identity_root(tmp_path, {"docs/old.md": 1, "docs/new.md": 0})
    old, new, gone = root / "docs" / "old.md", root / "docs" / "new.md", root / "docs" / "gone.md"
    old.write_text("Path /Users/alice/dev once.\n")
    new.write_text("Path /Users/alice/dev now.\n")
    problems = docidentity.check(root, [old, new])
    assert problems == ["docs/new.md: 1 mention(s) of the maintainer's account, organisation or home path "
                        "(0 before this change)"]
    assert docidentity.check(root, [gone]) == []


def test_identity_rule_runs_in_check_docs_ac_260_15(tmp_path):  # AC-260.15
    root = mini_root(tmp_path)
    (root / "scripts" / "docs-identity-baseline.json").write_text(json.dumps({"docs/page.md": 0}))
    write_page(root, "# Page\n\nThis page shows a path /Users/alice/dev here.\n")
    code, out = check(root)
    assert code != 0 and "mention(s) of the maintainer's account, organisation or home path" in out


def test_real_reader_pages_stay_within_the_identity_baseline_ac_260_15():  # AC-260.15
    docidentity, docsamples = script("docidentity"), script("docsamples")
    baseline = json.loads(read(ROOT / "scripts" / "docs-identity-baseline.json"))
    assert baseline and all(isinstance(v, int) for v in baseline.values())
    assert docidentity.check(ROOT, docsamples.reader_pages(ROOT)) == []


NEW_PAGES = [
    "site/src/content/docs/fit.md", "site/src/content/docs/trust.md", "site/src/content/docs/proof.mdx",
    "site/src/content/docs/concepts/delivery-flow.md", "docs/run-records.md", "docs/run-gates.md",
    "docs/live-usage.md", "docs/migrating-from-4x.md", "docs/troubleshooting.md",
]


def test_new_pages_pass_every_style_rule_ac_260_15():  # AC-260.15
    missing = [p for p in NEW_PAGES if not (ROOT / p).is_file()]
    assert not missing, f"pages do not exist yet: {missing}"
    p = subprocess.run([sys.executable, "scripts/check-docs.py", "--strict", *NEW_PAGES,
                        "site/src/content/docs/index.mdx"], cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr


CHANGED_PAGES = [
    "site/src/content/docs/value.md", "site/src/content/docs/compare.md", "docs/auto-merge.md", "docs/ADOPTING.md",
    "docs/unattended-delivery.md", "site/src/content/docs/concepts/shapes.md",
]


def bare_commands(text):
    """`cplat <noun> ...` written in prose outside code spans, fences, links and comments."""
    prose = re.sub(r"```.*?```|~~~.*?~~~", " ", text, flags=re.S)
    prose = re.sub(r"`[^`\n]+`", " ", prose)
    prose = re.sub(r"\[[^\]]*\]\([^)]*\)|<!--.*?-->", " ", prose, flags=re.S)
    return re.findall(rf"\bcplat (?:{CLI_NOUNS})\b[\w -]*", prose)


@pytest.mark.parametrize("rel", NEW_PAGES)
def test_new_pages_name_commands_as_code_ac_260_15(rel):  # AC-260.15
    assert not bare_commands(read(ROOT / rel)), f"{rel}: a cplat command in prose is not code"


def test_changed_pages_add_no_command_outside_code_ac_260_15():  # AC-260.15
    missing = [p for p in NEW_PAGES if not (ROOT / p).is_file()]
    assert not missing, f"pages do not exist yet: {missing}"
    for rel in CHANGED_PAGES:
        if not (ROOT / rel).is_file():
            continue
        before = subprocess.run(["git", "show", f"{SPEC_START_COMMIT}:{rel}"], cwd=ROOT, capture_output=True, text=True)
        old = bare_commands(before.stdout) if before.returncode == 0 else []
        new = [c for c in bare_commands(read(ROOT / rel)) if c not in old]
        assert not new, f"{rel}: new command(s) in prose, not code: {new}"
