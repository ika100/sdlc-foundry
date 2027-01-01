#!/usr/bin/env python3
"""Check that the user-facing docs name only things that exist (spec 161, CI guard, `quality`, `ci-local`).

  check-docs.py [--strict] [--write-generated] [PATH...]   default: the user-facing pages (README, docs/*.md guides, hand-written site pages, plugin READMEs)

The reader pages (scripts/docsamples.py) also get the rule `samples` (spec 225): each shell, console or YAML block carries a
sample marker, and the rule `code-refs` (spec 225, scripts/docrefs.py): cplat subcommands and flags, shape ids and
`<plugin>:<agent>` names exist, and the `<!-- generated: shapes|starter -->` lists are current (`--write-generated`
rewrites them), and the rules `prose` and `glossary` (spec 225, scripts/docprose.py): readability limits, replaced terms
and the first-use link to docs/GLOSSARY.md, and the rule `media` (spec 225, scripts/docmedia.py): alt text on every image and
docs/media.yml for screenshots and recordings. The landing page and Proof also get the rule `figures` (spec 260,
scripts/docfigures.py): no run figure typed by hand. Without page paths it also runs the rule `nav` (spec 260, scripts/docnav.py):
every page of the site is in exactly one top-level sidebar group of site/astro.config.mjs, and the rule `identity`
(scripts/docidentity.py): no reader page names the maintainer's account, organisation or home path more often than
scripts/docs-identity-baseline.json records, and the rule `e2e-samples` (spec 289, scripts/docsamples.py): some reader page keeps
a shell or console block marked `e2e` (a shell `e2e` block on a page also shows output, rule `samples`). `--generated` checks the generated site/src/content/docs/reference pages with the
plain-language rule only. Rules in `ADVISORY` print as `WARN` and are not counted; `--strict` counts them.

For every page it checks: each `/<plugin>:<command>` exists and is not a tombstone, each `--flag` written after a command in
code is in the command's usage line, each `/plugin install <name>@sdlc-foundry` names a plugin that is more than tombstones,
the plugins a page installs in code include the starter set (read from plugins/starter; installing `starter` counts as all of it), each `devbox run <recipe>` is defined, and each YAML block with
`system` and `components` is a valid system manifest. A command that no longer exists (a 4.x command) may appear only in a
`## … 4.x …` section. Reader pages may not name a spec or criterion outside a closing
"Background" section. A page with `<!-- historical -->` is skipped. Run with pyyaml (`uv run --with-requirements
requirements-test.txt python scripts/check-docs.py`).
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "cplat"))

import plugin_set  # noqa: E402
import promptrules  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
import docfigures  # noqa: E402
import docidentity  # noqa: E402
import docmedia  # noqa: E402
import docnav  # noqa: E402
import docprose  # noqa: E402
import docrefs  # noqa: E402
import docsamples  # noqa: E402
from docsamples import SITE_GENERATED, check_manifest  # noqa: E402,F401

# what a newcomer installs in an empty folder, read from the starter plugin (spec 174); generated repos enable the rest in .claude/settings.json
STARTER = tuple(
    plugin_set.dependency_name(d)
    for d in json.loads((ROOT / "plugins" / plugin_set.STARTER / ".claude-plugin" / "plugin.json").read_text())["dependencies"])
SITE = ROOT / "site" / "src" / "content" / "docs"
# rules whose problems print as WARN and are not counted until their pages are marked (spec 225); --strict counts them
ADVISORY: set[str] = set()
DOCS_SKIPPED = {"CHANGELOG.md", "backlog.md"}
# recipes a repo defines itself (repo-owned companions, ADR-031)
OWN_RECIPES = {"ci-extra"}
# reader pages: no spec numbers or criterion ids in the body (AC-161.10; every guide since spec 173)
PLAIN = ["README.md", "docs", "site/src/content/docs/get-started", "site/src/content/docs/concepts",
         "site/src/content/docs/scenarios", "site/src/content/docs/reference", "site/src/content/docs/proof.mdx",
         "site/src/content/docs/fit.md", "site/src/content/docs/trust.md"]
# pages whose run figures come from the generated data (rule `figures`, spec 260)
FIGURE_PAGES = {"site/src/content/docs/index.mdx", "site/src/content/docs/proof.mdx"}
# measurement records name the spec each number came from
RECORDS = {"docs/PERFORMANCE.md", "docs/BASELINES.md"}

COMMAND = re.compile(r"(?<![\w/.:<-])/([a-z][a-z0-9-]*):([a-z][a-z0-9-]*)")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
INSTALL = re.compile(r"/plugin install ([a-z0-9-]+)@sdlc-foundry")
RECIPE = re.compile(r"devbox run ([a-z][a-z0-9-]*)")
JARGON = re.compile(r"\bspecs? \d{2,3}\b|\bAC-\d+\.\d+", re.I)
FENCE = re.compile(r"^\s*(```|~~~)\s*([\w-]*)")
CODE_SPAN = re.compile(r"`([^`\n]+)`")


READERS = {p.resolve() for p in docsamples.reader_pages(ROOT)}


def commands() -> dict[str, tuple[bool, set[str]]]:
    """`/plugin:command` -> (is a tombstone: its front matter has `moved-to:`, the flags its command file names; `[flags]` in the usage allows any)."""
    out = {}
    for f in sorted(ROOT.glob("plugins/*/commands/*.md")):
        text = f.read_text()
        head = text.split("---", 2)[1] if text.startswith("---") else ""
        desc = (yaml.safe_load(head) or {}).get("description", "")
        flags = {"*"} if "[flags]" in desc else set(FLAG.findall(text))
        out[f"/{f.parent.parent.name}:{f.stem}"] = (promptrules.is_tombstone(text), flags)
    return out


def live_plugins(cmds: dict[str, tuple[bool, set[str]]]) -> set[str]:
    """Plugins that hold more than tombstones (`plugin_set.is_tombstone_only`)."""
    return {p.name for p in sorted((ROOT / "plugins").iterdir())
            if (p / ".claude-plugin" / "plugin.json").is_file() and not plugin_set.is_tombstone_only(p)}


def recipes() -> set[str]:
    out = set()
    for f in [ROOT / "devbox.json", *ROOT.glob("templates/*/devbox.json*")]:
        text = f.read_text()
        block = text.split('"scripts"', 1)[1] if '"scripts"' in text else ""
        out |= set(re.findall(r'^\s*"([a-z][a-z0-9-]*)"\s*:', block, re.M))
    return out | OWN_RECIPES


def pages(paths: list[str], plugins: set[str]) -> list[Path]:
    if paths:
        found = [ROOT / p for p in paths]
        return [f for p in found for f in ([p] if p.is_file() else sorted(p.rglob("*.md*")))]
    out = [f for f in [ROOT / "README.md"] if f.is_file()]
    out += [f for f in sorted((ROOT / "docs").glob("*.md")) if f.name not in DOCS_SKIPPED]
    out += [f for f in sorted(SITE.rglob("*.md*")) if not f.relative_to(SITE).as_posix().startswith(SITE_GENERATED)]
    out += [f for f in sorted(ROOT.glob("plugins/*/README.md")) if f.parent.name in plugins]  # tombstone plugins list their moves
    return out


def is_plain(f: Path) -> bool:
    rel = f.relative_to(ROOT).as_posix()
    return rel not in RECORDS and any(rel == p or rel.startswith(p + "/") for p in PLAIN)


def check_page(f: Path, cmds, plugins, known_recipes) -> list[str]:
    return [text for _, text in check_page_rules(f, cmds, plugins, known_recipes)]


def check_page_rules(f: Path, cmds, plugins, known_recipes) -> list[tuple[str, str]]:
    """The problems of a page as (rule id, text); the old rules are `base`, the new ones run on reader pages only."""
    if "<!-- historical -->" in f.read_text():
        return []
    out = [("base", p) for p in check_base(f, cmds, plugins, known_recipes)]
    if (rel := f.relative_to(ROOT).as_posix()) in FIGURE_PAGES:
        out += [("figures", p) for p in docfigures.check_figures(f, rel)]
    if f.resolve() in READERS:
        seen = {t for _, t in out}
        out += [("samples", p) for p in docsamples.check_samples(f, f.relative_to(ROOT).as_posix()) if p not in seen]
        rel = f.relative_to(ROOT).as_posix()
        out += [("code-refs", p) for p in docrefs.check_refs(f, rel, known_recipes, STARTER) if p not in seen]
        out += [(r, p) for r, p in docprose.check_prose(f, rel, ROOT) if p not in seen]
        out += [("media", p) for p in docmedia.check_images(f, rel, ROOT) if p not in seen]
    return out


def check_base(f: Path, cmds, plugins, known_recipes) -> list[str]:
    text = f.read_text()
    if "<!-- historical -->" in text:
        return []
    rel, problems, installed = f.relative_to(ROOT).as_posix(), [], set()
    plain, background, history = is_plain(f), False, False
    fence, block, block_start = None, [], 0

    def flags_after(snippet: str, at: int, name: str, n: int) -> None:
        rest = snippet[at:]
        nxt = COMMAND.search(rest)
        rest = rest[: nxt.start()] if nxt else rest
        quote = snippet[at - len(name) - 1: at - len(name)]
        if quote in ("'", '"'):  # `cplat headless "/component:ship 012" --quiet`: the flags after the quote are not the command's
            rest = rest.split(quote, 1)[0]
        if "*" in cmds[name][1]:
            return
        for flag in FLAG.findall(rest):
            if flag not in cmds[name][1]:
                problems.append(f"{rel}:{n}: {name} has no {flag} (usage: {' '.join(sorted(cmds[name][1])) or 'no flags'})")

    def scan(snippet: str, n: int, code: bool, fenced: bool = False) -> None:
        # a tombstone in a 4.x migration section, or on a line that also names a live command, is an old-to-new mapping
        mapping = history or any(c in cmds and not cmds[c][0] for c in (m.group(0) for m in COMMAND.finditer(line)))
        for m in COMMAND.finditer(snippet):
            name = m.group(0)
            if name not in cmds:
                if history:  # a removed 4.x command in a `## … 4.x …` section is an old-to-new mapping
                    continue
                problems.append(f"{rel}:{n}: {name} is not a command")
            elif cmds[name][0] and not mapping:
                problems.append(f"{rel}:{n}: {name} is a tombstone")
            elif code:
                flags_after(snippet, m.end(), name, n)
        for m in INSTALL.finditer(snippet):
            if m.group(1) not in plugins:
                problems.append(f"{rel}:{n}: plugin {m.group(1)} does not exist or holds only tombstones")
            if fenced:
                installed.add(m.group(1))
        for m in RECIPE.finditer(snippet):
            if m.group(1) not in known_recipes:
                problems.append(f"{rel}:{n}: devbox run {m.group(1)} is not a recipe of this repo or a template")

    for n, line in enumerate(text.splitlines(), 1):
        fm = FENCE.match(line)
        if fence is None and fm:
            fence, block, block_start = fm.group(2), [], n
            continue
        if fence is not None:
            if fm and not fm.group(2):
                if fence in ("yaml", "yml") and (err := check_manifest("\n".join(block))):
                    problems.append(f"{rel}:{block_start}: {err}")
                fence = None
            else:
                block.append(line)
                if fence != "mermaid":
                    scan(line, n, code=True, fenced=True)
            continue
        if line.startswith("#"):
            background = line.lstrip("#").strip().lower().startswith("background")
            if line.startswith("## "):
                history = bool(re.search(r"\b4\.(x|7)\b", line))
        spans = CODE_SPAN.findall(line)
        for span in spans:
            scan(span, n, code=True)
        scan(CODE_SPAN.sub("", line), n, code=False)
        if plain and not background and not history and (m := JARGON.search(CODE_SPAN.sub("", line))):
            problems.append(f"{rel}:{n}: '{m.group(0)}' on a reader page: move it to a closing Background section")
    if plugin_set.STARTER in installed:  # the starter plugin depends on the whole starter set
        installed = installed | set(STARTER)
    missing = [p for p in STARTER if p not in installed]
    if installed and missing:
        problems.append(f"{rel}: installs {', '.join(sorted(installed))} but not the starter plugin(s) {', '.join(missing)}")
    return problems


def generated_problems() -> list[str]:
    """The plain-language rule on the built reference pages that generate-reference.mjs writes (spec 260, AC-260.10)."""
    script = ROOT / "site" / "scripts" / "generate-reference.mjs"
    names = re.findall(r"write\('(\w+)\.md'", script.read_text()) if script.is_file() else []
    out = []
    for name in names:
        f = SITE / "reference" / f"{name}.md"
        if not f.is_file():
            continue
        rel, background = f.relative_to(ROOT).as_posix(), False
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if line.startswith("#"):
                background = line.lstrip("#").strip().lower().startswith("background")
            if not background and (m := JARGON.search(CODE_SPAN.sub("", line))):
                out.append(f"{rel}:{n}: '{m.group(0)}' on a reader page: move it to a closing Background section")
    return out


def main(argv: list[str]) -> int:
    strict = "--strict" in argv
    write = "--write-generated" in argv
    generated = "--generated" in argv
    argv = [a for a in argv if a not in ("--strict", "--write-generated", "--generated")]
    if generated:
        problems = generated_problems()
        for t in problems:
            print(t)
        print(f"{'FAIL' if problems else 'OK'}: {len(problems)} problem(s) in the generated reference pages")
        return 1 if problems else 0
    if write:
        for f in sorted(READERS):
            if docrefs.write_generated(f, STARTER):
                print(f"wrote {f.relative_to(ROOT).as_posix()}")
    cmds = commands()
    plugins, known = live_plugins(cmds), recipes()
    found = [p for f in pages(argv, plugins) for p in check_page_rules(f, cmds, plugins, known)]
    found += [("media", p) for p in docmedia.check_list(ROOT, sorted(READERS))]
    if not argv:  # the whole-site rules (spec 260)
        found += [("nav", p) for p in docnav.check_nav(ROOT)]
        found += [("identity", p) for p in docidentity.check(ROOT, sorted(READERS))]
        found += [("e2e-samples", p) for p in docsamples.e2e_coverage(sorted(READERS))]
    advisory = [t for r, t in found if r in ADVISORY and not strict]
    problems = [t for r, t in found if r not in ADVISORY or strict]
    for t in advisory:
        print(f"WARN {t}")
    for r, t in found:
        if r not in ADVISORY or strict:
            print(f"[e2e-samples] {t}" if r == "e2e-samples" else t)  # a whole-site problem names no page: name the rule
    extra = f" ({len(advisory)} advisory)" if advisory else ""
    print(f"{'FAIL' if problems else 'OK'}: {len(problems)} problem(s) in the user-facing docs{extra}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
