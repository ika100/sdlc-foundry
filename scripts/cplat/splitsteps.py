"""The refusal of a system repo with several systems and the numbered steps to split it (spec 248, AC-248.6).

`/platform:update` raises `refusal(repo)` after the 4.x check, `--migrate` and `--dry-run` included: a repo holds one system from 6.0.
The migration of spec 247 reuses it."""
from __future__ import annotations

from pathlib import Path

import yaml

import core
from core import PlatformError


def systems(repo: Path) -> list[str]:
    """The systems of a repo by name: every `applications/<name>/` with a system.yaml."""
    return sorted({p.parent.name for p in (repo / "applications").glob("*/system.yaml")})


def keeper(repo_name: str, names: list[str]) -> str:
    """The system that stays: the one whose name the repo carries (`<system>-gitops`), else the first by name."""
    ordered = sorted(names)
    return next((n for n in ordered if repo_name == f"{n}-gitops"), ordered[0])


def owner(repo: Path) -> str:
    """The owner from origin, else `github_org` of the answers."""
    origin = core.origin_remote(repo)
    if origin:
        return origin[1].split("/", 1)[0]
    try:
        answers = yaml.safe_load((repo / ".copier-answers.yml").read_text()) or {}
    except (OSError, yaml.YAMLError):
        answers = {}
    return str(answers.get("github_org") or "<owner>")


def components(app_dir: Path) -> list[str]:
    """The component names of a system, from `system.yaml`."""
    f = app_dir / "system.yaml"
    if not f.is_file():
        return []
    try:
        doc = yaml.safe_load(f.read_text()) or {}
    except yaml.YAMLError:
        return []
    value = doc.get("components") if isinstance(doc, dict) else None
    return sorted(str(k) for k in value) if isinstance(value, dict) else []


def text(repo: Path, names: list[str]) -> str:
    """The message of the refusal: the first line, then one block of five steps per system that moves, in name order."""
    stay = keeper(repo.name, names)
    who = owner(repo)
    lines = [f"this repo holds {len(names)} systems ({', '.join(names)}): a repo holds one system from 6.0; nothing was changed. Split it first:"]
    for s in (n for n in names if n != stay):
        slug = f"{who}/{s}-gitops"
        lines += [
            f"{s} moves to {slug} ({stay} stays here):",
            f"  1. create {slug} and copy applications/{s}/ into it",
            f"  2. run devbox run render in {slug} and compare its applications/{s}/ with applications/{s}/ here",
            f"  3. in the cluster repo: /cluster:remove {s}, then /cluster:add {slug} (the application names stay the same)",
        ]
        lines += [f"  4. /component:add {c} --system {slug}" for c in components(repo / "applications" / s)]
        lines.append(f"  5. only after the cluster's system-{s} application is synced from {slug}, remove applications/{s}/ here; "
                     f"removing it earlier lets Argo CD prune the workloads of {s}")
    return "\n".join(lines)


def refusal(repo: Path) -> PlatformError | None:
    """The error for a repo with more than one system (no hint), else None."""
    names = systems(repo)
    if len(names) < 2:
        return None
    return PlatformError(text(repo, names))
