#!/usr/bin/env python3
"""Images, screenshots and recordings on the reader pages (spec 225, rule `media` of check-docs.py).

  docmedia.py [PAGE...]   print the problems of the given pages and of docs/media.yml

Every image of a reader page (`![alt](src)` or `<img src alt>`) needs alt text. A screenshot or recording
(`.png .jpg .jpeg .gif .webp .cast .cast.gz`) must be listed in docs/media.yml with kind, what it shows, the platform
version and the date. The list may not name a missing file or one no reader page shows, and the text of each listed
recording may not show a home path, the marketplace owner or the GitHub owner of this repository.
`check_images` and `check_list` return problem lines; a missing docs/media.yml counts as an empty list.
"""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parent.parent
MEDIA_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".cast", ".cast.gz")
RECORDING_EXT = (".cast", ".cast.gz")
FIELDS = ("path", "kind", "shows", "version", "date")
KINDS = ("recording", "screenshot")
SITE_PREFIX = "/sdlc-foundry/"
HOME_PATH = re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
COMMENT = re.compile(r"<!--.*?--!?>|\{/\*.*?\*/\}", re.S)
MD_IMAGE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]*)")
HTML_IMAGE = re.compile(r"<img\b[^>]*>", re.I | re.S)
ATTR = r"""\b{}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))"""


def _blank(m: re.Match) -> str:
    return re.sub(r"[^\n]", " ", m.group(0))


def _mask(text: str) -> str:
    """The text with fenced code and comments blanked out, so offsets and line numbers stay."""
    out, fence = [], None
    for line in text.splitlines(keepends=True):
        m = FENCE.match(line)
        if fence is None and m:
            fence = m.group(1)[0]
            out.append(re.sub(r"[^\n]", " ", line))
        elif fence is not None:
            if m and m.group(1)[0] == fence:
                fence = None
            out.append(re.sub(r"[^\n]", " ", line))
        else:
            out.append(line)
    return COMMENT.sub(_blank, "".join(out))


def _attr(tag: str, name: str) -> str | None:
    m = re.search(ATTR.format(name), tag, re.I)
    return next((g for g in m.groups() if g is not None), None) if m else None


def images(text: str) -> list[tuple[int, str, str]]:
    """(line, src, alt) of every image in a page."""
    masked = _mask(text)
    found: list[tuple[int, int, str, str]] = []
    for m in MD_IMAGE.finditer(masked):
        found.append((m.start(), masked.count("\n", 0, m.start()) + 1, m.group(2), m.group(1)))
    for m in HTML_IMAGE.finditer(masked):
        src = _attr(m.group(0), "src")
        if src is not None:
            found.append((m.start(), masked.count("\n", 0, m.start()) + 1, src, _attr(m.group(0), "alt") or ""))
    return [(n, src, alt) for _, n, src, alt in sorted(found)]


def repo_path(src: str, page_rel: str) -> str | None:
    """The repository path an image `src` of a page stands for; None for a remote image."""
    parts = urlsplit(src)
    if parts.scheme or parts.netloc or not parts.path:
        return None
    p = parts.path
    if p.startswith(SITE_PREFIX + "img/"):
        return "docs/img/" + p[len(SITE_PREFIX + "img/"):]
    if p.startswith(SITE_PREFIX + "demo/"):
        return "site/public/demo/" + p[len(SITE_PREFIX + "demo/"):]
    base = Path(page_rel).parent
    parts_out: list[str] = []
    for seg in (base / p.lstrip("/") if p.startswith("/") else base / p).parts:
        if seg == "..":
            if parts_out:
                parts_out.pop()
        elif seg != ".":
            parts_out.append(seg)
    return "/".join(parts_out)


def load_list(root: Path) -> list:
    f = root / "docs" / "media.yml"
    if not f.is_file():
        return []
    data = yaml.safe_load(f.read_text()) or {}
    entries = data.get("media") if isinstance(data, dict) else None
    return entries if isinstance(entries, list) else []


