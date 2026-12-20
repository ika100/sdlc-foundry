"""Spec 225 (PR 3): the look of the docs site and the media rule (AC-225.9 to AC-225.12).

Pure Node scripts of the site (`lib.mjs` transforms, `contrast.mjs`, `check-dist.mjs` on a fixture dist folder, the
rehype plugin) run with `node` directly, so no test needs the Astro build. The media rule runs through
`scripts/check-docs.py` in a scratch repository root, like the other 225 tests.
"""
import gzip
import json
import re
import shutil
import subprocess
import sys

import pytest
import yaml

from changelog_support import changelog_entry
from system_fixtures import ROOT
from test_225_doc_samples import SPEC, check, mini_root, write_page

SITE = ROOT / "site"
DOCS = SITE / "src" / "content" / "docs"
DIAGRAMS = {"agents": "sdlc-loop", "gitops-model": "gitops-promotion", "environments": "environments",
            "domain-model": "domain-model"}


def node(script, *args, cwd=SITE):
    p = subprocess.run(["node", "--input-type=module", "-e", script, *args], cwd=cwd, capture_output=True, text=True,
                       timeout=60)
    return p.returncode, p.stdout, p.stderr


def lib_call(fn, text):
    """Call one `lib.mjs` function on `text` and return its result as a string."""
    code, out, err = node(
        "import {" + fn + " as f} from '" + (SITE / "scripts" / "lib.mjs").as_posix() + "';"
        "const r = f(process.argv[1]); process.stdout.write(typeof r === 'string' ? r : JSON.stringify(r));", text)
    assert code == 0, f"{fn} failed: {err}"
    return out


def read(path):
    assert path.is_file(), f"{path.relative_to(ROOT)} does not exist yet"
    return path.read_text(encoding="utf-8")


def front_matter(path):
    return yaml.safe_load(read(path).split("---")[1])


# ---------------- AC-225.9: steps, asides, tabs, landing ----------------

def test_alerts_become_starlight_asides_ac_225_9():  # AC-225.9
    for alert, aside in (("NOTE", "note"), ("TIP", "tip"), ("WARNING", "caution"), ("CAUTION", "danger")):
        out = lib_call("alertsToAsides", f"> [!{alert}]\n> Read this first.\n\nAfter.\n")
        assert f":::{aside}" in out and "Read this first." in out and f"[!{alert}]" not in out
        assert out.count(":::") == 2 and "After." in out


def test_steps_region_becomes_steps_component_ac_225_9():  # AC-225.9
    out = lib_call("regionsToMdx", "<!-- steps -->\n1. First.\n2. Second.\n<!-- /steps -->\n")
    assert "<Steps>" in out and "</Steps>" in out and "1. First." in out
    assert re.search(r"^import \{[^}]*\bSteps\b[^}]*\} from '@astrojs/starlight/components';?$", out, re.M)
    assert "<!--" not in out


def test_tabs_region_becomes_tabs_and_tabitems_ac_225_9():  # AC-225.9
    md = "<!-- tabs -->\n<!-- tab: macOS -->\n\n```bash\nbrew install x\n```\n\n<!-- tab: Linux -->\n\ncurl x\n<!-- /tabs -->\n"
    out = lib_call("regionsToMdx", md)
    assert "<Tabs>" in out and "</Tabs>" in out
    assert '<TabItem label="macOS">' in out and '<TabItem label="Linux">' in out and out.count("</TabItem>") == 2
    assert re.search(r"^import \{[^}]*\bTabs\b[^}]*\bTabItem\b[^}]*\} from '@astrojs/starlight/components'", out, re.M)


def test_regions_to_mdx_comments_and_escaping_ac_225_9():  # AC-225.9
    md = ("<!-- sample: fast -->\n```bash\necho {x} <y>\n```\n\n<!-- note to editors -->\n"
          "Use {braces} and a < sign, plus `{inline}` code.\n")
    out = lib_call("regionsToMdx", md)
    assert "{/* sample: fast */}" in out and "{/* note to editors */}" in out and "<!--" not in out
    assert "echo {x} <y>" in out and "`{inline}`" in out  # code stays verbatim
    prose = next(line for line in out.splitlines() if line.startswith("Use "))
    assert "{braces}" not in prose and "braces" in prose and " < " not in prose


