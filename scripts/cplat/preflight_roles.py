"""The shell commands each agent a run starts is expected to use, shown as `probe:` lines (spec 297, AC-297.1)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import preflight_rules
from preflight_agents import BUILD_ROLES, Agent


@dataclass
class RoleProbe:
    role: str                   # "coder"
    type: str                   # "svc:coder"
    definition: Path | None     # the winning definition
    layer: str                  # where it was found
    commands: list[str]


def _commands(role: str, folder: Path, specs: list[str], base: str) -> list[str]:
    coder = preflight_rules.coder_commands(folder, specs)
    if role == "coder":
        return coder
    if role == "tester":
        scripts = [c for c in coder if c.startswith("devbox run ")] or ["devbox run test"]
        return [preflight_rules.ADD, preflight_rules.COMMIT, *scripts]
    return [f"git diff {base}...HEAD", f"git log --oneline {base}..HEAD"]


def role_commands(folder: Path, specs: list[str], agents: list[Agent], base: str) -> list[RoleProbe]:
    """One probe per shell-using build agent, in the given order."""
    return [RoleProbe(a.role, a.type, a.path, a.layer, _commands(a.role, folder, specs, base))
            for a in agents if a.role in BUILD_ROLES and a.bash]


def lines(probes: list[RoleProbe]) -> list[str]:
    """`probe: <role>: <command>; <command>…`, one line per agent."""
    return [f"probe: {p.role}: {'; '.join(p.commands)}" for p in probes]
