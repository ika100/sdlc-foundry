"""A killed suite run leaves its `cplat-suite-*` folder; the next run removes it and never touches a live one."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import suitetemp
from waiting import wait_for

HERE = Path(__file__).resolve().parent


def leftover(base: Path, name: str, *, lock: bool, age: float = 0) -> Path:
    folder = base / f"cplat-suite-{name}"
    (folder / "uv-cache").mkdir(parents=True)
    (folder / "uv-cache" / "big").write_text("x")
    if lock:
        (folder / ".lock").write_text("")
    then = time.time() - age
    os.utime(folder, (then, then))
    return folder


def gone(folder: Path) -> None:
    wait_for(lambda: not folder.exists(), 30, what=f"{folder.name} to go")


def test_the_folder_of_a_dead_run_is_removed_with_its_read_only_entries(tmp_path):
    dead = leftover(tmp_path, "dead", lock=True)
    (dead / "uv-cache").chmod(0o500)
    assert suitetemp.sweep(tmp_path) == [dead]
    gone(dead)


def test_a_live_run_is_kept_until_its_lock_is_free(tmp_path):
    own, fd = suitetemp.create(tmp_path)
    try:
        assert suitetemp.sweep(tmp_path) == [] and own.is_dir()
    finally:
        os.close(fd)
    assert suitetemp.sweep(tmp_path) == [own]
    gone(own)


def test_without_a_lock_only_an_old_folder_is_removed(tmp_path):
    fresh = leftover(tmp_path, "fresh", lock=False)
    old = leftover(tmp_path, "old", lock=False, age=2 * suitetemp.NO_LOCK_AGE)
    assert suitetemp.sweep(tmp_path) == [old]
    gone(old)
    assert fresh.is_dir()


def test_other_entries_and_links_are_not_touched(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (tmp_path / "cplat-suite-link").symlink_to(target)
    (tmp_path / "cplat-other").mkdir()
    assert suitetemp.sweep(tmp_path) == []
    assert target.is_dir() and (tmp_path / "cplat-other").is_dir()


@pytest.mark.parametrize("killed", [False, True])
def test_the_conftest_removes_its_folder_or_the_next_run_does(tmp_path, killed):
    """The real conftest: a run that ends removes its own folder; a run killed with SIGKILL leaves it to the next one."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")} | {"TMPDIR": str(tmp_path), "PYTHONPATH": str(HERE)}
    code = "import conftest, os; print(os.environ['TMPDIR'], flush=True); input()"

    def start():
        p = subprocess.Popen([sys.executable, "-c", code], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        return p, Path(p.stdout.readline().strip())

    first, folder = start()
    assert folder.parent == tmp_path and folder.is_dir()
    if killed:
        first.send_signal(signal.SIGKILL)
        first.communicate(timeout=30)
        assert folder.is_dir()
        second, _own = start()
        second.communicate("\n", timeout=30)
    else:
        first.communicate("\n", timeout=30)
    gone(folder)
