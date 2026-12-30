"""One-to-one criterion-id retags of a frozen test file and their record in a spec on the default branch (spec 275)."""
from __future__ import annotations

import subprocess
from pathlib import Path

_STATUS_OK = {"approved", "building", "done"}


def pairs(old: str, new: str) -> list[tuple[str, str]] | None:
    """`[]` for equal id sets, the sorted (old, new) pairs of a one-to-one retag, else None."""
    import spec

    so, sn = spec.AC_ANY.findall(old), spec.AC_ANY.findall(new)
    if set(so) == set(sn):
        return []
    if len(so) != len(sn):
        return None
    old_ids, new_ids = set(so), set(sn)
    fwd: dict[str, str] = {}
    back: dict[str, str] = {}
    for o, n in zip(so, sn):
        if o == n:
            continue
        if o in new_ids or n in old_ids:
            return None
        if fwd.setdefault(o, n) != n or back.setdefault(n, o) != o:
            return None
    return sorted(fwd.items())


def _git(root: Path, *args: str) -> str | None:
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return proc.stdout if proc.returncode == 0 else None


def _spec_dir(entries: list[str], ac_id: str) -> str | None:
    num = ac_id[3:].split(".")[0]
    found = [e for e in entries if e == num or e.startswith(num + "-")]
    return found[0] if len(found) == 1 else None


def _text_at(root: Path, ref: str, name: str) -> str | None:
    text = _git(root, "show", f"{ref}:docs/specs/{name}/spec.md")
    if text is None:
        return None
    import spec
    import yaml

    m = spec.FRONT.match(text)
    if not m:
        return None
    try:
        front = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return None
    if not isinstance(front, dict) or str(front.get("status", "")).strip() not in _STATUS_OK:
        return None
    return text


def recorded_in(root: Path, pair: tuple[str, str], ref: str | None) -> str | None:
    """The id of the spec at `ref` that records the retag `pair`, else None."""
    if ref is None:
        return None
    import spec
    import spec_replace

    listing = _git(root, "ls-tree", "--name-only", ref, "docs/specs/")
    if listing is None:
        return None
    entries = [Path(ln.strip()).name for ln in listing.splitlines() if ln.strip()]
    a, b = pair
    name = _spec_dir(entries, a)
    text = _text_at(root, ref, name) if name else None
    if text is not None:
        for line in text.splitlines():
            m = spec_replace.SUPERSEDED.match(line)
            if m and m.groups() == (a, b):
                return name
    name = _spec_dir(entries, b)
    text = _text_at(root, ref, name) if name else None
    if text is not None:
        m = spec.FRONT.match(text)
        body = m.group(2) if m else text
        for line in spec.sections(body).get("acceptance criteria", "").splitlines():
            lm = spec.AC_LINE.match(line)
            if not lm or lm.group(1) or lm.group(2) != b:
                continue
            mk = spec_replace.MARKER.search(line)
            if mk and mk.group(1) == a:
                return name
    return None


def apply(old: str, pairs: list[tuple[str, str]]) -> str:
    """Replace each AC id of `old` that is a pair's first element with its second, by match span."""
    import spec

    mapping = dict(pairs)
    out = old
    for m in reversed(list(spec.AC_ANY.finditer(old))):
        new = mapping.get(m.group(0))
        if new is not None:
            out = out[:m.start()] + new + out[m.end():]
    return out


def describe(pairs: list[tuple[str, str]]) -> str:
    return ", ".join(f"{a} -> {b}" for a, b in pairs)