def test_quickstart_has_steps_tabs_and_asides_ac_225_9():  # AC-225.9
    text = read(ROOT / "docs" / "QUICKSTART.md")
    assert "<!-- steps -->" in text and "<!-- /steps -->" in text
    assert "<!-- tabs -->" in text and "<!-- /tabs -->" in text
    assert "<!-- tab: macOS -->" in text and "<!-- tab: Linux -->" in text
    for alert in ("NOTE", "WARNING", "TIP"):
        assert f"> [!{alert}]" in text, alert


def test_sync_writes_the_quickstart_as_mdx_ac_225_9():  # AC-225.9
    sync = read(SITE / "scripts" / "sync-docs.mjs")
    assert "regionsToMdx" in sync and "alertsToAsides" in sync and ".mdx" in sync
    assert "src/content/docs/get-started.mdx" in read(SITE / ".gitignore").splitlines()


def test_local_cluster_page_uses_starlight_components_ac_225_9():  # AC-225.9
    assert not (DOCS / "get-started" / "local-cluster.md").exists()
    text = read(DOCS / "get-started" / "local-cluster.mdx")
    assert "<Steps>" in text and "<Tabs>" in text and "<TabItem" in text
    assert re.search(r"^:::(note|caution|tip|danger)", text, re.M)
    assert "@astrojs/starlight/components" in text
    assert 'label="macOS"' in text and 'label="Linux"' in text


def test_landing_has_three_actions_and_no_cards_ac_260_4():  # AC-260.4 supersedes AC-225.9's one action and four cards
    index = DOCS / "index.mdx"
    actions = front_matter(index)["hero"]["actions"]
    assert [a["link"] for a in actions] == [
        "/sdlc-foundry/get-started/", "/sdlc-foundry/proof/", "/sdlc-foundry/fit/"]  # AC-161.9: Quickstart first
    assert "<LinkCard" not in read(index).split("---", 2)[2]


# ---------------- AC-225.10: diagrams and no third-party request ----------------

def diagram(name):
    return read(ROOT / "docs" / "img" / "diagrams" / f"{name}.svg")


def test_diagram_svgs_use_theme_colours_only_ac_225_10():  # AC-225.10
    for name in DIAGRAMS.values():
        svg = diagram(name)
        assert svg.count("<style") == 1 and "dg-" in svg, name
        rest = re.sub(r"var\(--sl-color-[\w-]+,\s*#[0-9a-fA-F]{3,8}\)", "", svg)
        assert svg != rest, f"{name}: no var(--sl-color-*, #hex) colour"
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", rest), f"{name}: colour outside a theme variable"


def test_diagram_svgs_are_self_contained_and_scale_ac_225_10():  # AC-225.10
    for name in DIAGRAMS.values():
        svg = diagram(name)
        assert not re.search(r"<script|@import|https?://(?!www\.w3\.org/)|xlink:href=\"(?!#)|\bhref=\"(?!#)", svg), name
        tag = re.search(r"<svg\b[^>]*>", svg).group(0)
        assert "viewBox=" in tag and not re.search(r"\b(width|height)=\"\d", tag), name


def test_concept_pages_show_their_diagram_with_alt_text_ac_225_10():  # AC-225.10
    for page, name in DIAGRAMS.items():
        text = read(DOCS / "concepts" / f"{page}.md")
        found = re.findall(rf"!\[([^\]]+)\]\(/sdlc-foundry/img/diagrams/{name}\.svg\)", text)
        assert len(found) == 1 and len(found[0].split()) >= 4, f"{page}: one diagram with alt text"
    assert "```mermaid" not in read(DOCS / "concepts" / "gitops-model.md")


