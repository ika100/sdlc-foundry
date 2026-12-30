"""The reader pages of the platform repo (spec 225, moved here by spec 289).

Standard library only, so that `pr_rules.py` can load this file by path in CI, where nothing else is installed.
`scripts/docsamples.py` re-exports the names.
"""
from __future__ import annotations

import re
from pathlib import Path

SYNC = "site/scripts/sync-docs.mjs"
SITE = "site/src/content/docs"
# synced from docs/ at build time (site/.gitignore): checked at their source
SITE_GENERATED = ("guides/", "reference/", "community/", "vision/design-history", "vision/end-to-end-scenario")
# published by sync-docs.mjs but written for maintainers, or quoting what the reader pages ban
EXCLUDED = {"docs/AGENTS.md", "docs/BASELINES.md", "docs/PERFORMANCE.md", "docs/CHANGELOG.md", "docs/backlog.md",
            "docs/STYLE-GUIDE.md"}
EXCLUDED_DIRS = ("docs/adr/", "docs/specs/", "plugins/")
SYNCED = re.compile(r"src:\s*'(docs/[^']+)'")
SYNCED_SLUG = re.compile(r"src:\s*'[^']+',\s*slug:\s*'([^']+)'")  # the site copies sync-docs writes (git-ignored)


def reader_pages(root: Path) -> list[Path]:
    """README, the docs/ pages the site syncs (less the internal ones) and the hand-written site pages."""
    out = [root / "README.md"]
    sync = root / SYNC
    srcs = SYNCED.findall(sync.read_text()) if sync.is_file() else []
    for src in dict.fromkeys(srcs):
        if src in EXCLUDED or src.startswith(EXCLUDED_DIRS) or not src.endswith(".md"):
            continue
        if (root / src).is_file():
            out.append(root / src)
    site = root / SITE
    copies = set(SYNCED_SLUG.findall(sync.read_text())) if sync.is_file() else set()
    out += [f for f in sorted(site.rglob("*.md*"))
            if f.suffix in (".md", ".mdx") and not f.relative_to(site).as_posix().startswith(SITE_GENERATED)
            and f.relative_to(site).with_suffix("").as_posix() not in copies]
    return [p for p in out if p.is_file()]
