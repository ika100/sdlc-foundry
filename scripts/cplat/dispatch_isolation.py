"""Spec 270: the environment of a unit process, so that units on one machine share no temp files and start no automatic gc.

  tmp_dir(worktree) -> Path          a short per-worktree directory under /tmp (short: socket paths)
  unit_env(worktree, env) -> dict    `env` with TMPDIR set (the directory made, mode 0700) and `gc.auto=0`, `maintenance.auto=false`
                                     appended to the GIT_CONFIG_COUNT/KEY_i/VALUE_i entries already there
  remove_tmp(worktree)               remove that directory
"""
from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

_GIT_CONFIG = (("gc.auto", "0"), ("maintenance.auto", "false"))


def tmp_root() -> Path:
    """`/tmp`; `CPLAT_UNIT_TMP_ROOT` moves it (a test run puts it inside its own temp folder, so it leaves nothing behind, #1899)."""
    return Path(os.environ.get("CPLAT_UNIT_TMP_ROOT") or "/tmp")


def tmp_dir(worktree: Path | str) -> Path:
    digest = hashlib.sha1(os.path.realpath(worktree).encode()).hexdigest()[:10]   # noqa: S324  (a name, not a secret)
    return tmp_root() / f"cplat-{digest}"


def unit_env(worktree: Path | str, env: dict[str, str]) -> dict[str, str]:
    out = dict(env)
    tmp = tmp_dir(worktree)
    tmp.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp.chmod(0o700)
    out["TMPDIR"] = str(tmp)
    try:
        n = int(out.get("GIT_CONFIG_COUNT", "0") or 0)
    except ValueError:
        n = 0
    for key, value in _GIT_CONFIG:
        out[f"GIT_CONFIG_KEY_{n}"] = key
        out[f"GIT_CONFIG_VALUE_{n}"] = value
        n += 1
    out["GIT_CONFIG_COUNT"] = str(n)
    return out


def remove_tmp(worktree: Path | str) -> None:
    shutil.rmtree(tmp_dir(worktree), ignore_errors=True)
