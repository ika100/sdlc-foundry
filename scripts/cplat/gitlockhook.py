"""cplat gitlock hook: the PreToolUse hook that clears a stale `index.lock` before a git write an agent runs itself (#1832).

`core.run` and `gitlock.clear` only protect git calls `cplat` makes. When an unattended agent calls `git add` or `git commit`
itself and a killed git left an empty lock behind, the run stopped with "needs you". This hook runs before each Bash call of an
unattended run (CPLAT_UNIT or CPLAT_HEADLESS set); when the command writes the index it calls `gitlock.clear`, whose rules
stay: only an empty lock that no live git process holds is removed, and the removal is printed. A non-empty lock or one a live
git holds is left alone and said so. The hook never blocks a call: it always exits 0.

  cplat gitlock hook      the PreToolUse hook (JSON on stdin)
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import gitlock

# `git` (with global options such as -C <dir>) followed by a subcommand that takes the index lock.
_WRITE = re.compile(
    r"(?:^|[;&|(`\s])git(?:\s+(?:-C\s+\S+|-c\s+\S+|--[\w-]+(?:=\S+)?))*\s+"
    r"(?:add|commit|rm|mv|reset|restore|checkout|switch|merge|rebase|cherry-pick|revert|stash|pull|apply|am|clean)\b")


def writes_index(command: str) -> bool:
    """True when the shell command runs a git subcommand that takes the index lock."""
    return bool(_WRITE.search(command or ""))


def unattended(env: dict[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return bool(env.get("CPLAT_UNIT")) or env.get("CPLAT_HEADLESS") == "1"


def handle(event: dict, env: dict[str, str] | None = None) -> bool:
    """Clear a stale lock for a Bash event that writes the index in an unattended run. True when one was removed."""
    if not unattended(env) or event.get("tool_name") != "Bash":
        return False
    command = (event.get("tool_input") or {}).get("command", "")
    if not isinstance(command, str) or not writes_index(command):
        return False
    return gitlock.clear(Path(str(event.get("cwd") or ".")), "before an agent's git write")


def main(argv: list[str]) -> int:
    if argv[:1] != ["hook"]:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        event = json.loads(sys.stdin.read())
        if isinstance(event, dict):
            handle(event)
    except Exception:   # noqa: BLE001 - a hook that cannot clear must never stop the agent's call
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
