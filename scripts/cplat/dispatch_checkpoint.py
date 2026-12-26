"""The ship checkpoint of a remote slot (spec 265): the clone's ship state and unit state travel on the unit branch.

`save` writes `cplat-ship.json` and `cplat-units.json` of the clone's git dir into `.platform/dispatch-checkpoint.json` and
commits it (signed off); `restore` puts both files back into the git dir of a new clone and removes the file in a commit of its
own; `read` shows the file of a checkout's HEAD. Nothing here raises for a missing or malformed file."""
from __future__ import annotations

import json
from pathlib import Path

import core
import ship
import units

FILE = ".platform/dispatch-checkpoint.json"
SCHEMA = 1


def _git(clone: Path, *args: str, check: bool = True):
    return core.run(["git", *core.git_identity(clone), *args], cwd=clone, check=check)


def _load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _units_path(clone: Path) -> Path:
    base = core.git_dir(clone)
    if base is None:
        raise core.PlatformError(f"{clone} is not a git repository")
    return base / units.FILE


def save(clone: Path, claim_id: str) -> str | None:
    """Commit the clone's ship and unit state as FILE; the commit, None when the clone has no ship state."""
    ship_state = _load(ship.state_path(clone))
    if ship_state is None:
        return None
    doc = {"schema": SCHEMA, "claim_id": claim_id, "ship": ship_state, "units": _load(_units_path(clone))}
    target = clone / FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    _git(clone, "add", "-f", "--", FILE)
    _git(clone, "commit", "-q", "-s", "-m", f"chore(dispatch): ship checkpoint of {claim_id}")
    return core.run(["git", "rev-parse", "HEAD"], cwd=clone).stdout.strip()


def read(checkout: Path) -> dict | None:
    """FILE of the checkout's HEAD as a dict; None when absent or malformed."""
    try:
        out = core.run(["git", "show", f"HEAD:{FILE}"], cwd=checkout, check=False)
        if out.returncode != 0:
            return None
        data = json.loads(out.stdout)
    except (core.PlatformError, OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("ship"), dict):
        return None
    return data


def restore(clone: Path, claim_id: str) -> bool:
    """When FILE is in HEAD: write the state files into the git dir, remove FILE in a commit; a malformed file is only removed."""
    present = core.run(["git", "cat-file", "-e", f"HEAD:{FILE}"], cwd=clone, check=False).returncode == 0
    if not present:
        return False
    doc = read(clone)
    if doc is not None:
        ship.state_path(clone).write_text(json.dumps(doc["ship"], indent=2) + "\n")
        if isinstance(doc.get("units"), dict):
            _units_path(clone).write_text(json.dumps(doc["units"], indent=2) + "\n")
    _git(clone, "rm", "-q", "--", FILE)
    _git(clone, "commit", "-q", "-s", "-m", f"chore(dispatch): resume from the ship checkpoint ({claim_id})")
    return doc is not None
