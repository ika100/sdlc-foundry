#!/usr/bin/env python3
"""Code references and generated lists on the reader pages (spec 225, rule `code-refs` of check-docs.py).

In fenced shell blocks and inline code spans: each `cplat <noun> <verb>` and its flags exist, each shape id is in
shapes.yml, each `<plugin>:<agent>` names an agent file. The regions `<!-- generated: shapes|starter -->` hold lists
rendered from the repo; `write_generated` rewrites them.
"""
from __future__ import annotations

import functools
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "cplat"))

import docsamples  # noqa: E402

CPLAT_DIR = ROOT / "scripts" / "cplat"
CODE_SPAN = re.compile(r"`([^`\n]+)`")
CPLAT = re.compile(r"(?:(?<![\w/.:<-])cplat|plugins/shared/bin/cplat|scripts/cplat/cplat\.py)[ \t]+([a-z][a-z0-9-]*)"
                   r"(?:[ \t]+([a-z][a-z0-9-]*|<[^>\n]+>))?")
SEGMENT_END = re.compile(r"\|\||&&|[|;]")
QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
LITERAL = re.compile(r"""["'](--[a-z][a-z0-9-]*)["']""")
IMPORT = re.compile(r"^\s*(?:import|from)\s+([A-Za-z_]\w*)", re.M)
SHAPE_KEY = re.compile(r"(?<![\w-])shape:[ \t]*([a-z][a-z0-9-]*)")
ADOPT_TYPE = re.compile(r"cplat[ \t]+adopt\b[^|;&\n]*?--type[ =]([a-z][a-z0-9-]*)")
TEMPLATE_PATH = re.compile(r"(?<![\w-])templates/([a-z][a-z0-9-]*)")
SHAPE_SPAN = re.compile(r"^(service|library|web|gitops|cluster)-[a-z0-9]+$")
AGENT = re.compile(r"(?<![\w/.:-])([a-z][a-z0-9-]*):([a-z][a-z0-9-]*)(?![\w:/-])")
HELP = {"--help"}
CODE_LANGS = docsamples.SHELL_LANGS | docsamples.YAML_LANGS | {""}
GENERATED = ("shapes", "starter")
HTML_REGION = r"<!--\s*generated:\s*{n}\s*-->(.*?)<!--\s*/generated:\s*{n}\s*-->"
MDX_REGION = r"\{{/\*\s*generated:\s*{n}\s*\*/\}}(.*?)\{{/\*\s*/generated:\s*{n}\s*\*/\}}"


@functools.lru_cache(maxsize=1)
def _cplat():
    import cplat
    return cplat


@functools.lru_cache(maxsize=1)
def _usage() -> dict[tuple[str, str | None], set[str]]:
    """Flags of the docstring's usage lines, per (noun or plumbing word, verb); a line without a verb is (word, None)."""
    out: dict[tuple[str, str | None], set[str]] = {}
    for line in (_cplat().__doc__ or "").splitlines():
        m = re.match(r"\s+cplat\s+([a-z][a-z0-9-]*)(?:\s+([a-z][a-z0-9|-]*))?", line)
        if not m:
            continue
        flags = set(FLAG.findall(line))
        verbs = m.group(2).split("|") if m.group(2) else [None]
        for verb in verbs:
            out.setdefault((m.group(1), verb), set()).update(flags)
        out.setdefault((m.group(1), None), set()).update(flags)
    return out


@functools.lru_cache(maxsize=None)
def _literals(module: str, depth: int = 2) -> frozenset[str]:
    """`"--x"` string literals of a scripts/cplat module and of the modules it imports, up to `depth`."""
    path = CPLAT_DIR / f"{module}.py"
    if not path.is_file():
        return frozenset()
    text = path.read_text()
    found = set(LITERAL.findall(text))
    if depth > 0:
        for name in set(IMPORT.findall(text)):
            if name != module:
                found |= _literals(name, depth - 1)
    return frozenset(found)


@functools.lru_cache(maxsize=1)
def _shapes() -> list[dict]:
    return yaml.safe_load((ROOT / "shapes.yml").read_text())["shapes"]


def _is_declared(entry: dict) -> bool:
    return (entry.get("detection") or {}).get("declared") is not None


def shape_ids() -> list[str]:
    return [e["id"] for e in _shapes()]


