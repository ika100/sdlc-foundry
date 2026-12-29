#!/usr/bin/env python3
"""Reader pages, their fenced blocks and the sample markers (spec 225).

  docsamples.py list [--marker M] [--json] [PAGE...]   one line per marked block: `<rel>:<line> <marker> <lang>`

A marker is a comment on the line before the opening fence: `<!-- sample: fast [repo=<shape>] [file=<name>] [cwd=<dir>] -->`
in `.md`, `{/* sample: ... */}` in `.mdx`. Kinds: fast, e2e, output, illustration, manual: <reason>.
`check_samples` is the rule `samples` of check-docs.py; an `e2e` shell block must show output to compare (spec 289), and
`e2e_coverage` is the whole-site rule `e2e-samples`: some reader page keeps a shell or console `e2e` block.
"""
import argparse
import json
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site" / "src" / "content" / "docs"
sys.path.insert(0, str(ROOT / "scripts" / "cplat"))
from readerpages import EXCLUDED, EXCLUDED_DIRS, SITE_GENERATED  # noqa: E402,F401  (re-exported, spec 289)
from readerpages import reader_pages as _reader_pages  # noqa: E402

SHELL_LANGS = {"bash", "sh", "shell", "zsh", "console", "shell-session"}
YAML_LANGS = {"yaml", "yml"}
NEEDS_MARKER = SHELL_LANGS | YAML_LANGS
KINDS = ("fast", "e2e", "output", "illustration", "manual")

FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([\w-]*)")
MARKER = re.compile(r"^\s*(?:<!--\s*sample:\s*(.*?)\s*-->|\{/\*\s*sample:\s*(.*?)\s*\*/\})\s*$")
SYSTEM = re.compile(r"^\s*(?:<!--\s*sample-system:\s*(.*?)\s*-->|\{/\*\s*sample-system:\s*(.*?)\s*\*/\})\s*$")
PLACEHOLDER = re.compile(r"<[A-Za-z][\w .:/|-]*>")


@dataclass(frozen=True)
class Block:
    page: Path
    line: int  # line of the opening fence (1-based)
    lang: str
    text: str
    indent: int
    marker: str | None  # fast | e2e | output | illustration | manual | None; an unknown word is kept as written
    reason: str | None = None  # for manual
    attrs: dict[str, str] = field(default_factory=dict)  # repo, file, cwd


def reader_pages(root: Path = ROOT) -> list[Path]:
    """README, the docs/ pages the site syncs (less the internal ones) and the hand-written site pages."""
    return _reader_pages(root)


def _parse_marker(body: str) -> tuple[str, str | None, dict[str, str]]:
    word, _, rest = body.partition(" ")
    reason = None
    if word.endswith(":"):  # `manual: reason`
        word = word[:-1]
    if word == "manual":
        reason = rest.strip().lstrip(":").strip() or None
        return word, reason, {}
    attrs = dict(t.split("=", 1) for t in rest.split() if "=" in t)
    return word, None, attrs


def blocks(page: Path) -> list[Block]:
    """Every fenced block, in page order."""
    lines = page.read_text().splitlines()
    out, i = [], 0
    while i < len(lines):
        m = FENCE.match(lines[i])
        if not m:
            i += 1
            continue
        indent, ticks, lang = len(m.group(1)), m.group(2), m.group(3)
        start, body = i, []
        i += 1
        while i < len(lines):
            s = lines[i].strip()
            if s.startswith(ticks) and not s.strip(ticks[0]):
                break
            body.append(lines[i][indent:] if lines[i][:indent].strip() == "" else lines[i])
            i += 1
        i += 1
        marker, reason, attrs = None, None, {}
        mm = MARKER.match(lines[start - 1]) if start > 0 else None
        if mm:
            marker, reason, attrs = _parse_marker(mm.group(1) if mm.group(1) is not None else mm.group(2))
        out.append(Block(page, start + 1, lang, "\n".join(body), indent, marker, reason, attrs))
    return out


def is_manifest(data: object) -> bool:
    return isinstance(data, dict) and isinstance(data.get("system"), str) and isinstance(data.get("components"), list)