@pytest.mark.skipif(not (SITE / "node_modules" / "satteri").is_dir(), reason="site/node_modules is not installed")
def test_rehype_plugin_inlines_a_diagram_ac_225_10():  # AC-225.10
    plugin = (SITE / "src" / "plugins" / "rehype-inline-diagrams.mjs").as_posix()
    script = ("import {markdownToHtml} from 'satteri'; import {satteriInlineDiagrams as p} from '" + plugin + "';"
              "const run = (src) => markdownToHtml('![The loop in four steps](' + src + ')', {hastPlugins: [p]});"
              "const ok = await run('/sdlc-foundry/img/diagrams/sdlc-loop.svg');"
              "let threw = false; try { await run('/sdlc-foundry/img/diagrams/nope.svg'); } catch { threw = true; }"
              "console.log(JSON.stringify({html: typeof ok === 'string' ? ok : ok.html, threw}));")
    code, out, err = node(script)
    assert code == 0, err
    res = json.loads(out.strip().splitlines()[-1])
    assert "<img" not in res["html"]
    assert '<svg role="img" aria-label="The loop in four steps"' in res["html"]
    assert "<title>The loop in four steps</title>" in res["html"]
    assert res["threw"] is True, "a missing diagram file must throw"


def test_astro_config_wires_the_inline_diagram_plugin_ac_225_10():  # AC-225.10
    config = read(SITE / "astro.config.mjs")
    assert (SITE / "src" / "plugins" / "rehype-inline-diagrams.mjs").is_file()
    assert re.search(r"satteri\(\{[^}]*hastPlugins:\s*\[[^\]]*satteriInlineDiagrams", config, re.S)
    assert "rehypePlugins" not in config


COPY = '<div class="copy"><button title="Copy to clipboard" data-copied="Copied!"></button></div>'
CODE = f'<div class="expressive-code"><figure class="frame"><pre data-language="bash"><code>x</code></pre>{COPY}</figure></div>'


def dist(tmp_path, body="", extra=None):
    d = tmp_path / "site" / "dist"
    d.mkdir(parents=True)
    page = ('<html><head><link rel="canonical" href="https://ika100.github.io/sdlc-foundry/">'
            '<link rel="alternate" href="https://example.com/feed.xml"><link rel="sitemap" href="/sitemap-index.xml">'
            f'<link rel="stylesheet" href="/sdlc-foundry/_astro/a.css"></head><body>{CODE}{body}</body></html>')
    (d / "index.html").write_text(page)
    # check-dist also wants every URL the site served before spec 260 (AC-260.3); these tests are about other rules
    recorded = SITE / "tests" / "urls-before.txt"
    for url in recorded.read_text().split() if recorded.is_file() else []:
        target = d / url.removeprefix("/sdlc-foundry/").strip("/") / "index.html"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(page.replace(body, "") if body else page)
    for name, text in (extra or {}).items():
        (d / name).parent.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(text)
    return d


def check_dist(d):
    p = subprocess.run(["node", str(SITE / "scripts" / "check-dist.mjs"), str(d)], capture_output=True, text=True,
                       timeout=60)
    lines = (p.stdout + p.stderr).strip().splitlines()
    return p.returncode, lines


def test_check_dist_passes_a_clean_site_ac_225_10():  # AC-225.10
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as t:
        d = dist(Path(t), '<img src="https://ika100.github.io/sdlc-foundry/img/a.png" alt="a"><script src="/sdlc-foundry/a.js"></script>',
                 {"_astro/a.css": "a{background:url(/sdlc-foundry/x.png)}", "_astro/a.js": "import './b.js'"})
        code, lines = check_dist(d)
    assert code == 0 and re.fullmatch(r"OK: \d+ pages?, no third-party request", lines[-1]), lines


