"""Spec 238 (AC-238.1): the rerun finds a test whose id is relative to pytest's root folder, with a real pytest run from a parent folder."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _rerun(tmp_path, root_key):
    (tmp_path / "scripts" / "cplat").mkdir(parents=True)
    shutil.copy(REPO / "scripts" / "ci-rerun.py", tmp_path / "scripts" / "ci-rerun.py")
    shutil.copy(REPO / "scripts" / "cplat" / "citests.py", tmp_path / "scripts" / "cplat" / "citests.py")
    sub = tmp_path / "tests" / "sub"
    sub.mkdir(parents=True)
    (sub / "pytest.ini").write_text("[pytest]\n")
    (sub / "test_x.py").write_text("def test_ok():\n    pass\n")
    data = {"shard": 1, "total": 4, "collected": [], "ran": [], "split": "duration", "estimate_s": 1.0, "notes": [],
            "failed": {"test_x.py::test_ok": "boom"}, **root_key}
    report = tmp_path / "shard-1.json"
    report.write_text(json.dumps(data))
    return subprocess.run([sys.executable, str(tmp_path / "scripts" / "ci-rerun.py"), "--report", str(report), "--exit-code", "1",
                           "--", sys.executable, "-m", "pytest", "-q"], cwd=tmp_path, capture_output=True, text=True, timeout=120)


def test_rerun_prefixes_the_pytest_root_folder(tmp_path):
    proc = _rerun(tmp_path, {"root": "tests/sub"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "flaky test_x.py::test_ok" in proc.stdout


def test_rerun_without_root_cannot_find_the_file(tmp_path):
    proc = _rerun(tmp_path, {})
    assert proc.returncode == 1
    assert "failed test_x.py::test_ok" in proc.stdout
