"""Rule `identity` (spec 260, AC-260.15): a reader page may not name the maintainer's account, organisation or home path more
often than it did before spec 260.

`count` reuses the helpers of `docmedia` (home paths, the marketplace owner's name and email, the GitHub owner outside
`<owner>/sdlc-foundry` and `<owner>.github.io/sdlc-foundry`). `scripts/docs-identity-baseline.json` holds the count of each
reader page as it was before this change; a page missing from it counts 0.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import docmedia

BASELINE = "scripts/docs-identity-baseline.json"


def count(text: str, root: Path) -> int:
    """Home paths, the owner's name and email, and the GitHub owner outside the project's own address."""
    n = len(docmedia.HOME_PATH.findall(text))
    n += sum(text.count(name) for name in docmedia.owner_names(root))
    owner = docmedia.github_owner(root)
    if owner:
        n += len(re.findall(re.escape(owner), docmedia.allowed_slug(owner).sub("", text), re.I))
    return n


def baseline(root: Path) -> dict[str, int] | None:
    f = root / BASELINE
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def check(root: Path, readers: list[Path]) -> list[str]:
    """The reader pages whose count is above their baseline."""
    base = baseline(root)
    if base is None:
        return []
    out = []
    for page in readers:
        if not page.is_file():
            continue
        rel = page.relative_to(root).as_posix()
        n = count(page.read_text(encoding="utf-8"), root)
        if n > base.get(rel, 0):
            out.append(f"{rel}: {n} mention(s) of the maintainer's account, organisation or home path "
                       f"({base.get(rel, 0)} before this change)")
    return out