THIRD_PARTY = [
    ("script", '<script src="https://cdn.example.com/a.js"></script>', "https://cdn.example.com/a.js"),
    ("stylesheet", '<link rel="stylesheet" href="https://fonts.example.com/a.css">', "https://fonts.example.com/a.css"),
    ("preload-font", '<link rel="preload" as="font" href="https://fonts.example.com/f.woff2">', "https://fonts.example.com/f.woff2"),
    ("img", '<img src="https://img.example.com/a.png" alt="a">', "https://img.example.com/a.png"),
    ("srcset", '<img srcset="https://img.example.com/b.png 2x" src="/a.png" alt="a">', "https://img.example.com/b.png"),
    ("source", '<picture><source srcset="https://img.example.com/c.webp"></picture>', "https://img.example.com/c.webp"),
    ("video-poster", '<video poster="https://img.example.com/p.jpg"></video>', "https://img.example.com/p.jpg"),
    ("iframe", '<iframe src="https://embed.example.com/x"></iframe>', "https://embed.example.com/x"),
    ("object", '<object data="https://embed.example.com/o"></object>', "https://embed.example.com/o"),
    ("embed", '<embed src="https://embed.example.com/e">', "https://embed.example.com/e"),
    ("protocol-relative", '<script src="//cdn.example.com/p.js"></script>', "//cdn.example.com/p.js"),
    ("style-tag", '<style>@import url("https://fonts.example.com/s.css");</style>', "https://fonts.example.com/s.css"),
]


@pytest.mark.parametrize("body,url", [(b, u) for _, b, u in THIRD_PARTY], ids=[n for n, _, _ in THIRD_PARTY])
def test_check_dist_fails_a_third_party_request_ac_225_10(tmp_path, body, url):  # AC-225.10
    code, lines = check_dist(dist(tmp_path, body))
    assert code == 1
    assert any(re.search(rf"index\.html: third-party request {re.escape(url)}$", line) for line in lines), lines
    assert re.fullmatch(r"FAIL: \d+ problem\(s\)", lines[-1]), lines


@pytest.mark.parametrize("name,text,url", [
    ("css-url", "a{background:url(https://img.example.com/b.png)}", "https://img.example.com/b.png"),
    ("css-import", "@import 'https://fonts.example.com/f.css';", "https://fonts.example.com/f.css"),
    ("js-import", 'import("https://cdn.example.com/m.js")', "https://cdn.example.com/m.js"),
    ("js-from", 'import x from "https://cdn.example.com/n.js";', "https://cdn.example.com/n.js"),
])
def test_check_dist_fails_a_request_in_an_asset_ac_225_10(tmp_path, name, text, url):  # AC-225.10
    ext = "css" if name.startswith("css") else "js"
    code, lines = check_dist(dist(tmp_path, extra={f"_astro/x.{ext}": text}))
    assert code == 1
    assert any(re.search(rf"x\.{ext}: third-party request {re.escape(url)}$", line) for line in lines), lines


def test_ci_and_pages_run_check_dist_after_the_build_ac_225_10():  # AC-225.10
    assert '"check-dist": "node scripts/check-dist.mjs"' in read(SITE / "package.json").replace("'", '"')
    pages = read(ROOT / ".github" / "workflows" / "pages.yml")
    assert pages.index("npm run check-dist") > pages.index("npm run build")
    ci = read(ROOT / ".github" / "workflows" / "ci.yml")
    assert ci.index("npm run check-dist") > ci.index("Build the site")


# ---------------- AC-225.11: contrast, fonts, code blocks ----------------

CSS = """:root {
  --sl-color-bg: #000000; --sl-color-text: #ffffff; --sl-color-white: #ffffff; --sl-color-text-accent: #ffffff;
  --code-fg: #ffffff; --code-bg: #000000; --sl-color-bg-inline-code: #000000;
}
:root[data-theme='light'] {
  --sl-color-bg: #ffffff; --sl-color-text: #000000; --sl-color-white: #000000; --sl-color-text-accent: #000000;
  --code-fg: #000000; --code-bg: #ffffff; --sl-color-bg-inline-code: #ffffff;
}
"""