def listed_paths(root: Path) -> set[str]:
    return {e["path"] for e in load_list(root) if isinstance(e, dict) and e.get("path")}


def check_images(f: Path, rel: str, root: Path = ROOT) -> list[str]:
    """Alt text on every image of a page, and a media-list entry for every screenshot and recording."""
    listed = listed_paths(root)
    out = []
    for n, src, alt in images(f.read_text()):
        if not alt.strip():
            out.append(f"{rel}:{n}: image {src} has no alt text")
        path = repo_path(src, rel)
        if path and urlsplit(src).path.lower().endswith(MEDIA_EXT) and path not in listed:
            out.append(f"{rel}:{n}: image {src} is not in docs/media.yml")
    return out


def read_cast(path: Path) -> str:
    data = path.read_bytes()
    if path.name.endswith(".gz"):
        data = gzip.decompress(data)
    return data.decode("utf-8", "replace")


def github_owner(root: Path) -> str | None:
    p = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True)
    m = re.search(r"github\.com[:/]([^/\s]+)/", p.stdout) if p.returncode == 0 else None
    return m.group(1) if m else None


def owner_names(root: Path) -> list[str]:
    f = root / ".claude-plugin" / "marketplace.json"
    owner = json.loads(f.read_text()).get("owner", {}) if f.is_file() else {}
    return [v for v in (owner.get("name"), owner.get("email")) if v]


def allowed_slug(owner: str) -> re.Pattern:
    return re.compile(rf"{re.escape(owner)}(?:/|\.github\.io/)sdlc-foundry", re.I)


def scan_text(text: str, root: Path = ROOT) -> list[str]:
    """What a recording shows that it should not: home paths, the marketplace owner, the GitHub owner."""
    found = list(dict.fromkeys(HOME_PATH.findall(text)))
    found += [n for n in owner_names(root) if n in text]
    owner = github_owner(root)
    if owner:
        rest = allowed_slug(owner).sub("", text)
        if owner.lower() in rest.lower():
            found.append(owner)
    return list(dict.fromkeys(found))


def check_list(root: Path, readers: list[Path]) -> list[str]:
    """The problems of docs/media.yml against the files and the reader pages."""
    entries = load_list(root)
    shown: set[str] = set()
    demo = False
    for page in readers:
        rel = page.relative_to(root).as_posix()
        text = page.read_text()
        shown |= {p for _, src, _ in images(text) if (p := repo_path(src, rel))}
        demo = demo or "<DemoWalkthrough" in text
    component = root / "site" / "src" / "components" / "DemoWalkthrough.astro"
    loaded = component.read_text() if demo and component.is_file() else ""
    out = []
    for i, e in enumerate(entries, 1):
        if not isinstance(e, dict) or not e.get("path"):
            out.append(f"docs/media.yml: entry {i}: path missing")
            continue
        path = e["path"]
        out += [f"docs/media.yml: {path}: {k} missing" for k in FIELDS[1:] if not e.get(k)]
        if e.get("kind") and e["kind"] not in KINDS:
            out.append(f"docs/media.yml: {path}: kind must be recording or screenshot")
        if not (root / path).is_file():
            out.append(f"docs/media.yml: {path}: file does not exist")
            continue
        site_cast = path.startswith("site/public/demo/") and path.endswith(RECORDING_EXT)
        if path not in shown and not (site_cast and f"/demo/{path[len('site/public/demo/'):]}" in loaded):
            out.append(f"docs/media.yml: {path}: not used on a reader page")
        if path.endswith(RECORDING_EXT):
            what = scan_text(read_cast(root / path), root)
            if what:
                out.append(f"{path}: recording shows {', '.join(what)}")
    return out


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "scripts"))
    import docsamples

    pages = [ROOT / p for p in sys.argv[1:]] or docsamples.reader_pages(ROOT)
    problems = [p for f in pages for p in check_images(f, f.relative_to(ROOT).as_posix(), ROOT)]
    problems += check_list(ROOT, docsamples.reader_pages(ROOT))
    print("\n".join(problems))
    sys.exit(1 if problems else 0)
