"""Fault keys, the take-over rule and the order of a round of the one-session fault check (spec 294).

Pure functions apart from reading the mutated files. A fault is found again in a later round by `key`, not by its line:
a line that moved keeps its key, an edited line gets a new one. A `caught` of an earlier round is taken over only when
nothing it depends on changed; the faults of a round are queued survivors first, then one per file, then in rotation.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from mutation import Mutant, _is_test_file

SETUP_FILES = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "devbox.json")


def key(file: str, what: str, segment: str, line_text: str, occurrence: int) -> str:
    """16 hex digits naming a fault: file, kind, the node's source text, its stripped line and the occurrence index."""
    raw = "\0".join([file, what, segment, line_text, str(occurrence)])
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _segment(source: str, start: tuple[int, int], end: tuple[int, int]) -> str:
    """The text of a node (1-based lines, UTF-8 byte columns, as `ast` reports them)."""
    lines = source.splitlines(keepends=True)
    offs = [0]
    for ln in lines:
        offs.append(offs[-1] + len(ln.encode()))
    raw = source.encode()
    return raw[offs[start[0] - 1] + start[1]:offs[end[0] - 1] + end[1]].decode(errors="replace")


def keyed(root: Path, found: list[Mutant]) -> list[dict]:
    """Fault records in file, line, column order, each with its key; equal faults get different occurrence indexes."""
    texts: dict[str, str] = {}
    records: list[dict] = []
    seen: dict[tuple[str, str, str, str], int] = {}
    for m in sorted(found, key=lambda x: (x.file, x.line, x.start)):
        if m.file not in texts:
            try:
                texts[m.file] = (root / m.file).read_text()
            except OSError:
                texts[m.file] = ""
        source = texts[m.file]
        lines = source.splitlines()
        line_text = lines[m.line - 1].strip() if 0 < m.line <= len(lines) else ""
        prefix = (m.file, m.what, _segment(source, m.start, m.end), line_text)
        occurrence = seen.get(prefix, 0)
        seen[prefix] = occurrence + 1
        records.append({"key": key(*prefix, occurrence), "file": m.file, "line": m.line, "what": m.what, "source": line_text,
                        "result": "untried", "by": None, "carried": False, "not_tried_again": False})
    return records


def test_roots(globs: list[str]) -> list[str]:
    """The literal leading directories of the test globs, with a trailing `/`: `tests/**/*.py` gives `tests/`."""
    roots: list[str] = []
    for glob in globs:
        parts = glob.split("/")[:-1]
        literal: list[str] = []
        for part in parts:
            if any(c in part for c in "*?["):
                break
            literal.append(part)
        root = "/".join(literal) + "/" if literal else ""
        if root and root not in roots:
            roots.append(root)
    return roots


def is_setup_file(path: str, test_roots: list[str]) -> bool:
    """A file every test may depend on: any conftest.py, a non-test .py under a test root, a config file at the root."""
    if path.rsplit("/", 1)[-1] == "conftest.py":
        return True
    if path in SETUP_FILES:
        return True
    return path.endswith(".py") and not _is_test_file(path) and any(path.startswith(r) for r in test_roots)


def plan(faults: list[dict], prior: dict | None, changed: set[str], setup_changed: bool) -> tuple[list[dict], list[dict]]:
    """(queue, carried): the faults to try in this round in order, and the earlier catches taken over."""
    earlier = {f["key"]: f for f in (prior or {}).get("faults", []) if f.get("key")}
    carried: list[dict] = []
    survivors: list[dict] = []
    rest: list[dict] = []
    for fault in sorted(faults, key=lambda f: (f["file"], f["line"])):
        old = earlier.get(fault["key"])
        if old and old.get("result") == "caught" and old.get("by") and not setup_changed \
                and fault["file"] not in changed and old["by"] not in changed:
            fault.update(result="caught", by=old["by"], carried=True)
            carried.append(fault)
        elif old and old.get("result") == "survivor":
            survivors.append(fault)
        else:
            rest.append(fault)
    covered = {f["file"] for f in carried} | {f["file"] for f in survivors}
    first: list[dict] = []
    for fault in rest:
        if fault["file"] not in covered:
            covered.add(fault["file"])
            first.append(fault)
    remaining = [f for f in rest if not any(f is x for x in first)]
    by_file: dict[str, list[dict]] = {}
    for fault in remaining:
        by_file.setdefault(fault["file"], []).append(fault)
    rotation: list[dict] = []
    columns = [by_file[name] for name in sorted(by_file)]
    for i in range(max((len(c) for c in columns), default=0)):
        rotation.extend(c[i] for c in columns if i < len(c))
    return survivors + first + rotation, carried
