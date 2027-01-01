"""Spec 263: the six public `cplat --json` outputs and their schema page, docs/JSON-OUTPUTS.md (design.md "Contract").

The page also lists two documents that travel between machines (the claim `cplat dispatch claim` prints and the outcome
`cplat dispatch build-claim` writes): DOCUMENTS names them. It lists two line formats of `cplat events` (spec 282): STREAMS names the
event line and the control line. PUBLIC is OUTPUTS plus DOCUMENTS plus STREAMS. `parse_page` reads OUTPUTS by default; the release
comparison and the house rule (`schema_problems`) read PUBLIC.

  parse_page(text, names=OUTPUTS) -> {name: Output}  the page's tables of those names; raises PageError (with the line number)
  check_output(output, doc) -> [problem]        a document against its table; [] when it conforms
  reached(output, docs) -> {path}               the paths with a non-null value in at least one document
  compare(old, new, since) -> [problem]         two pages: what disappeared or changed without a higher schema number
  raised(old, new) -> {name: (old, new)}        the outputs whose schema number went up
  latest_release(repo) -> tag | None            the newest `v*` tag reachable from HEAD
  page_at(repo, ref) -> text | None             the page at a ref, None when it has none
  names_raise(text, name, schema) -> bool       a changelog fragment names the output and `schema <n>`
  schema_problems(repo) -> [problem]            the house rule `json-schema`: a raised number needs a fragment
  PAGE, OUTPUTS, DOCUMENTS, STREAMS, PUBLIC, TYPES, PageError, Field, Output

Nothing here prints. Git runs without a shell and a failure gives None. See docs/JSON-OUTPUTS.md for the page format.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

PAGE = "docs/JSON-OUTPUTS.md"
OUTPUTS = ("cplat next --json", "cplat needs --json", "cplat dispatch status --json",
           "cplat dispatch plan --json", "cplat dispatch report --json", "cplat runs --json")
DOCUMENTS = ("cplat dispatch claim", "cplat dispatch build-claim")
STREAMS = ("cplat events", "cplat events (control line)")
PUBLIC = OUTPUTS + DOCUMENTS + STREAMS
TYPES = ("string", "integer", "number", "boolean", "object", "array")
NULLS = ("no", "yes", "absent")

ROW = re.compile(r"^\| `(?P<path>[^`]+)` \| (?P<type>string|integer|number|boolean|object|array) \| "
                 r"(?P<null>no|yes|absent) \| (?P<meaning>.+?) \|$")
HEAD = re.compile(r"^\| Field \| Type \| Null \| Meaning \|$")
RULE = re.compile(r"^\|[-| :]+\|$")
HEADING = re.compile(r"^## `(?P<name>[^`]+)`\s*$")
SCHEMA_LINE = re.compile(r"^Schema:\s*(?P<n>\d+)\s*$")


class PageError(ValueError):
    """The page does not follow the format; the message names the line number and why."""


@dataclass(frozen=True)
class Field:
    path: str
    type: str
    null: str
    meaning: str


@dataclass(frozen=True)
class Output:
    name: str
    schema: int
    fields: dict[str, Field]


def _parent(path: str) -> str:
    segs = path.split(".")
    last = segs[-1]
    if last.endswith("[]"):
        return ".".join([*segs[:-1], last[:-2]])
    parent = ".".join(segs[:-1])
    return parent[:-2] if parent.endswith("[]") else parent


def parse_page(text: str, names: tuple[str, ...] = OUTPUTS) -> dict[str, Output]:
    out: dict[str, Output] = {}
    name: str | None = None
    start = 0
    schema: int | None = None
    fields: dict[str, Field] = {}

    def close() -> None:
        if name is None:
            return
        if schema is None:
            raise PageError(f"line {start}: section `{name}` has no `Schema: <n>` line")
        out[name] = Output(name, schema, fields)

    for no, line in enumerate(text.splitlines(), 1):
        m = HEADING.match(line)
        if line.startswith("## "):
            close()
            name, schema, fields, start = None, None, {}, no
            if m and m["name"] in names:
                if m["name"] in out:
                    raise PageError(f"line {no}: section `{m['name']}` appears twice")
                name = m["name"]
            continue
        if name is None:
            continue
        s = SCHEMA_LINE.match(line)
        if s:
            schema = int(s["n"])
            continue
        if not line.startswith("|") or HEAD.match(line) or RULE.match(line):
            continue
        if schema is None:
            raise PageError(f"line {no}: table row before the `Schema: <n>` line of `{name}`")
        r = ROW.match(line)
        if not r:
            raise PageError(f"line {no}: not a row of the form | `path` | type | null | meaning |: {line}")
        path = r["path"]
        if path in fields:
            raise PageError(f"line {no}: duplicate path `{path}` in `{name}`")
        parent = _parent(path)
        if parent and parent not in fields:
            raise PageError(f"line {no}: `{path}` has no parent row `{parent}` before it in `{name}`")
        fields[path] = Field(path, r["type"], r["null"], r["meaning"])
    close()
    return out


def _type_of(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    return type(value).__name__


def _fits(expected: str, value: object) -> bool:
    actual = _type_of(value)
    return actual == expected or (expected == "number" and actual == "integer")


_MISSING = object()


def _values(path: str, doc: dict) -> list[object]:
    """The values at `path`, `_MISSING` for a key that is absent; nothing under a null, missing or mistyped parent."""
    segs = path.split(".")
    contexts: list[object] = [doc]
    for seg in segs[:-1]:
        key, step = (seg[:-2], True) if seg.endswith("[]") else (seg, False)
        nxt: list[object] = []
        for ctx in contexts:
            if not isinstance(ctx, dict):
                continue
            v = ctx.get(key)
            if step and isinstance(v, list):
                nxt.extend(v)
            elif not step and isinstance(v, dict):
                nxt.append(v)
        contexts = nxt
    last = segs[-1]
    found: list[object] = []
    for ctx in contexts:
        if not isinstance(ctx, dict):
            continue
        if last.endswith("[]"):
            v = ctx.get(last[:-2])
            if isinstance(v, list):
                found.extend(v)
        else:
            found.append(ctx[last] if last in ctx else _MISSING)
    return found


def check_output(output: Output, doc: dict) -> list[str]:
    problems: list[str] = []
    n = output.name
    carried = doc.get("schema") if isinstance(doc, dict) else None
    if isinstance(carried, bool) or carried != output.schema or not isinstance(carried, int):
        problems.append(f"{n}: schema: the page names {output.schema}, the output carries {carried!r}")
    if n in STREAMS and isinstance(doc, dict):      # a line of `cplat events` holds no other text (AC-282.2)
        problems.extend(f"{n}: {key}: not on the page" for key in doc if key not in output.fields)
    for path, field in output.fields.items():
        if path == "schema":
            continue
        for value in _values(path, doc):
            if value is _MISSING:
                if field.null != "absent":
                    problems.append(f"{n}: {path}: missing")
                    break
            elif value is None:
                if field.null != "yes":
                    problems.append(f"{n}: {path}: null, the page lists {field.type} without null")
                    break
            elif not _fits(field.type, value):
                problems.append(f"{n}: {path}: {_type_of(value)} where the page lists {field.type}")
                break
    return problems


def reached(output: Output, docs: list[dict]) -> set[str]:
    found: set[str] = set()
    for path in output.fields:
        for doc in docs:
            if any(v is not _MISSING and v is not None for v in _values(path, doc)):
                found.add(path)
                break
    return found


def compare(old: dict[str, Output], new: dict[str, Output], since: str = "the latest release") -> list[str]:
    problems: list[str] = []
    for name, before in old.items():
        after = new.get(name)
        if after is not None and after.schema > before.schema:
            continue
        tail = f"since {since} without a higher schema (still {before.schema})"
        for path, f in before.fields.items():
            g = after.fields.get(path) if after else None
            if g is None:
                problems.append(f"{name}: {path}: removed from the page {tail}")
            elif g.type != f.type:
                problems.append(f"{name}: {path}: type changed from {f.type} to {g.type} {tail}")
            elif g.null != f.null and g.null != "no":
                problems.append(f"{name}: {path}: null changed from {f.null} to {g.null} {tail}")
    return problems


def raised(old: dict[str, Output], new: dict[str, Output]) -> dict[str, tuple[int, int]]:
    return {n: (old[n].schema, o.schema) for n, o in new.items() if n in old and o.schema > old[n].schema}


def _git(repo: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def latest_release(repo: Path) -> str | None:
    out = _git(repo, "describe", "--tags", "--abbrev=0", "--match", "v*", "HEAD")
    return out.strip() or None if out is not None else None


def page_at(repo: Path, ref: str) -> str | None:
    return _git(repo, "show", f"{ref}:{PAGE}")


def names_raise(text: str, name: str, schema: int) -> bool:
    return name in text and re.search(rf"schema\s+{schema}\b", text, re.I) is not None


def schema_problems(repo: Path) -> list[str]:
    import platrelease_changelog

    repo = Path(repo)
    page = repo / PAGE
    if not page.is_file():
        return []
    tag = latest_release(repo)
    if tag is None:
        return []
    base = page_at(repo, tag)
    if base is None:
        return []
    try:
        current = parse_page(page.read_text(), names=PUBLIC)
    except PageError as e:
        return [f"json-schema: {PAGE}: {e}"]
    try:
        baseline = parse_page(base, names=PUBLIC)
    except PageError:
        baseline = {}
    fragments = [text for _, text in platrelease_changelog.read_fragments(repo)]
    problems = []
    for name, (old, new) in raised(baseline, current).items():
        if not any(names_raise(t, name, new) for t in fragments):
            problems.append(f'json-schema: {name} raised to schema {new} ({tag}: {old}); add a fragment '
                            f'docs/changelog.d/<id>-<slug>.<breaking|changed>.md that names "{name}" and "schema {new}"')
    return problems