def sample_system(page: Path) -> str | None:
    """The page's example system: its `sample-system:` line, else the `system:` of its first manifest block."""
    for line in page.read_text().splitlines():
        m = SYSTEM.match(line)
        if m:
            return m.group(1) if m.group(1) is not None else m.group(2)
    for b in blocks(page):
        if b.lang in YAML_LANGS:
            try:
                data = yaml.safe_load(b.text)
            except yaml.YAMLError:
                continue
            if is_manifest(data):
                return data["system"]
    return None


def check_manifest(block: str) -> str | None:
    sys.path.insert(0, str(ROOT / "scripts" / "cplat"))
    import newapp
    from core import PlatformError
    try:
        data = yaml.safe_load(block)
    except yaml.YAMLError:
        return None
    if not is_manifest(data):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "manifest.yml"
        path.write_text(block)
        try:
            newapp.load_manifest(path)
        except PlatformError as e:
            return f"invalid system manifest: {e}"
    return None


def _shown_output(bs: list[Block], i: int) -> bool:
    """The page shows a line other than `...` as the output of block i (console output lines, else a following `output` block)."""
    b = bs[i]
    if b.lang in ("console", "shell-session"):
        shown = [ln for ln in b.text.splitlines() if not ln.startswith("$ ")]
    else:
        nxt = bs[i + 1] if i + 1 < len(bs) else None
        shown = nxt.text.splitlines() if nxt is not None and nxt.marker == "output" else []
    return any(ln.strip() and ln.strip() != "..." for ln in shown)


E2E_COVERAGE = ("e2e samples: no shell or console block on a reader page is marked e2e, so the cluster e2e would have nothing "
                "to run; mark a read-only sample e2e and show its output")


def e2e_coverage(pages: list[Path]) -> list[str]:
    """The whole-site rule `e2e-samples`: some page holds a shell or console block marked e2e (YAML blocks do not count)."""
    if any(b.marker == "e2e" and b.lang in SHELL_LANGS for page in pages for b in blocks(page)):
        return []
    return [E2E_COVERAGE]


def check_samples(page: Path, rel: str) -> list[str]:
    """Problem lines of the rule `samples`."""
    problems: list[str] = []
    prev: Block | None = None
    bs = blocks(page)
    for i, b in enumerate(bs):
        at = f"{rel}:{b.line}:"
        if b.marker is None:
            if b.lang in NEEDS_MARKER:
                problems.append(f"{at} {b.lang} block has no sample marker (fast, e2e, output, illustration or manual: <reason>)")
        elif b.marker not in KINDS:
            problems.append(f"{at} unknown sample marker '{b.marker}'")
        elif b.marker == "manual":
            if not b.reason:
                problems.append(f"{at} sample marker manual needs a reason (manual: <reason>)")
        elif b.marker == "output":
            if prev is None:
                problems.append(f"{at} output block follows no block")
        elif b.lang in YAML_LANGS and b.marker in ("illustration", "fast"):
            try:
                data = yaml.safe_load(b.text)
            except yaml.YAMLError as e:
                if b.marker == "illustration":
                    problems.append(f"{at} illustration is not valid YAML: {' '.join(str(e).split())}")
                data = None
            if is_manifest(data) and (err := check_manifest(b.text)):
                problems.append(f"{at} {err}")
        elif b.marker == "e2e" and b.lang in SHELL_LANGS:
            if not _shown_output(bs, i):
                problems.append(f"{at} e2e block shows no output to compare: follow it with an output block "
                                "(or console output lines) that has a line other than ...")
        elif b.marker == "illustration" and b.lang in SHELL_LANGS and not PLACEHOLDER.search(b.text):
            problems.append(f"{at} {b.lang} illustration has no <placeholder>: mark it fast, e2e or manual: <reason>")
        prev = b
    return problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="docsamples.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="list the marked blocks")
    ls.add_argument("--marker", choices=KINDS)
    ls.add_argument("--json", action="store_true")
    ls.add_argument("pages", nargs="*")
    args = ap.parse_args(argv)
    pages = [ROOT / p for p in args.pages] if args.pages else reader_pages()
    rows = []
    for page in pages:
        rel = page.resolve().relative_to(ROOT).as_posix()
        for b in blocks(page):
            if b.marker is None or (args.marker and b.marker != args.marker):
                continue
            rows.append({"page": rel, "line": b.line, "marker": b.marker, "reason": b.reason, "lang": b.lang,
                         "attrs": b.attrs})
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for r in rows:
            print(f"{r['page']}:{r['line']} {r['marker']} {r['lang']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
