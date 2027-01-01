"""#1954: a full test run takes its workers from the machine's shared budget however it is started."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "scripts" / "claim-workers.py"
PROBE = "import os,sys;print(os.environ.get('TEST_FAST_WORKERS','-'), len(os.listdir(d)) if os.path.isdir(d) else 0)" \
    .replace("import os,sys;", "import os,sys;d=os.environ['CPLAT_TEST_RUNS_DIR'];")


def _run(tmp_path, **extra):
    runs = tmp_path / "runs"
    base = {k: v for k, v in os.environ.items() if k not in ("TEST_FAST_WORKERS", "CI")}
    env = {**base, "CPLAT_TEST_RUNS_DIR": str(runs), "CPLAT_TEST_WORKER_BUDGET": "8", **extra}
    res = subprocess.run([sys.executable, str(WRAPPER), sys.executable, "-c", PROBE], env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return res.stdout.split(), runs


def test_a_run_without_a_claim_takes_the_budget_and_counts(tmp_path):
    (workers, entries), runs = _run(tmp_path)
    assert (workers, entries) == ("8", "1")          # alone: the whole budget, and its entry is there while it runs
    assert not runs.is_dir() or list(runs.iterdir()) == []             # gone when the command ended


def test_a_claim_made_by_quiet_is_not_made_twice(tmp_path):
    (workers, entries), _ = _run(tmp_path, TEST_FAST_WORKERS="3")
    assert (workers, entries) == ("3", "0")


def test_a_ci_runner_keeps_one_worker_per_cpu(tmp_path):
    (workers, entries), _ = _run(tmp_path, CI="true")
    assert (workers, entries) == ("-", "0")          # the command's own `auto`


def test_every_full_run_script_goes_through_the_wrapper():
    for name in ("ci-local.sh", "test-fast.sh"):
        text = (ROOT / "scripts" / name).read_text()
        assert "scripts/claim-workers.py" in text, name
    devbox = json.loads((ROOT / "devbox.json").read_text())["shell"]["scripts"]["test-fast"]
    assert "scripts/claim-workers.py" in devbox
