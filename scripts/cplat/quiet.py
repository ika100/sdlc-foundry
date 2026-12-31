"""`cplat quiet <devbox-script>`: run a devbox script with its output in a log file (spec 100, AC-100.12).

Success prints one line and the last output line; failure prints the last 40 lines and the log path. The exit code
of the script passes through. Only keys of `shell.scripts` in ./devbox.json are accepted, only test-fast takes arguments, after `--` (spec 172).
`test-fast --red [--spec <spec>] -- <test files>` is the red check (spec 205); `--spec` scopes it to an amended spec (AC-205.8).
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import failsum
import detached_runs
from core import PlatformError, repo_env

TAIL = 40


def _scripts(cwd: Path) -> dict:
    try:
        return json.loads((cwd / "devbox.json").read_text()).get("shell", {}).get("scripts", {}) or {}
    except (OSError, ValueError):
        return {}


def log_dir(cwd: Path) -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "sdlc-foundry" / "logs" / cwd.name


def _log_path(cwd: Path, script: str) -> Path:
    d = log_dir(cwd)
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{datetime.now():%Y%m%d-%H%M%S}-{script}.log"


def _flaky(cwd: Path, summary) -> bool:
    """Spec 165 (AC-165.7): run the few failed tests of `summary` again alone once; True (printed and recorded as
    flaky) when they all pass. Never raises: any problem keeps the first result."""
    try:
        import flaky
        found = flaky.failed_tests(summary)
        if not found:
            return False
        tool, tests = found
        log = _log_path(cwd, "test-fast-rerun")
        with log.open("wb") as fh:
            rc = subprocess.run(["devbox", "run", "test-fast", "--", *flaky.rerun_args(tool, tests)], cwd=cwd, stdout=fh,
                                stderr=subprocess.STDOUT, env=repo_env()).returncode
        if rc != 0:
            return False
        print(f"ok: devbox run test-fast (flaky: {len(tests)} test(s) failed, then passed when run again alone; log: {log})")
        for t in tests:
            print(f"  flaky: {t}")
        try:
            import runs
            rid = runs.current_run(cwd)
            for t in tests:
                runs.add_to(rid, "flaky_tests", {"test": t, "script": "test-fast"})
        except Exception:  # noqa: BLE001  (recording never changes the result)
            pass
        return True
    except Exception:  # noqa: BLE001
        return False


USAGE = ("usage: cplat quiet [--raw] <devbox-script> | cplat quiet [--raw] test-fast [--repeat N | --red] -- <test args>   "
         "(a key of shell.scripts in ./devbox.json; only test-fast takes arguments, after --)")


def _parse(args: list[str], scripts: dict) -> tuple[str, int | str | tuple[str, str] | None, list[str]] | None:
    """`<script> [--repeat N | --red [--spec S]] [-- <args>...]` -> (script, repeat count, "red", ("red", S) or None, args);
    None when refused."""
    if not args or args[0] not in scripts:
        return None
    script, rest = args[0], args[1:]
    if not rest:
        return script, None, []
    if script != "test-fast":
        return None
    n: int | str | None = None
    if rest[0] == "--red":
        spec_ref = None
        if len(rest) > 2 and rest[1] == "--spec":
            if rest[2] == "--":
                return None
            spec_ref, rest = rest[2], rest[2:]
        if script != "test-fast" or len(rest) < 3 or rest[1] != "--":
            return None
        return script, ("red", spec_ref) if spec_ref else "red", rest[2:]
    if rest[0] == "--repeat":
        if len(rest) < 2 or not rest[1].isdigit() or not 2 <= int(rest[1]) <= 5:
            return None
        n, rest = int(rest[1]), rest[2:]
    if not rest or rest[0] != "--":
        return None
    targs = rest[1:]
    if n is not None and not targs:
        return None
    return script, n, targs


def _record_ci(cwd: Path, rc: int) -> None:
    """Spec 211 (AC-211.7): a finished `ci` run records the security gate and the ci stage on the active build run.
    Red records the stage only. Never raises and never changes the exit code."""
    try:
        import budget
        import runs
        rid = runs.build_run(cwd)
        if not rid:
            return
        if rc == 0:
            runs.record_gate(cwd, "security", "passed")
            budget.record_stage(cwd, "ci", "passed")
            print(f"recorded for build run {rid}: gate security passed, budget stage ci passed")
        else:
            budget.record_stage(cwd, "ci", "failed")
            print(f"recorded for build run {rid}: budget stage ci failed")
    except Exception:  # noqa: BLE001  (recording never changes the result)
        pass


def _run_ci(cmd: list[str], cwd: Path, log: Path) -> int:
    """#1666: `ci` runs with a temp folder of its own (removed at the end, also when stopped), takes its test workers from
    the budget shared with the live test-fast runs, and counts as a live run for them."""
    import quiet_limit
    claimed = quiet_limit.claim_workers()
    tmp = detached_runs.make_tmp()
    add = {quiet_limit.WORKERS_ENV: str(claimed)} | {"TMPDIR": str(tmp)}   # the share first: the devbox line `run -e TEST_FAST_WORKERS=<n> … ci`
    entry = None
    proc = None
    try:
        with log.open("wb") as fh:
            proc = quiet_limit.start(quiet_limit.with_env(cmd, add), cwd=cwd, out=fh, env=repo_env(add))
            entry = detached_runs.register(cwd, proc.pid, tmp)
            return proc.wait()
    finally:
        if proc is not None and proc.poll() is None:
            quiet_limit.stop(proc)
        detached_runs.release(tmp, entry)
        quiet_limit.unregister_run()


def main(argv: list[str]) -> int:
    ran: list[bool] = []
    rc = _main(argv, ran)
    args = argv[1:] if argv and argv[0] == "--raw" else argv
    if args == ["ci"] and ran and rc != 124:
        _record_ci(Path.cwd(), rc)
        if rc == 0:
            import ci_reuse
            ci_reuse.record_green(Path.cwd())   # `cplat component ship pr` reuses it when only docs change after it
    return rc


def _main(argv: list[str], ran: list[bool] | None = None) -> int:
    cwd = Path.cwd()
    raw = bool(argv) and argv[0] == "--raw"
    args = argv[1:] if raw else argv
    parsed = _parse(args, _scripts(cwd))
    if parsed is None:
        print(USAGE, file=sys.stderr)
        return 2
    script, repeat, targs = parsed
    try:
        on, reason = failsum.enabled(cwd)
    except PlatformError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if raw:
        on, reason = False, "--raw"
    if repeat == "red" or isinstance(repeat, tuple):
        import quiet_red
        return quiet_red.run(cwd, targs, raw=raw, on=on, spec_ref=repeat[1] if isinstance(repeat, tuple) else None)
    if isinstance(repeat, int):
        import quiet_repeat
        return quiet_repeat.run(cwd, repeat, targs, raw=raw, on=on)
    cmd = ["devbox", "run", script] + (["--", *targs] if targs else [])
    if ran is not None:
        ran.append(True)  # quiet's own refusals returned above; from here the exit code is the script's
    log = _log_path(cwd, script)
    if script == "test-fast":
        import quiet_limit
        claimed = quiet_limit.claim_workers()           # AC-270.12: the share of the host's one worker budget
        add, progress = quiet_limit.progress_env(log, cwd, claimed)
        began = time.monotonic()
        if not targs:                                    # #1898: marks a full run, so only a full run is compared with one
            with contextlib.suppress(OSError):
                Path(f"{log}.full").write_text("")
        deadline = time.monotonic() + quiet_limit.give_up_seconds()
        offset = 0
        tmp = detached_runs.make_tmp()
        add = {**add, "TMPDIR": str(tmp)}
        with log.open("wb") as fh:
            proc = quiet_limit.start(quiet_limit.with_env(cmd, add), cwd=cwd, out=fh, env=repo_env(add))
            entry = detached_runs.register(cwd, proc.pid, tmp)      # #1622: the unit's end stops what this run leaves behind
            try:
                code = quiet_limit.wait_until(proc, deadline, watch=quiet_limit.watched(cwd, progress),
                                              stall=quiet_limit.stall_seconds(), progress=progress, log=log)
                if isinstance(code, quiet_limit.Hung):
                    offset = quiet_limit.dump_stacks(proc, log, progress)
            finally:
                if proc.poll() is None:
                    quiet_limit.stop(proc)
                detached_runs.release(tmp, entry)
                quiet_limit.unregister_run()
        if isinstance(code, quiet_limit.Hung):
            print("\n".join(quiet_limit.hung_lines(log, code, offset)))
            return 124
        if code is None or isinstance(code, quiet_limit.Stalled):
            detached = quiet_limit.stall_seconds() is not None     # the foreground block is pinned by AC-185.4/185.5
            print("\n".join(quiet_limit.gave_up_lines(
                script, log, progress, workers_n=int(add[quiet_limit.WORKERS_ENV]) if detached else None,
                elapsed=time.monotonic() - began,
                stalled=code if isinstance(code, quiet_limit.Stalled) else None)))
            return 124
        rc = code
        if not targs:      # #1898: the duration of a full run, for the wait message
            quiet_limit.record_full_run(log, time.monotonic() - began, progress)
    elif script == "ci":
        rc = _run_ci(cmd, cwd, log)
    else:
        import quiet_limit
        shared = script in quiet_limit.SHARED_SCRIPTS
        add = {quiet_limit.WORKERS_ENV: str(quiet_limit.claim_workers())} if shared else {}
        try:
            with log.open("wb") as fh:
                rc = subprocess.run(quiet_limit.with_env(cmd, add), cwd=cwd, stdout=fh, stderr=subprocess.STDOUT,
                                    env=repo_env(add)).returncode
        finally:
            if shared:
                quiet_limit.unregister_run()
    lines = log.read_text(errors="replace").splitlines()
    nonempty = [ln for ln in lines if ln.strip()]
    if rc == 0:
        print(f"ok: devbox run {script} ({len(lines)} lines, log: {log})")
        if nonempty:
            print(nonempty[-1])
    else:
        title = f"FAILED (exit {rc}): devbox run {script} (log: {log})"
        hung = quiet_limit.hung_in_log("\n".join(lines)) if script == "test-fast" else []
        if on:
            s = failsum.summarize("\n".join(lines), title=title, check=script, command=" ".join(cmd),
                                  exit_code=rc, log=log, root=cwd)
            if script == "test-fast" and not hung and _flaky(cwd, s):   # a hung test is not run again alone
                return 0
            print(s.render())
            failsum.write_sidecar(log, s)
        else:
            print(failsum.raw(title, "\n".join(lines), reason, TAIL))
        for ln in hung:
            print(ln)
    return rc