def contrast(css):
    """themePairs(css) with every pair's ratio: a list of {fg, bg, min, ratio}, whatever the nesting of the result."""
    script = ("import {ratio, themePairs} from '" + (SITE / "scripts" / "contrast.mjs").as_posix() + "';"
              "const leaves = []; const walk = (x) => { if (Array.isArray(x) && x.length >= 3 && typeof x[0] === 'string' "
              "&& x[0].startsWith('#')) leaves.push({fg: x[0], bg: x[1], min: x[2]}); else if (Array.isArray(x)) x.forEach(walk); "
              "else if (x && typeof x === 'object') { if (x.fg && x.bg) leaves.push({fg: x.fg, bg: x.bg, min: x.min}); "
              "else Object.values(x).forEach(walk); } };"
              "walk(themePairs(process.argv[1]));"
              "console.log(JSON.stringify(leaves.map((l) => ({...l, ratio: ratio(l.fg, l.bg)}))));")
    return node(script, css)


def test_contrast_ratio_known_values_ac_225_11():  # AC-225.11
    code, out, err = node("import {ratio} from '" + (SITE / "scripts" / "contrast.mjs").as_posix() + "';"
                          "console.log(JSON.stringify([ratio('#000000','#ffffff'), ratio('#ffffff','#000000'), ratio('#4f46e5','#4f46e5')]));")
    assert code == 0, err
    a, b, c = json.loads(out)
    assert round(a, 2) == 21 and round(b, 2) == 21 and round(c, 2) == 1


def test_theme_pairs_reads_both_theme_blocks_ac_225_11():  # AC-225.11
    css = (CSS.replace("--sl-color-text-accent: #000000", "--sl-color-text-accent: #bbbbbb")
           .replace("--sl-color-text-accent: #ffffff", "--sl-color-text-accent: #cccccc")
           .replace("--code-bg: #000000", "--code-bg: #111111").replace("--sl-color-white: #ffffff", "--sl-color-white: #eeeeee"))
    script = ("import {ratio, themePairs} from '" + (SITE / "scripts" / "contrast.mjs").as_posix() + "';"
              "console.log(JSON.stringify(themePairs(process.argv[1]).map((p) => ({...p, ratio: ratio(p.fg, p.bg)}))));")
    code, out, err = node(script, css)
    assert code == 0, err
    pairs = json.loads(out)
    assert len(pairs) == 10
    assert {(p["theme"], p["name"]) for p in pairs} == {(t, n) for t in ("dark", "light")
                                                         for n in ("text", "link", "inline-code", "code", "heading")}
    assert all(p["min"] == (3 if p["name"] == "heading" else 4.5) for p in pairs)
    link = next(p for p in pairs if (p["theme"], p["name"]) == ("light", "link"))
    assert (link["fg"].lower(), link["bg"].lower()) == ("#bbbbbb", "#ffffff") and 1.8 < link["ratio"] < 2.0
    text = next(p for p in pairs if (p["theme"], p["name"]) == ("dark", "text"))
    assert round(text["ratio"], 1) == 21


@pytest.mark.parametrize("css,named", [
    (CSS.replace("--code-bg: #000000;", ""), "--code-bg"),
    (CSS.replace("--code-fg: #ffffff;", "--code-fg: var(--sl-color-text);"), "--code-fg"),
])
def test_theme_pairs_names_a_missing_or_non_hex_variable_ac_225_11(css, named):  # AC-225.11
    code, out, err = contrast(css)
    assert code != 0 and named in err


def test_real_theme_reaches_the_contrast_bar_ac_225_11():  # AC-225.11
    code, out, err = contrast(read(SITE / "src" / "styles" / "custom.css"))
    assert code == 0, err
    pairs = json.loads(out)
    assert len(pairs) >= 10
    low = [p for p in pairs if p["ratio"] < p["min"]]
    assert not low, low


def test_code_colours_are_set_through_variables_ac_225_11():  # AC-225.11
    config = read(SITE / "astro.config.mjs")
    assert re.search(r"codeBackground:\s*['\"]var\(--code-bg\)['\"]", config)
    assert re.search(r"codeForeground:\s*['\"]var\(--code-fg\)['\"]", config)


def test_fonts_come_from_the_site_ac_225_11():  # AC-225.11
    config, css = read(SITE / "astro.config.mjs"), read(SITE / "src" / "styles" / "custom.css")
    assert "@fontsource-variable/inter" in config and "--code-bg" in css
    for text in (config, css):
        assert not re.search(r"fonts\.googleapis|fonts\.gstatic|typekit|fonts\.bunny|@import\s+url\(\s*['\"]?https?:", text)