def _agent_exists(plugin: str, agent: str) -> bool:
    return (ROOT / "plugins" / plugin / "agents" / f"{agent}.md").is_file()


def _resolve(a: str, b: str | None) -> tuple[str | None, str | None]:
    """(module, problem) of `cplat <a> [<b>]`; `runs` is checked before MOVED, which also lists it."""
    c = _cplat()
    if a == "runs":
        return "runlist", None
    if a in c.MOVED:
        return None, f"cplat {a} is cplat {c.MOVED[a]} since 5.0"
    if a in c.PLUMBING:
        return c.PLUMBING[a], None
    if a in c.NOUNS:
        verbs = c.NOUNS[a]
        if b is None or b.startswith("<"):
            return None, None
        if b not in verbs:
            return None, f"cplat {a} has no verb {b} (verbs: {' '.join(sorted(verbs))})"
        return verbs[b][0], None
    return None, f"cplat {a} is not a cplat command"


def _cplat_refs(snippet: str, at: str) -> list[str]:
    problems = []
    for m in CPLAT.finditer(snippet):
        a, b = m.group(1), m.group(2)
        module, problem = _resolve(a, b)
        if problem:
            problems.append(f"{at} {problem}")
            continue
        if module is None:
            continue
        rest = QUOTED.sub("", snippet[m.end():])
        rest = SEGMENT_END.split(rest, 1)[0]
        sub = f"{a} {b}" if a in _cplat().NOUNS else a
        known = _literals(module) | _usage().get((a, b), set()) | _usage().get((a, None), set()) | HELP
        for flag in FLAG.findall(rest):
            if flag not in known:
                problems.append(f"{at} cplat {sub} has no {flag}")
    return problems


def _shape_refs(snippet: str, at: str, recipes: set[str], span: bool) -> list[str]:
    ids = shape_ids()
    found = [m.group(1) for m in SHAPE_KEY.finditer(snippet)] + [m.group(1) for m in ADOPT_TYPE.finditer(snippet)]
    problems = [f"{at} shape {x} is not in shapes.yml (shapes: {', '.join(ids)})" for x in found if x not in ids]
    for m in TEMPLATE_PATH.finditer(snippet):
        if not (ROOT / "templates" / m.group(1)).is_dir() and m.group(1) not in ids:
            problems.append(f"{at} shape {m.group(1)} is not in shapes.yml (shapes: {', '.join(ids)})")
    if span and SHAPE_SPAN.match(snippet) and snippet not in ids and snippet not in recipes:
        problems.append(f"{at} shape {snippet} is not in shapes.yml (shapes: {', '.join(ids)})")
    return problems


def _agent_refs(snippet: str, at: str) -> list[str]:
    plugins = {p.name for p in (ROOT / "plugins").iterdir() if p.is_dir()}
    return [f"{at} {m.group(1)}:{m.group(2)} names no agent (plugins/{m.group(1)}/agents/{m.group(2)}.md)"
            for m in AGENT.finditer(snippet) if m.group(1) in plugins and not _agent_exists(m.group(1), m.group(2))]


def _regions(text: str, name: str) -> list[re.Match]:
    return [m for pat in (HTML_REGION, MDX_REGION) for m in re.finditer(pat.format(n=name), text, re.S)]


def generated_lines(text: str) -> set[int]:
    """1-based numbers of the lines inside generated regions (other rules leave them out)."""
    out: set[int] = set()
    for name in GENERATED:
        for m in _regions(text, name):
            first = text.count("\n", 0, m.start(1)) + 1
            out |= set(range(first, first + m.group(1).count("\n") + 1))
    return out


def render_starter(starter: tuple[str, ...] | list[str]) -> str:
    names = [f"`{s}`" for s in starter]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def render_shapes() -> str:
    rows = ["| Shape | What it is | Deployable | Status |", "|---|---|---|---|"]
    for e in _shapes():
        if _is_declared(e):
            continue
        stack = e.get("default_stack") or {}
        what = " / ".join(str(stack[k]) for k in ("language", "framework") if stack.get(k)) or "gitops"
        rows.append(f"| `{e['id']}` | {what} | {'yes' if e.get('deployable') else 'no'} | {e.get('status', '')} |")
    return "\n".join(rows)


