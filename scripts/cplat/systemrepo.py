"""Read, check and clone a system repo through `gh` (spec 248): the repo a component is listed in."""
from __future__ import annotations

import json
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import yaml

from core import PlatformError, run

MISSING = "not found or not readable with this gh login"
NOT_A_SYSTEM = "is not a system repo (no applications/<system>/system.yaml)"
NO_WRITE = "you cannot open a pull request in it (no write access)"
RAW = ["-H", "Accept: application/vnd.github.raw+json"]


@dataclass(frozen=True)
class SystemRepo:
    slug: str                      # owner/repo
    system: str                    # the one applications/<system>/
    components: dict[str, str]     # component name -> repo slug ("" when the entry names none)


def gh(args: list[str]) -> str:
    """`gh` wrapper (tests replace this); raises PlatformError when gh fails."""
    return run(["gh", *[str(a) for a in args]]).stdout


def _fail(slug: str, reason: str) -> PlatformError:
    return PlatformError(f"{slug}: {reason}")


def _permissions(slug: str) -> dict:
    try:
        return dict(json.loads(gh(["api", f"repos/{slug}"])).get("permissions") or {})
    except PlatformError:
        raise _fail(slug, MISSING) from None
    except (ValueError, AttributeError):
        raise _fail(slug, MISSING) from None


def _read(slug: str) -> tuple[SystemRepo, dict]:
    perms = _permissions(slug)
    try:
        listing = json.loads(gh(["api", f"repos/{slug}/contents/applications"]))
    except (PlatformError, ValueError):
        raise _fail(slug, NOT_A_SYSTEM) from None
    docs: dict[str, dict] = {}
    for entry in sorted(listing if isinstance(listing, list) else [], key=lambda e: str(e.get("name"))):
        if entry.get("type") != "dir":
            continue
        name = str(entry["name"])
        try:
            doc = yaml.safe_load(gh(["api", *RAW, f"repos/{slug}/contents/applications/{name}/system.yaml"]))
        except (PlatformError, yaml.YAMLError):
            continue
        docs[name] = doc if isinstance(doc, dict) else {}
    if not docs:
        raise _fail(slug, NOT_A_SYSTEM)
    if len(docs) > 1:
        raise _fail(slug, f"holds several systems ({', '.join(sorted(docs))})")
    (system, doc), = docs.items()
    comps = doc.get("components") or {}
    found = {str(n): str((c or {}).get("repo") or "") for n, c in comps.items()} if isinstance(comps, dict) else {}
    return SystemRepo(slug, system, found), perms


def read(slug: str) -> SystemRepo:
    """The system and the repos of its components; PlatformError(reason) when unreadable, not a system repo or several."""
    return _read(slug)[0]


def check(slug: str) -> SystemRepo:
    """`read` plus: the caller can open a pull request in it."""
    found, perms = _read(slug)
    if not any(perms.get(k) for k in ("push", "maintain", "admin")):
        raise _fail(slug, NO_WRITE)
    return found


def lists(repo: SystemRepo, component_slug: str) -> bool:
    """Whether the system lists the component: by repo slug (case-insensitive), else by name equal to the repo name."""
    want = component_slug.lower()
    if any(r and r.lower() == want for r in repo.components.values()):
        return True
    name = want.rsplit("/", 1)[-1]
    return any(not r and n.lower() == name for n, r in repo.components.items())


@contextmanager
def clone(slug: str) -> Iterator[Path]:
    """`gh repo clone` into a temp dir, removed afterwards."""
    with tempfile.TemporaryDirectory(prefix="cplat-system-") as tmp:
        dest = Path(tmp) / slug.rsplit("/", 1)[-1]
        try:
            run(["gh", "repo", "clone", slug, str(dest)])
        except PlatformError:
            raise _fail(slug, MISSING) from None
        yield dest
