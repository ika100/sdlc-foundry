"""#1148: every process cplat starts detached runs on a Python that outlives the launching call.

`plugins/shared/bin/cplat` runs cplat.py under `uv run` (scripts/uv-script.sh), so `sys.executable` is uv's temporary
environment, which uv deletes when that call ends. `detached.cplat_cmd()` is the one command prefix for a cplat child process.
"""
import ast
import subprocess
import sys
import types
from pathlib import Path

import pytest

import appship_driver
import appship_proc
import detached
import ship_handoff

ROOT = Path(__file__).resolve().parents[2] / "scripts" / "cplat"
EPHEMERAL = "/home/u/.cache/uv/builds-v0/.tmpAbC123/bin/python"
STARTS = {"Popen", "execv", "execvp", "execve"}


def _modules():
    for path in sorted(ROOT.rglob("*.py")):
        if "tests" not in path.parts and path.name != "detached.py":
            yield path, ast.parse(path.read_text(), filename=str(path))


def _calls(tree, names):
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in names]


def _bare_interpreter(tree):
    return [n.lineno for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and n.attr == "executable" and isinstance(n.value, ast.Name) and n.value.id == "sys"]


def test_no_module_that_starts_a_process_names_the_bare_interpreter():
    """A module that starts a process (Popen, exec) builds a cplat command with detached.cplat_cmd(), never sys.executable."""
    bad = [f"{p.relative_to(ROOT)}:{line}" for p, tree in _modules() if _calls(tree, STARTS) for line in _bare_interpreter(tree)]
    assert not bad, "use detached.cplat_cmd() instead of sys.executable for a process cplat starts: " + ", ".join(bad)


def test_the_scan_sees_every_detached_popen():
    """The rule above covers the detached spawns #1148 named (a moved module must not slip out of the scan)."""
    detaching = {p.relative_to(ROOT).as_posix() for p, tree in _modules()
                 if any(k.arg == "start_new_session" for c in _calls(tree, {"Popen"}) for k in c.keywords)}
    assert {"ship_handoff.py", "appship_driver.py", "appship_proc.py", "waitdetach.py", "dispatch_units.py"} <= detaching


def test_on_uvs_temporary_python_the_prefix_runs_through_uv_script(monkeypatch):
    monkeypatch.setattr(sys, "executable", EPHEMERAL)
    cmd = detached.cplat_cmd()
    assert cmd[1:] == [str(detached.UV_SCRIPT), str(detached.CPLAT)] and Path(cmd[0]).is_absolute()
    assert not any(detached.ephemeral(a) for a in cmd)


def test_a_lasting_python_is_used_as_is(monkeypatch):
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    assert detached.cplat_cmd() == ["/usr/bin/python3", str(detached.CPLAT)]


def test_a_command_on_the_temporary_python_is_refused():
    with pytest.raises(OSError, match="temporary Python"):
        detached.refuse_ephemeral([EPHEMERAL, "cplat.py"])
    assert detached.refuse_ephemeral(["/usr/bin/python3", "cplat.py"]) == ["/usr/bin/python3", "cplat.py"]


def test_an_issue_text_that_quotes_a_temporary_python_does_not_stop_the_start_issue_1669():
    text = f"/component:fix Issue #1669.\n[gw0] darwin -- Python 3.13.3 {EPHEMERAL}\nend"
    cmd = ["/bin/bash", "/x/scripts/uv-script.sh", "/x/scripts/cplat/cplat.py", "headless", "run", text]
    assert detached.refuse_ephemeral(cmd) == cmd
    with pytest.raises(OSError, match="temporary Python"):
        detached.refuse_ephemeral(["/bin/bash", EPHEMERAL, *cmd[2:]])


@pytest.fixture()
def spawned(monkeypatch, tmp_path):
    """Detached spawns on uv's temporary Python, Popen recorded instead of run."""
    monkeypatch.setattr(sys, "executable", EPHEMERAL)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    seen: list[list[str]] = []
    real = subprocess.Popen

    def popen(argv, *a, **kw):
        if kw.get("start_new_session"):
            seen.append([str(x) for x in argv])
            return types.SimpleNamespace(pid=4242)
        return real(argv, *a, **kw)
    monkeypatch.setattr(subprocess, "Popen", popen)
    return seen


def test_the_headless_ship_the_driver_and_the_repo_sessions_start_on_a_lasting_python(spawned, tmp_path, monkeypatch):
    import headless
    monkeypatch.setattr(headless, "log_dir", lambda repo: tmp_path)
    ship_handoff.spawn(tmp_path, "007-x", [], None)
    appship_driver.spawn(tmp_path, "run-1", 1)
    appship_proc.REAL_SPAWN(tmp_path, "003-y", tmp_path, None)   # conftest replaces `spawn` for every test
    assert len(spawned) == 3
    for argv in spawned:
        assert not any(detached.ephemeral(a) for a in argv), argv
        assert argv[1:3] == [str(detached.UV_SCRIPT), str(detached.CPLAT)]
