"""#1119: test-fast sizes pytest workers by the machine load, and a give-up under high load names the machine."""
import core
import quiet_limit
from waiting import with_prelude


def fake(monkeypatch, cpus, load):
    monkeypatch.setattr(quiet_limit, "cpus", lambda: cpus)
    monkeypatch.setattr(quiet_limit, "load", lambda: load)


def test_workers_shrink_with_load(monkeypatch):
    fake(monkeypatch, 16, 2.0)
    assert quiet_limit.workers() == 14
    fake(monkeypatch, 16, 118.0)
    assert quiet_limit.workers() == 2
    fake(monkeypatch, 16, 0.0)
    assert quiet_limit.workers() == 16


def test_progress_env_carries_workers(monkeypatch, tmp_path):
    fake(monkeypatch, 8, 4.0)
    env, _ = quiet_limit.progress_env(tmp_path / "log")
    assert env[quiet_limit.WORKERS_ENV] == "4"


def test_give_up_under_load_names_the_machine(monkeypatch, tmp_path):
    fake(monkeypatch, 16, 275.0)
    lines = quiet_limit.gave_up_lines("test-fast", tmp_path / "log", tmp_path / "none")
    assert "environment: machine overloaded (load 275)" in "\n".join(lines)


def test_give_up_on_idle_machine_stays_plain(monkeypatch, tmp_path):
    fake(monkeypatch, 16, 3.0)
    lines = quiet_limit.gave_up_lines("test-fast", tmp_path / "log", tmp_path / "none")
    assert not any("overloaded" in ln for ln in lines)


def _run_test_fast(tmp_path, env_workers, *args):
    """Run devbox.json's real `test-fast` script with fake `uv` and `python3` on PATH; return the argv the fake uv got."""
    import json, os, subprocess
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "uv").write_text(with_prelude(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{tmp_path}/uv-args"\n'))
    (bin_ / "python3").write_text(with_prelude("#!/bin/sh\nexit 0\n"))      # testselect prints no selection
    for f in ("uv", "python3"):
        (bin_ / f).chmod(0o755)
    script = json.loads((core.PLATFORM_ROOT / "devbox.json").read_text())["shell"]["scripts"]["test-fast"]
    env = {k: v for k, v in os.environ.items() if k != quiet_limit.WORKERS_ENV}
    env["PATH"] = f"{bin_}{os.pathsep}{env['PATH']}"
    if env_workers is not None:
        env[quiet_limit.WORKERS_ENV] = env_workers
    subprocess.run(["bash", "-c", script, "test-fast", *args], cwd=core.PLATFORM_ROOT, env=env, check=True)
    return (tmp_path / "uv-args").read_text().split("\n")


def test_plain_test_fast_uses_the_workers_cplat_quiet_passes(tmp_path):
    argv = _run_test_fast(tmp_path, "3")
    assert argv[argv.index("-n") + 1] == "3"


def test_plain_test_fast_without_the_variable_keeps_auto(tmp_path):
    argv = _run_test_fast(tmp_path, None)
    assert argv[argv.index("-n") + 1] == "auto"


def test_the_workers_variable_is_not_an_outer_cplat_variable():
    assert not quiet_limit.WORKERS_ENV.startswith("CPLAT_")   # AC-178.8 keeps the outer run's CPLAT_* away from the test command