def test_check_dist_fails_a_code_block_without_copy_button_ac_225_11(tmp_path):  # AC-225.11
    d = dist(tmp_path, '<pre data-language="bash"><code>y</code></pre>')
    code, lines = check_dist(d)
    assert code == 1 and any(re.search(r"index\.html: code block without a copy button$", ln) for ln in lines), lines


def test_check_dist_fails_a_missing_code_block_title_ac_225_11(tmp_path):  # AC-225.11
    src = tmp_path / "site" / "src" / "content" / "docs"
    src.mkdir(parents=True)
    (src / "index.md").write_text('# Page\n\n```bash title="run.sh"\necho hi\n```\n')
    code, lines = check_dist(dist(tmp_path))
    assert code == 1 and any("code block title 'run.sh' not shown" in ln for ln in lines), lines
    shown = CODE.replace('<figure class="frame">', '<figure class="frame has-title"><figcaption class="header"><span class="title">run.sh</span></figcaption>')
    (tmp_path / "site" / "dist" / "index.html").write_text(f"<html><body>{shown}</body></html>")
    code, lines = check_dist(tmp_path / "site" / "dist")
    assert code == 0 and lines[-1].startswith("OK:"), lines


# ---------------- AC-225.12: media ----------------

SHOT = "docs/img/shot.png"
ENTRY = {"path": SHOT, "kind": "screenshot", "shows": "cplat system status", "version": "5.31.0", "date": "2026-11-30"}
HEAD = "# Page\n\nA short lead.\n\n"  # the first body line is line 5


