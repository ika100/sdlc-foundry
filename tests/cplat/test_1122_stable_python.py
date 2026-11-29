"""A detached cplat command never runs on uv's temporary Python, which uv deletes when its `uv run` parent exits (#1122)."""
import sys
from pathlib import Path

import pytest

import dispatch_units as du

EPHEMERAL = "/home/u/.cache/uv/builds-v0/.tmpAbC123/bin/python"


def test_stable_interpreter_is_used_as_is(monkeypatch):
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    assert du.cplat_cmd() == ["/usr/bin/python3", str(du.CPLAT)]


def test_ephemeral_interpreter_goes_through_uv_script(monkeypatch):
    monkeypatch.setattr(sys, "executable", EPHEMERAL)
    cmd = du.cplat_cmd()
    assert cmd[1:] == [str(du.UV_SCRIPT), str(du.CPLAT)] and Path(cmd[0]).name == "bash"
    assert not any(du.ephemeral(a) for a in cmd)


def test_the_restart_argv_can_be_executed_without_a_path_search(monkeypatch):
    """`os.execv` takes argv[0] as a file path; a bare `bash` raises FileNotFoundError and the loop dies (#1146)."""
    monkeypatch.setattr(sys, "executable", EPHEMERAL)
    exe = Path(du.cplat_cmd()[0])
    assert exe.is_absolute() and exe.is_file()


def test_detach_refuses_an_ephemeral_path(tmp_path):
    with pytest.raises(OSError, match="temporary Python"):
        du._detach([EPHEMERAL, "cplat.py"], tmp_path, {}, tmp_path / "log")
