"""Reuse a green local `devbox run ci` when only docs changed since (P5 of the j40 build analysis).

Public API:

  code_hash(repo) -> str | None     sha256 over the path and content of every non-doc file git sees (tracked and untracked,
                                    not ignored); None when git cannot list them
  record_green(repo) -> None        after a green `ci` (`cplat quiet ci`, `cplat component ship pr`): remember the hash
  reusable(repo) -> str | None      the line to print when the remembered green run has the current hash, else None

A doc is `docs/**`, a `*.md` at the repo root, or `CHANGELOG.md`; any other change runs `ci` again. The record lives in
the checkout's git dir (`cplat-ci-green.json`), never pushed. The platform repo never reuses: its `ci` checks docs.
GitHub CI still runs everything. Nothing here raises into a caller.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path

import core

RECORD = "cplat-ci-green.json"


def is_doc(path: str) -> bool:
    return path.startswith("docs/") or path == "CHANGELOG.md" or ("/" not in path and path.endswith(".md"))


def _root(repo: Path) -> Path | None:
    out = core.run(["git", "rev-parse", "--show-toplevel"], cwd=repo, check=False).stdout.strip()
    return Path(out) if out else None


def code_hash(repo: Path) -> str | None:
    root = _root(repo)
    if root is None:
        return None
    p = core.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=root, check=False)
    if p.returncode != 0:
        return None
    h = hashlib.sha256()
    for rel in sorted(set(f for f in p.stdout.split("\0") if f)):
        if is_doc(rel):
            continue
        f = root / rel
        h.update(rel.encode() + b"\0")
        try:
            if f.is_symlink():
                h.update(b"L" + os.readlink(f).encode())
            elif f.is_file():
                h.update(b"F" + hashlib.sha256(f.read_bytes()).digest())
            else:
                h.update(b"-")          # tracked but deleted in the working tree
        except OSError:
            h.update(b"?")
        h.update(b"\0")
    return h.hexdigest()


def _path(repo: Path) -> Path | None:
    gd = core.git_dir(repo)
    return gd / RECORD if gd else None


def _platform(repo: Path) -> bool:
    try:
        import settings
        return settings.declared_shape(repo) == "platform"
    except Exception:  # noqa: BLE001  (an unreadable declaration never reuses)
        return True


def record_green(repo: Path) -> None:
    try:
        f = _path(repo)
        digest = code_hash(repo)
        if f is None or digest is None:
            return
        head = core.run(["git", "rev-parse", "HEAD"], cwd=repo, check=False).stdout.strip()
        f.write_text(json.dumps({"hash": digest, "head": head,
                                 "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}) + "\n")
    except Exception:  # noqa: BLE001  (recording never changes the gate)
        pass


def reusable(repo: Path) -> str | None:
    try:
        if _platform(repo):
            return None
        f = _path(repo)
        if f is None or not f.is_file():
            return None
        rec = json.loads(f.read_text())
        if not rec.get("hash") or rec.get("hash") != code_hash(repo):
            return None
        return f"ci reused: green `devbox run ci` at {str(rec.get('head') or '?')[:7]} ({rec.get('at', '?')}), only docs changed since"
    except Exception:  # noqa: BLE001
        return None
