"""Spec 298, AC-298.1: scripts/gate-samples.py needs no run store, keeps the samples it does not capture, leaves nothing that names
the account (also in lower case), and its stale message names the refresh. A fake `gh` on PATH answers; no GitHub access."""
import importlib.util
import os
import shutil
import subprocess
import sys

import pytest
import yaml

import gate_samples
from support_298 import NEXT_STEP, REAL_SCRIPT, ROOT
from waiting import with_prelude

SHA = "a" * 40
REPO = "MixedOwner/svc-x"
FAKE_GH = f"""#!{sys.executable}
import json, os, sys
a = sys.argv[1:]
lower = "mixedowner"
run = {{"databaseId": 11, "headBranch": "main", "headSha": "{SHA}", "status": "completed", "conclusion": "success",
        "name": "ci", "event": "push", "url": "https://github.com/MixedOwner/svc-x/actions/runs/11", "displayTitle": "t"}}
if a[:2] == ["run", "list"]:
    print(json.dumps([run]))
elif a[:2] == ["run", "view"]:
    print(json.dumps({{**run, "jobs": [{{"name": "docker", "conclusion": "success",
                                         "steps": [{{"name": f"push ghcr.io/{{lower}}/svc-x:sha"}}]}}]}}))
elif a[:2] == ["run", "download"]:
    d = a[a.index("-D") + 1]
    with open(os.path.join(d, "r.json"), "w") as f:
        json.dump({{"Results": [{{"Target": f"ghcr.io/{{lower}}/svc-x:sha"}}]}}, f)
elif a[:1] == ["api"] and a[1].endswith("/artifacts"):
    print(json.dumps({{"artifacts": [{{"name": "image-scan-amd64"}}]}}))
elif a[:1] == ["api"]:
    print(json.dumps({{"sha": "{SHA}", "commit": {{"message": "m"}}}}))
elif a[:2] == ["pr", "list"]:
    print("[]")
else:
    sys.stderr.write("fake gh: no answer for " + " ".join(a) + "\\n")
    sys.exit(1)
"""


@pytest.fixture()
def fake_bin(tmp_path):
    d = tmp_path / "bin"
    d.mkdir()
    gh = d / "gh"
    gh.write_text(with_prelude(FAKE_GH))
    gh.chmod(0o755)
    return d


@pytest.fixture()
def stale_gates(tmp_path):
    """A copy of the committed samples whose manifest says every sample was captured from another workflow."""
    out = tmp_path / "gates"
    shutil.copytree(gate_samples.GATES, out)
    m = yaml.safe_load((out / "manifest.yml").read_text())
    for s in m["samples"].values():
        s["template_sha256"] = "0" * 64
    (out / "manifest.yml").write_text(yaml.safe_dump(m, sort_keys=False, width=200))
    return out


def run_script(fake_bin, *args):
    env = {k: v for k, v in os.environ.items() if k != "CPLAT_RUNS_REPO"}
    env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"
    return subprocess.run([sys.executable, str(REAL_SCRIPT), *args], cwd=ROOT, env=env, capture_output=True, text=True)


def test_capture_without_a_run_store_leaves_samples_that_pass_the_freshness_check(fake_bin, stale_gates):  # AC-298.1
    p = run_script(fake_bin, "capture", "--repo", REPO, "--commit", SHA, "--tag", "v0.1.0", "--out", str(stale_gates))
    assert p.returncode == 0, p.stdout + p.stderr
    c = run_script(fake_bin, "check", "--out", str(stale_gates))
    assert c.returncode == 0, c.stdout + c.stderr


def test_the_samples_a_capture_does_not_produce_keep_their_file_and_say_why(fake_bin, stale_gates):  # AC-298.1
    before = {n: (stale_gates / n).read_text() for n in ("runstore-ship-record.json", "runstore-verify-record.json")}
    p = run_script(fake_bin, "capture", "--repo", REPO, "--commit", SHA, "--tag", "v0.1.0", "--out", str(stale_gates))
    assert p.returncode == 0, p.stdout + p.stderr
    samples = yaml.safe_load((stale_gates / "manifest.yml").read_text())["samples"]
    for name, text in before.items():
        assert (stale_gates / name).read_text() == text
        assert samples[name]["template_sha256"] != "0" * 64
        assert samples[name].get("restamped_reason"), f"{name} has no recorded reason"


def test_no_sample_names_the_account_in_any_case(fake_bin, stale_gates):  # AC-298.1
    p = run_script(fake_bin, "capture", "--repo", REPO, "--commit", SHA, "--tag", "v0.1.0", "--out", str(stale_gates))
    assert p.returncode == 0, p.stdout + p.stderr
    text = {f.name: f.read_text().lower() for f in stale_gates.glob("*.json")}
    assert text["main-run-view.json"], "the capture wrote nothing"
    assert [n for n, t in text.items() if "mixedowner" in t] == []


def load_script():
    spec = importlib.util.spec_from_file_location("gate_samples_script_298", REAL_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_scrub_maps_the_owner_in_lower_case_too():  # AC-298.1
    scrub = load_script().Scrub(REPO)
    assert "mixedowner" not in scrub.text("ghcr.io/mixedowner/svc-x:sha").lower()


def test_the_stale_message_names_the_refresh_and_keeps_the_capture_command(fake_bin, stale_gates):  # AC-298.1
    p = run_script(fake_bin, "check", "--out", str(stale_gates))
    assert p.returncode == 1
    assert NEXT_STEP in p.stderr and "scripts/gate-samples.py capture" in p.stderr


def test_the_stale_hint_of_the_gate_tests_names_the_refresh_and_keeps_the_capture_command():  # AC-298.1
    assert NEXT_STEP in gate_samples.RECAPTURE and "scripts/gate-samples.py capture" in gate_samples.RECAPTURE
