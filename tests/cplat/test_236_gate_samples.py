"""Spec 236 (#1263), AC-236.7: each gate reader has a test fed by output captured from a repo rendered from the current templates
(the readers' own tests load them through `gate_samples`), and a sample names its platform version and the hash of the template
workflow, so a changed workflow fails a test that names the sample to recapture.

Contract: design.md, "Captured samples (t9)". Only the structure the contract gives is tested here."""
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from gates236_support import ReleaseWorld

ROOT = Path(__file__).resolve().parents[2]
GATES = ROOT / "tests" / "cplat" / "fixtures" / "gates"
WORKFLOW = "templates/service-python/.github/workflows/ci.yml"
SAMPLES = ["main-run-list.json", "main-run-view.json", "main-run-view-in-progress.json", "main-run-artifacts.json",
           "image-scan-amd64.json", "tag-run-list.json", "tag-run-view.json", "image-scan-release.json", "commit.json",
           "pin-pr-list.json", "runstore-ship-record.json", "runstore-verify-record.json"]


def manifest():
    return yaml.safe_load((GATES / "manifest.yml").read_text())


def test_the_manifest_ties_every_sample_to_version_and_workflow_hash_ac_236_7():  # AC-236.7
    assert (GATES / "manifest.yml").is_file(), "task: capture the samples with scripts/gate-samples.py"
    m = manifest()
    assert m["template_workflow"] == WORKFLOW
    assert set(SAMPLES) <= set(m["samples"])
    for name in SAMPLES:
        s = m["samples"][name]
        assert (GATES / name).is_file(), name
        assert s["platform_version"] and len(s["template_sha256"]) == 64 and s["captured_at"] and s["source"], name


def test_the_samples_carry_the_current_workflow_hash_ac_236_7():  # AC-236.7
    assert (GATES / "manifest.yml").is_file(), "task: capture the samples with scripts/gate-samples.py"
    current = hashlib.sha256((ROOT / WORKFLOW).read_bytes()).hexdigest()
    stale = [n for n, s in manifest()["samples"].items() if s["template_sha256"] != current]
    assert stale == [], f"recapture: {stale}"


def test_no_sample_names_the_owner_or_repo_of_the_capture_ac_236_7():  # AC-236.7
    for name in SAMPLES:
        assert (GATES / name).is_file(), f"task: capture sample {name}"
        text = (GATES / name).read_text()
        assert "github.com/" not in text.replace("github.com/acme/svc", ""), name
        json.loads(text)


def test_load_and_load_json_return_the_sample_ac_236_7():  # AC-236.7
    import gate_samples
    assert gate_samples.stale() == []
    assert gate_samples.load("commit.json") == (GATES / "commit.json").read_text()
    assert gate_samples.load_json("commit.json") == json.loads((GATES / "commit.json").read_text())


def test_a_changed_workflow_fails_the_load_and_names_the_sample_ac_236_7(monkeypatch):  # AC-236.7
    """The workflow file reads back with one more line, as if the template had changed since the capture."""
    import gate_samples
    original = Path.read_bytes

    def changed(self):
        data = original(self)
        return data + b"\n# changed\n" if self.name == "ci.yml" and "service-python" in self.parts else data
    monkeypatch.setattr(Path, "read_bytes", changed)
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: changed(self).decode("utf-8"))
    assert "commit.json" in gate_samples.stale()
    with pytest.raises(pytest.fail.Exception) as e:
        gate_samples.load("commit.json")
    assert "commit.json" in str(e.value) and "stale" in str(e.value) and "scripts/gate-samples.py capture" in str(e.value)


# ---------------- readers fed from the samples ----------------

def test_the_scan_reader_reads_the_captured_trivy_reports_ac_236_7():  # AC-236.7, AC-236.2
    import gate_samples
    import scanresult
    for name in ("image-scan-amd64.json", "image-scan-release.json"):
        found = scanresult.blocking(gate_samples.load_json(name), set())
        assert all(f.severity in {"HIGH", "CRITICAL"} and f.fixed for f in found), name


def test_the_run_readers_take_the_captured_run_and_job_lists_ac_236_7(tmp_path, monkeypatch, capsys):  # AC-236.7, AC-236.4
    import gate_samples
    w = ReleaseWorld(tmp_path, monkeypatch)
    w.runs = gate_samples.load_json("main-run-list.json")
    view = gate_samples.load_json("main-run-view.json")
    w.jobs = view["jobs"]
    w.artifacts = gate_samples.load_json("main-run-artifacts.json")["artifacts"]
    for a in w.artifacts:
        w.reports[a["name"]] = gate_samples.load_json("image-scan-amd64.json")
    rc, out = w.wait(capsys, "--commit", w.sha, "--json")
    assert json.loads(out)["verdict"] in {"green", "red"} and rc in (0, 1)


def test_a_captured_job_that_was_still_running_gives_unknown_ac_236_7(tmp_path, monkeypatch, capsys):  # AC-236.7, AC-236.4
    import gate_samples
    w = ReleaseWorld(tmp_path, monkeypatch)
    view = gate_samples.load_json("main-run-view-in-progress.json")
    w.runs = [{"databaseId": 42, "status": "in_progress", "conclusion": ""}]
    w.jobs = view["jobs"]
    rc, out = w.wait(capsys, "--commit", w.sha, "--timeout", "30", "--json")
    d = json.loads(out)
    assert rc == 3 and d["verdict"] == "unknown"