def media_root(tmp_path, page_body, entries, casts=None):
    root = mini_root(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/ika100/sdlc-foundry"], cwd=root, check=True)
    (root / "docs" / "img").mkdir(parents=True)
    (root / SHOT).write_bytes(b"\x89PNG\r\n")
    write_page(root, HEAD + page_body)
    for rel, text in (casts or {}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    (root / "docs" / "media.yml").write_text(yaml.safe_dump({"media": entries}, sort_keys=False))
    return root


def media(tmp_path, page_body, entries, **kw):
    return check(media_root(tmp_path, page_body, entries, **kw), "--strict", "docs/page.md")


def test_media_rule_accepts_a_listed_image_and_flags_a_missing_alt_ac_225_12(tmp_path):  # AC-225.12
    code, out = media(tmp_path, "![The status](img/shot.png)\n", [ENTRY])
    assert code == 0 and "media" not in out.lower().replace("docs/media.yml", ""), out
    code, out = media(tmp_path / "b", "![](img/shot.png)\n", [ENTRY])
    assert code == 1 and "docs/page.md:5: image img/shot.png has no alt text" in out


def test_media_rule_flags_an_unlisted_screenshot_ac_225_12(tmp_path):  # AC-225.12
    code, out = media(tmp_path, "![The status](img/shot.png)\n", [])
    assert code == 1 and "docs/page.md:5: image img/shot.png is not in docs/media.yml" in out


def test_media_rule_flags_a_missing_field_ac_225_12(tmp_path):  # AC-225.12
    entry = {k: v for k, v in ENTRY.items() if k != "version"}
    code, out = media(tmp_path, "![The status](img/shot.png)\n", [entry])
    assert code == 1 and f"docs/media.yml: {SHOT}: version missing" in out


def test_media_rule_flags_a_missing_file_ac_225_12(tmp_path):  # AC-225.12
    ghost = {**ENTRY, "path": "docs/img/ghost.png"}
    code, out = media(tmp_path, "![The status](img/shot.png)\n", [ENTRY, ghost])
    assert code == 1 and "docs/media.yml: docs/img/ghost.png: file does not exist" in out


def test_media_rule_flags_an_unused_entry_ac_225_12(tmp_path):  # AC-225.12
    code, out = media(tmp_path, "No image here.\n", [ENTRY])
    assert code == 1 and f"docs/media.yml: {SHOT}: not used on a reader page" in out


@pytest.mark.parametrize("body,line", [
    ('<img src="img/shot.png">', "docs/page.md:5: image img/shot.png has no alt text"),
    ("![](https://example.com/badge.svg)", "docs/page.md:5: image https://example.com/badge.svg has no alt text"),
    ("![](img/diagram.svg)", "docs/page.md:5: image img/diagram.svg has no alt text"),
], ids=["html-img", "remote", "svg"])
def test_media_rule_flags_every_image_form_without_alt_ac_225_12(tmp_path, body, line):  # AC-225.12
    code, out = media(tmp_path, body + "\n", [ENTRY])
    assert code == 1 and line in out


@pytest.mark.parametrize("src,path", [
    ("/sdlc-foundry/img/shot.png", "docs/img/shot.png"),
    ("/sdlc-foundry/demo/shot.png", "site/public/demo/shot.png"),
], ids=["img", "demo"])
def test_media_rule_maps_site_paths_to_repo_paths_ac_225_12(tmp_path, src, path):  # AC-225.12
    body = f"![The status]({src})\n"
    files = {path: "x"} if path.startswith("site") else None
    root = media_root(tmp_path / "a", body, [], casts=files)
    code, out = check(root, "--strict", "docs/page.md")
    assert code == 1 and f"docs/page.md:5: image {src} is not in docs/media.yml" in out
    code, out = media(tmp_path / "b", body, [{**ENTRY, "path": path}], casts=files)
    assert code == 0 and "is not in docs/media.yml" not in out, out


CAST = '{"version": 2, "width": 80, "height": 24}\n[0.1, "o", "%s\\r\\n"]\n'


OWNER = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())["owner"]
OWNER_EMAIL = "maintainer@example.com"   # the real catalog names no e-mail; the fixture catalog below does


@pytest.mark.parametrize("text,found", [
    ("/Users/x/work $ ls", "/Users/x"),
    ("/home/x/work $ ls", "/home/x"),
    (OWNER["name"], OWNER["name"]),
    (OWNER_EMAIL, OWNER_EMAIL),
    ("git push ika100/other", "ika100"),
], ids=["users", "home", "owner-name", "owner-email", "github-owner"])
def test_media_rule_scans_recordings_for_private_names_ac_225_12(tmp_path, text, found):  # AC-225.12
    cast = "site/public/demo/leak.cast"
    entry = {**ENTRY, "path": cast, "kind": "recording"}
    root = media_root(tmp_path, "![The status](img/shot.png)\n", [ENTRY, entry], casts={cast: CAST % text})
    (root / ".claude-plugin").unlink()
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "marketplace.json").write_text(json.dumps({"owner": {"name": OWNER["name"], "email": OWNER_EMAIL}}))
    code, out = check(root, "--strict", "docs/page.md")
    assert code == 1 and re.search(rf"^{re.escape(cast)}: recording shows .*{re.escape(found)}", out, re.M), out
    assert not re.search(rf"^{re.escape(cast)}: recording shows .*(0\.1|\\r\\n)", out, re.M), "names the match, not the cast line"


def test_media_scan_allows_the_repository_slug_and_reads_gzip_ac_225_12(tmp_path):  # AC-225.12
    ok = "site/public/demo/ok.cast"
    gz = "site/public/demo/gz.cast.gz"
    root = media_root(tmp_path, "![The status](img/shot.png)\n",
                      [ENTRY, {**ENTRY, "path": ok, "kind": "recording"}, {**ENTRY, "path": gz, "kind": "recording"}],
                      casts={ok: CAST % "see ika100/sdlc-foundry and ika100.github.io/sdlc-foundry in ~/work"})
    (root / gz).write_bytes(gzip.compress((CAST % "/Users/x/work").encode()))
    code, out = check(root, "--strict", "docs/page.md")
    assert f"{gz}: recording shows" in out and f"{ok}: recording shows" not in out, out


