"""Spec 270 t9: the unit environment (TMPDIR per worktree, no automatic gc)."""
from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import dispatch_isolation as di
import dispatch_units as du


def test_two_worktrees_get_two_short_private_tmpdirs(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    ea, eb = di.unit_env(a, {}), di.unit_env(b, {})
    try:
        assert ea["TMPDIR"] != eb["TMPDIR"]
        for env in (ea, eb):
            assert len(env["TMPDIR"]) < 40
            assert stat.S_IMODE(os.stat(env["TMPDIR"]).st_mode) == 0o700
    finally:
        di.remove_tmp(a)
        di.remove_tmp(b)


def test_existing_git_config_entries_are_kept(tmp_path: Path) -> None:
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "x"}
    try:
        out = di.unit_env(tmp_path, env)
    finally:
        di.remove_tmp(tmp_path)
    assert out["GIT_CONFIG_COUNT"] == "3"
    assert (out["GIT_CONFIG_KEY_0"], out["GIT_CONFIG_VALUE_0"]) == ("user.name", "x")
    assert (out["GIT_CONFIG_KEY_1"], out["GIT_CONFIG_VALUE_1"]) == ("gc.auto", "0")
    assert (out["GIT_CONFIG_KEY_2"], out["GIT_CONFIG_VALUE_2"]) == ("maintenance.auto", "false")
    assert env["GIT_CONFIG_COUNT"] == "1"


def test_git_reads_gc_auto_zero(tmp_path: Path) -> None:
    try:
        env = di.unit_env(tmp_path, {**os.environ})
        got = subprocess.run(["git", "config", "gc.auto"], env=env, cwd=tmp_path, capture_output=True, text=True, check=False)
    finally:
        di.remove_tmp(tmp_path)
    assert got.stdout.strip() == "0"


def test_spawn_passes_the_unit_env(tmp_path: Path, monkeypatch) -> None:
    seen: dict = {}
    monkeypatch.setattr(du, "_detach", lambda cmd, cwd, env, log: seen.update(env=env) or 1)
    monkeypatch.setattr(du.ds, "result_path", lambda wt: Path(wt) / "result.json")
    monkeypatch.setattr(du, "_app_env", lambda repo, unit, env: env)
    monkeypatch.setattr(du, "headless_cmd", lambda unit, policy: ["true"])
    unit = {"unit": "u1", "worktree": str(tmp_path), "kind": "ship", "log": str(tmp_path / "log")}
    try:
        assert du.spawn(unit, None) == 1
        assert seen["env"]["TMPDIR"] == str(di.tmp_dir(tmp_path))
        assert seen["env"]["GIT_CONFIG_COUNT"]
    finally:
        di.remove_tmp(tmp_path)


def test_remove_tmp_removes_the_dir(tmp_path: Path) -> None:
    di.unit_env(tmp_path, {})
    assert di.tmp_dir(tmp_path).is_dir()
    di.remove_tmp(tmp_path)
    assert not di.tmp_dir(tmp_path).exists()
