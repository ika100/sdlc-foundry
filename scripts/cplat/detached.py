"""The command line of a cplat process started detached, on a Python that outlives the process that starts it (#1122, #1148).

`plugins/shared/bin/cplat` runs `scripts/uv-script.sh`, which runs `uv run --no-project --with-requirements cplat.py python
cplat.py`: `sys.executable` is then uv's temporary environment, which uv deletes when that `uv run` exits. A detached process
started on it dies as soon as the launching call ends. `cplat_cmd()` names `uv-script.sh` instead in that case (the detached
process makes its own environment, which lives as long as it does); `refuse_ephemeral` is the guard every detach runs.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

CPLAT = Path(__file__).resolve().with_name("cplat.py")
UV_SCRIPT = CPLAT.parents[1] / "uv-script.sh"
_EPHEMERAL = {"builds-v0", "environments-v2", "archive-v0"}


def ephemeral(path: str | Path) -> bool:
    """True for a path inside uv's temporary environments, which uv deletes when its `uv run` parent exits (#1122)."""
    parts = Path(path).parts
    return "uv" in parts and bool(_EPHEMERAL & set(parts))


def cplat_cmd() -> list[str]:
    """The argv prefix that runs cplat.py in a process that outlives this one: this interpreter, or `uv-script.sh` (which
    makes its own environment) when the interpreter is uv's temporary one (#1122). Bash is named by its absolute path,
    because the dispatcher loop's self-restart passes this argv to `os.execv`, which does not search PATH (#1146)."""
    if ephemeral(sys.executable) and UV_SCRIPT.is_file():
        return [shutil.which("bash") or "/bin/bash", str(UV_SCRIPT), str(CPLAT)]
    return [sys.executable, str(CPLAT)]


def refuse_ephemeral(cmd: list[str]) -> list[str]:
    """`cmd` unchanged; OSError when any word of it lies in uv's temporary environments (the process would die with them)."""
    if any(ephemeral(a) for a in cmd):
        raise OSError(f"refusing to detach a command on uv's temporary Python, which uv deletes on exit: {cmd[0]}")
    return cmd