def render_shape_ids() -> str:
    return render_starter([e["id"] for e in _shapes() if not _is_declared(e)])


def _render(name: str, starter, inline: bool = False) -> str:
    """The starter set and, in an inline region (no line break inside), the shape ids render as one phrase."""
    if name == "starter":
        return render_starter(starter)
    return render_shape_ids() if inline else render_shapes()


def _stale(text: str, rel: str, starter) -> list[str]:
    out = []
    for name in GENERATED:
        for m in _regions(text, name):
            if m.group(1).strip() != _render(name, starter, "\n" not in m.group(1)).strip():
                n = text.count("\n", 0, m.start()) + 1
                out.append(f"{rel}:{n}: generated {name} list is out of date: run python scripts/check-docs.py --write-generated")
    return out


def write_generated(page: Path, starter) -> bool:
    """Rewrite the generated regions of a page; True when the file changed."""
    text = page.read_text()
    new = text
    for name in GENERATED:
        for pat in (HTML_REGION, MDX_REGION):
            def sub(m: re.Match, name=name) -> str:
                inline = "\n" not in m.group(1)
                body = _render(name, starter, inline)
                inner = body if name == "starter" or inline else f"\n{body}\n"
                whole = m.group(0)
                return whole[:m.start(1) - m.start()] + inner + whole[m.end(1) - m.start():]
            new = re.sub(pat.format(n=name), sub, new, flags=re.S)
    if new != text:
        page.write_text(new)
    return new != text


LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+`?[\w-]+`?\s*$")  # an item that is one bare name


def _word(w: str, line: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", line) is not None


def _hand_written(text: str, skip: set[int], rel: str, starter) -> list[str]:
    """A starter set or a full shape list written outside a generated region fails (AC-225.6)."""
    ids, lines, out = shape_ids(), text.splitlines(), []
    start_msg = "hand-written starter set outside a generated starter region: wrap it in <!-- generated: starter --> (check-docs.py --write-generated)"
    shape_msg = "hand-written shape list outside a generated shapes region: wrap it in <!-- generated: shapes --> (check-docs.py --write-generated)"

    def n_ids(line: str) -> int:
        return sum(_word(i, line) for i in ids)

    for n, line in enumerate(lines, 1):
        if n in skip:
            continue
        if all(_word(w, line) for w in starter):
            out.append(f"{rel}:{n}: {start_msg}")
        if n_ids(line) >= 8:
            out.append(f"{rel}:{n}: {shape_msg}")
    n = 0
    while n < len(lines):  # runs of list items, one name per item
        if n + 1 in skip or not LIST_ITEM.match(lines[n]):
            n += 1
            continue
        end = n
        while end < len(lines) and end + 1 not in skip and LIST_ITEM.match(lines[end]):
            end += 1
        run = "\n".join(lines[n:end])
        if end - n > 1 and all(_word(w, run) for w in starter):
            out.append(f"{rel}:{n + 1}: {start_msg}")
        if n_ids(run) >= 8:
            out.append(f"{rel}:{n + 1}: {shape_msg}")
        n = end
    return out


def check_refs(page: Path, rel: str, recipes: set[str], starter) -> list[str]:
    """Problem lines of the rule `code-refs`."""
    text = page.read_text()
    skip = generated_lines(text)
    problems = _stale(text, rel, starter) + _hand_written(text, skip, rel, starter)
    lines = text.splitlines()
    in_block: set[int] = set()

    def scan(snippet: str, n: int, span: bool) -> None:
        at = f"{rel}:{n}:"
        problems.extend(_cplat_refs(snippet, at))
        problems.extend(_shape_refs(snippet, at, recipes, span))
        problems.extend(_agent_refs(snippet, at))

    for b in docsamples.blocks(page):
        body = b.text.splitlines() if b.text else []
        in_block |= set(range(b.line, b.line + len(body) + 2))
        if b.lang in CODE_LANGS and b.marker != "output":
            for i, line in enumerate(body):
                if (n := b.line + 1 + i) not in skip:
                    scan(line, n, False)
    for n, line in enumerate(lines, 1):
        if n in in_block or n in skip:
            continue
        for span in CODE_SPAN.findall(line):
            scan(span, n, True)
    return list(dict.fromkeys(problems))
