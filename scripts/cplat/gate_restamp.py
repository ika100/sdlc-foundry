"""Check and restamp the gate samples after a land re-plan, and commit the manifest (spec 266, AC-266.9)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import core

MANIFEST = "tests/cplat/fixtures/gates/manifest.yml"
SCRIPT = "scripts/gate-samples.py"
COMMIT_MESSAGE = "chore(gates): restamp the gate samples after a land re-plan (spec 266)"


def applies(repo: Path) -> bool:
    """Both the manifest and the script exist: a component repo has neither."""
    return (repo / MANIFEST).is_file() and (repo / SCRIPT).is_file()


def _script(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return core.run([sys.executable, str(repo / SCRIPT), *args], cwd=repo, check=False)


def restamp(repo: Path, since: str, reason: str, message: str = COMMIT_MESSAGE) -> tuple[bool, list[str]]:
    """Make the samples match the workflow: nothing when they do, a recorded restamp (committed) when they do not.

    `(False, lines)` means the script refused (a scan, upload or artifact line changed): a real capture is needed.
    """
    if _script(repo, "check").returncode == 0:
        return True, ["gate samples match the workflow: no restamp needed"]
    p = _script(repo, "restamp", "--since", since, "--reason", reason)
    if p.returncode == 1:
        return False, [ln for ln in p.stderr.splitlines() if ln.strip()]
    if p.returncode != 0:
        lines = [ln for ln in (p.stderr or p.stdout).splitlines() if ln.strip()]
        raise core.PlatformError(f"{SCRIPT} restamp failed (exit {p.returncode}): {lines[-1] if lines else 'no output'}")
    core.run(["git", "add", MANIFEST], cwd=repo)
    core.run(["git", *core.git_identity(repo), "commit", "-s", "-m", message,"--", MANIFEST], cwd=repo)
    return True, [f"RESTAMPED the gate samples since {since[:7]}: {reason}"]
