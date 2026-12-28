"""The command line of a cplat process started detached, on a Python that outlives the process that starts it (#1122, #1148).

`plugins/shared/bin/cplat` runs `scripts/uv-script.sh`, which runs `uv run --no-project --with-requirements cplat.py python
cplat.py`: `sys.executable` is then uv's temporary environment, which uv deletes when that `uv run` exits. A detached process
started on it dies as soon as the launching call ends. `cplat_cmd()` names `uv-script.sh` instead in that case (the detached
process makes its own environment, which lives as long as it does); `refuse_ephemeral` is the guard every detach runs.

`restart_cmd()` is the dispatcher loop's self-restart (#1546): `os.execv` keeps the process id, so the `uv run` that started the
loop keeps waiting for it. Re-executing this interpreter keeps one `uv run` above the loop however often it restarts; re-executing
`uv-script.sh` would turn the loop into one more `uv run` under the waiting one. That is right only while uv's environment still has
the requirements of the code on disk; when they changed, `restart_cmd()` returns None and the loop starts a fresh, detached one.
"""
from __future__ import annotations

import hashlib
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


def requirements_key(script: Path = CPLAT) -> str:
    """A hash of the inline `# /// script` block (dependencies, requires-python) uv built this environment from; "" without one."""
    try:
        lines = script.read_text().splitlines()
    except OSError:
        return ""
    block: list[str] = []
    inside = False
    for line in lines:
        if line == "# /// script":
            inside = True
        elif inside and line == "# ///":
            return hashlib.sha256("\n".join(block).encode()).hexdigest()
        elif inside:
            block.append(line)
    return ""


STARTED_WITH = requirements_key()   # the requirements of the code this process started with, i.e. of its uv environment


def restart_cmd() -> list[str] | None:
    """The argv prefix that re-executes cplat.py in this process (#1546): this interpreter when it is a stable one, or uv's temporary
    one while the code on disk still has the requirements it was built from. None when they changed: then only a fresh `uv run`
    has the new code's requirements, and it must not run in this process (it would wait under the old `uv run`, one more each time)."""
    if not ephemeral(sys.executable) or requirements_key() == STARTED_WITH:
        return [sys.executable, str(CPLAT)]
    return None


def refuse_ephemeral(cmd: list[str]) -> list[str]:
    """`cmd` unchanged; OSError when a word that runs lies in uv's temporary environments (the process would die with them).

    The words that run end with cplat.py; what follows is data, such as an issue's text that quotes such a path (#1669)."""
    runs = next((n for n, a in enumerate(cmd, 1) if Path(a).name == CPLAT.name), len(cmd))
    if any(ephemeral(a) for a in cmd[:runs]):
        raise OSError(f"refusing to detach a command on uv's temporary Python, which uv deletes on exit: {cmd[0]}")
    return cmd
