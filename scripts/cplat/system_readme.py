"""The system repo's README block (spec 261): components, environments and URLs, rewritten from system.yaml on every render."""
from __future__ import annotations

from pathlib import Path

import gitops
import model

OPEN, CLOSE = "<!-- system:overview -->", "<!-- /system:overview -->"
LOCALHOST_NOTE = "Hosts ending in `.localhost` answer on the local cluster's Gateway port."


def _table(header: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + ["| " + " | ".join(r) + " |" for r in rows]


def block(m: model.Model) -> str:
    envs = sorted(m.environments, key=lambda e: e.order)
    comps = sorted(m.components, key=lambda c: c.name)
    rows = [(c.name, c.type, c.repo or "", "" if c.type == "library" else ", ".join(e.name for e in envs if e.name in c.environments))
            for c in comps]
    urls = [(c.name, e.name, u) for c in comps if c.type != "library" for e in envs
            if e.name in c.environments and (u := model.docs_url(m.system, c, e))]
    lines = [OPEN, "## Components", ""]
    lines += _table(("Component", "Type", "Repo", "Environments"), rows)
    lines += ["", "## Environments", "", ", ".join(e.name for e in envs), "", "## URLs", ""]
    if urls:
        lines += _table(("Component", "Environment", "URL"), urls) + ["", LOCALHOST_NOTE]
    else:
        lines.append("No component is exposed.")
    lines.append(CLOSE)
    return "\n".join(lines)


def write(repo: Path) -> bool:
    """Replace (or append) the block in README.md, creating the file when missing; True when the file changed."""
    new = block(model.load_dir(gitops.find_app(repo)))
    f = Path(repo) / "README.md"
    old = f.read_text() if f.is_file() else None
    if old and OPEN in old and CLOSE in old[old.index(OPEN):]:
        a = old.index(OPEN)
        text = old[:a] + new + old[old.index(CLOSE, a) + len(CLOSE):]
    elif old:
        text = old.rstrip("\n") + "\n\n" + new + "\n"
    else:
        text = new + "\n"
    if text == old:
        return False
    f.write_text(text)
    return True
