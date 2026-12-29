"""A frozen test that only follows a path `main` renamed passes alone (spec 269, AC-269.5).

`judge` compares the old and the new text of a refused test file: when
substituting the paths `main` renamed since the red commit turns the old text
into the new one exactly, nothing else changed, so no approval is needed.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


def _git(root: Path, *args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    except OSError:
        return 1, ""
    return p.returncode, p.stdout


def _main_ref(root: Path) -> str | None:
    for ref in ("origin/main", "main"):
        if _git(root, "rev-parse", "--verify", "-q", ref)[0] == 0:
            return ref
    return None


def _dir_pairs(old: str, new: str) -> list[tuple[str, str]]:
    """Directory pairs the common path suffix of a renamed file implies."""
    o, n = old.split("/"), new.split("/")
    pairs = []
    # drop the common trailing parts one at a time: a/x/f.py -> b/x/f.py gives a/x -> b/x, a -> b
    while len(o) > 1 and len(n) > 1 and o[-1] == n[-1]:
        o, n = o[:-1], n[:-1]
        if o != n:
            pairs.append(("/".join(o), "/".join(n)))
    return pairs


def _candidates(root: Path, base: str, ref: str) -> list[tuple[str, str]]:
    rc, out = _git(root, "log", "-M", "--diff-filter=R", "--name-status", "--format=", f"{base}..{ref}")
    if rc != 0:
        return []
    seen: dict[tuple[str, str], None] = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or not parts[0].startswith("R"):
            continue
        old, new = parts[1], parts[2]
        seen.setdefault((old, new), None)
        for pair in _dir_pairs(old, new):
            seen.setdefault(pair, None)
    return list(seen)


def _counts(root: Path, ref: str, old: str, new: str) -> bool:
    """The old path is gone from `ref` and the new one exists there."""
    if _git(root, "cat-file", "-e", f"{ref}:{old}")[0] == 0:
        return False
    if _git(root, "ls-tree", ref, old)[1].strip():
        return False
    return _git(root, "cat-file", "-e", f"{ref}:{new}")[0] == 0


def judge(root: Path, red: str, old: str, new: str) -> str | None:
    """`path renamed on main: <old> -> <new>` when only renamed paths differ, else None. Never raises."""
    try:
        return _judge(Path(root), red, old, new)
    except Exception:  # noqa: BLE001 - a git failure means "not a rename", never an error
        return None


def _judge(root: Path, red: str, old: str, new: str) -> str | None:
    ref = _main_ref(root)
    if ref is None:
        return None
    rc, base = _git(root, "merge-base", red, ref)
    if rc != 0 or not base.strip():
        return None
    pairs = [(o, n) for o, n in _candidates(root, base.strip(), ref) if _counts(root, ref, o, n)]
    if not pairs:
        return None
    mapping = dict(pairs)
    # longest old path first, so a file pair wins over the folder that contains it
    ordered = sorted(mapping, key=len, reverse=True)
    pattern = re.compile(r"(?<![\w./-])(" + "|".join(re.escape(p) for p in ordered) + r")(?![\w.-])")
    used: list[str] = []

    def sub(m: re.Match[str]) -> str:
        if m.group(1) not in used:
            used.append(m.group(1))
        return mapping[m.group(1)]

    if pattern.sub(sub, old) != new or not used:
        return None
    return "path renamed on main: " + ", ".join(f"{o} -> {mapping[o]}" for o in used)
