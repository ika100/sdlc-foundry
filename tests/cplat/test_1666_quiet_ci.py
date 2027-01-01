"""#1666: `cplat quiet ci` runs with a temp folder of its own, takes its workers from the shared budget and counts as a live run."""
import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

import quiet
import quiet_limit
from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]

FAKE = """#!/bin/sh
echo "$TMPDIR" > "$FAKE_DIR/tmpdir"
echo "$TEST_FAST_WORKERS" > "$FAKE_DIR/workers"
ls "$FAKE_DIR/runs" > "$FAKE_DIR/seen"
: > "$TMPDIR/uv-leftover.lock"
exit "${FAKE_RC:-0}"
"""


@pytest.fixture
def ci_repo(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "devbox"
    fake.write_text(with_prelude(FAKE))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    work = tmp_path / "myrepo"
    work.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=work, check=True)
    (work / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"ci": "x"}}}))
    monkeypatch.chdir(work)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_DIR", str(tmp_path))
    monkeypatch.setenv("CPLAT_TEST_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(quiet, "_record_ci", lambda *a: None)
    monkeypatch.setattr(quiet_limit, "cpus", lambda: 12)
    monkeypatch.setattr(quiet_limit, "load", lambda: 0.0)
    return tmp_path


@pytest.mark.parametrize("rc", [0, 3])
def test_ci_runs_in_a_temp_folder_that_is_gone_afterwards(ci_repo, monkeypatch, rc):
    monkeypatch.setenv("FAKE_RC", str(rc))
    assert quiet.main(["--raw", "ci"]) == rc
    tmp = Path((ci_repo / "tmpdir").read_text().strip())
    assert tmp.name.startswith("cplat-test-") and not tmp.exists()


def test_ci_is_a_live_run_and_gets_a_worker_count(ci_repo):
    quiet.main(["--raw", "ci"])
    assert str(os.getpid()) in (ci_repo / "seen").read_text().split()
    assert int((ci_repo / "workers").read_text()) == 12   # alone on the host: the whole budget (AC-270.12)
    assert not (ci_repo / "runs" / str(os.getpid())).exists()


def test_ci_local_takes_the_workers_from_the_budget():
    text = (ROOT / "scripts" / "ci-local.sh").read_text()
    assert '-n "${TEST_FAST_WORKERS:-auto}"' in text and "-n auto" not in text
