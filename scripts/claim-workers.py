#!/usr/bin/env python3
"""Run a command as one live test run of the machine's shared worker budget (#1954, spec 270).

    python3 scripts/claim-workers.py <command> [args …]

The command gets `TEST_FAST_WORKERS=<share>` and the run counts for the others until the command ends. Nothing is claimed
when `TEST_FAST_WORKERS` is already set (`cplat quiet` claimed it: no run counts twice) or on a CI runner (`CI` is set:
one worker per CPU there, the command's own `auto`)."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "cplat"))


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: claim-workers.py <command> [args …]", file=sys.stderr)
        return 2
    env = dict(os.environ)
    if env.get("TEST_FAST_WORKERS") or env.get("CI"):
        os.execvpe(argv[0], argv, env)
    import quiet_limit
    env[quiet_limit.WORKERS_ENV] = str(quiet_limit.claim_workers())
    try:
        proc = subprocess.Popen(argv, env=env)
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda s, _f: proc.send_signal(s))
        return proc.wait()
    finally:
        quiet_limit.unregister_run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