def scrub(tmp_path, text, home="/home/tester", *args):
    src, dst = tmp_path / "in.cast", tmp_path / "out.cast"
    src.write_text(text)
    env = {"PATH": "/usr/bin:/bin", "HOME": home}
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "scrub-recording.py"), str(src), str(dst), *args],
                       cwd=ROOT, capture_output=True, text=True, env=env, timeout=60)
    return p.returncode, p.stdout + p.stderr, dst.read_text() if dst.exists() else ""


def test_scrub_recording_replaces_home_and_owner_ac_225_12(tmp_path):  # AC-225.12
    code, out, scrubbed = scrub(tmp_path, CAST % "/home/tester/work $ gh repo view ika100/other; ika100/sdlc-foundry")
    assert code == 0, out
    assert "/home/tester" not in scrubbed and "~/work" in scrubbed
    assert "demo-org/other" in scrubbed and "ika100/sdlc-foundry" in scrubbed


def test_scrub_recording_applies_a_map_ac_225_12(tmp_path):  # AC-225.12
    code, out, scrubbed = scrub(tmp_path, CAST % "taskboard-secret", "/home/tester", "--map", "taskboard-secret=taskboard")
    assert code == 0, out
    assert "taskboard-secret" not in scrubbed and "taskboard" in scrubbed


def test_scrub_recording_exits_1_naming_what_is_left_ac_225_12(tmp_path):  # AC-225.12
    code, out, _ = scrub(tmp_path, CAST % "/Users/zed/work")
    assert code == 1 and "/Users/zed" in out


def media_list():
    return yaml.safe_load(read(ROOT / "docs" / "media.yml"))["media"]


def test_media_list_entries_are_complete_ac_225_12():  # AC-225.12
    entries = media_list()
    assert entries
    for e in entries:
        assert {"path", "kind", "shows", "version", "date"} <= set(e) and all(e[k] for k in e), e
        assert e["kind"] in ("recording", "screenshot") and (ROOT / e["path"]).is_file(), e


def test_console_screenshots_stay_and_are_listed_ac_225_12():  # AC-225.12
    shots = re.findall(r"\]\((img/console/[\w.-]+)\)", read(ROOT / "docs" / "console.md"))
    assert len(shots) >= 9
    listed = {e["path"] for e in media_list()}
    assert {f"docs/{s}" for s in shots} <= listed
    assert all((ROOT / "docs" / s).is_file() for s in shots)  # AC-122.52 keeps them


def test_real_listed_recordings_pass_the_scan_ac_225_12():  # AC-225.12
    casts = [e["path"] for e in media_list() if e["kind"] == "recording"]
    assert casts, "the demo recording is listed"
    code, out = check(ROOT, "--strict")
    assert not [ln for ln in out.splitlines() if "recording shows" in ln], out
    assert code == 0, out


def test_record_media_table_lists_the_media_file_ac_225_12():  # AC-225.12
    text = read(SPEC / "record" / "media.md")
    assert "| File | Kind | Shows | Version | Date | Pages |" in text
    rows = {}
    for line in text.splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 6 and cells[0] not in ("File",) and not set(cells[0]) <= set("-: "):
            rows[cells[0]] = cells
    entries = {e["path"]: e for e in media_list()}
    assert rows.keys() == entries.keys()
    for path, e in entries.items():
        assert rows[path][1:5] == [e["kind"], e["shows"], str(e["version"]), str(e["date"])], path


def test_media_rule_is_enforced_not_advisory_ac_225_12(tmp_path):  # AC-225.12
    root = media_root(tmp_path, "![](img/shot.png)\n", [])
    code, out = check(root, "docs/page.md")  # without --strict
    assert code == 1 and "docs/page.md:5: image img/shot.png has no alt text" in out and "WARN" not in out, out


# ---------------- changelog ----------------

def test_changelog_fragment_names_the_look_ac_225_12():  # AC-225.9 AC-225.10 AC-225.11 AC-225.12
    entries = changelog_entry(re.compile(r"diagram", re.I), fragment="225-*.changed.md")
    assert any(all(w in e.lower() for w in ("steps", "contrast", "recording")) for e in entries)
