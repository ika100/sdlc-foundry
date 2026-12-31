"""Spec 280 acceptance tests: `scripts/image-attest.sh prepare` and `report` (design.md, Contract).

Seams: the real script run with bash against a fake `gh` (answers `attestation verify` from fixtures) and a fake `docker`
(`buildx imagetools inspect --raw`) on PATH. Outputs are read as the runner would, annotations from stdout.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import core  # noqa: F401  (puts scripts/ on sys.path)
from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "templates"
IMAGE = ["service-python", "service-go", "service-java", "service-typescript", "service-dotnet", "web-nextjs"]
SCRIPT = TEMPLATES / "service-python" / "scripts" / "image-attest.sh"

REPO = "Acme/Shop-API"
LOWER = "acme/shop-api"
SHA = "c" * 40
RUN_ID = "987654321"
RAW = '{"schemaVersion":2,"manifests":[]}'
MANIFEST_DIGEST = "sha256:" + hashlib.sha256(RAW.encode()).hexdigest()
ARCH_DIGEST = {"amd64": "a" * 64, "arm64": "b" * 64}

FAKE_GH = f"""#!{sys.executable}
import os, sys
fix = os.environ["FIX"]
args = sys.argv[1:]
with open(fix + "/calls", "a") as f:
    f.write(" ".join(args) + "\\n")
if args[:2] == ["attestation", "verify"]:
    name = "verify-sbom" if "--predicate-type" in args else "verify-provenance"
    p = fix + "/" + name + ".json"
    if not os.path.exists(p):
        sys.stderr.write("Error: no attestations found for subject\\n")
        sys.exit(1)
    sys.stdout.write(open(p).read())
    sys.exit(0)
sys.stderr.write("gh: unexpected call " + " ".join(args) + "\\n")
sys.exit(1)
"""

FAKE_DOCKER = f"""#!/bin/sh
echo "$@" >> "$FIX/docker-calls"
if [ -f "$FIX/docker-fail" ]; then
  echo "ERROR: not found" >&2
  exit 1
fi
printf '%s' '{RAW}'
"""


class Outputs(dict):
    def __missing__(self, key):
        return None


def sbom(properties=None) -> dict:
    meta = {"component": {"name": "app", "type": "container"}}
    if properties is not None:
        meta["component"]["properties"] = properties
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "metadata": meta, "components": []}


def props(doc: dict) -> dict:
    return {p["name"]: p["value"] for p in doc["metadata"]["component"]["properties"]}


def world(tmp_path: Path, archs=("amd64", "arm64"), with_sbom=True) -> Path:
    fix = tmp_path / "fix"
    bin_ = tmp_path / "bin"
    fix.mkdir()
    bin_.mkdir()
    for name, text in (("gh", FAKE_GH), ("docker", FAKE_DOCKER)):
        (bin_ / name).write_text(with_prelude(text))
        (bin_ / name).chmod((bin_ / name).stat().st_mode | stat.S_IEXEC)
    for a in archs:
        d = tmp_path / "digests" / f"digests-{a}"
        d.mkdir(parents=True)
        (d / ARCH_DIGEST.get(a, "e" * 64)).write_text("")
        if with_sbom:
            s = tmp_path / "sbom" / f"sbom-{a}"
            s.mkdir(parents=True)
            (s / f"sbom-{a}.cdx.json").write_text(json.dumps(sbom([{"name": "keep", "value": "me"}])))
    return fix


def prepare(tmp_path: Path, *, private="false", owner_type="User", archs=("amd64", "arm64"), setup=None, flags=None):
    fix = world(tmp_path, archs)
    if setup:
        setup(tmp_path)
    for name, text in (flags or {}).items():
        (fix / name).write_text(text)
    out = tmp_path / "output"
    out.write_text("")
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "FIX": str(fix), "GH_TOKEN": "t", "REPO": REPO,
           "SHA": SHA, "RUN_ID": RUN_ID, "PRIVATE": private, "OWNER_TYPE": owner_type, "SBOM_DIR": str(tmp_path / "sbom"),
           "DIGESTS_DIR": str(tmp_path / "digests"), "OUT_DIR": str(tmp_path / "out"), "GITHUB_OUTPUT": str(out),
           "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    (tmp_path / "out").mkdir(exist_ok=True)
    r = subprocess.run(["bash", str(SCRIPT), "prepare"], env=env, capture_output=True, text=True, timeout=60)
    outputs = Outputs(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    calls = (fix / "calls").read_text().splitlines() if (fix / "calls").exists() else []
    return r, outputs, calls


def annotations(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.startswith(("::notice::", "::warning::", "::error::"))]


# ---------------- prepare ----------------

def test_prepare_resolves_the_manifest_digest_and_flags_everything_ac_280_2(tmp_path):  # AC-280.2
    r, out, _ = prepare(tmp_path)
    assert r.returncode == 0, r.stderr
    assert out["mode"] == "try"
    assert out["image"] == f"ghcr.io/{LOWER}"
    assert out["digest"] == MANIFEST_DIGEST
    assert out["provenance"] == "true" and out["sbom_amd64"] == "true" and out["sbom_arm64"] == "true"
    assert not out["missing"]
    assert f"ghcr.io/{LOWER}:sha-{SHA}" in (tmp_path / "fix" / "docker-calls").read_text()
    assert annotations(r.stdout) == []


def test_each_sbom_copy_names_its_architecture_and_digest_ac_280_2(tmp_path):  # AC-280.2
    r, out, _ = prepare(tmp_path)
    assert r.returncode == 0, r.stderr
    for a in ("amd64", "arm64"):
        assert out[f"sbom_{a}_path"], r.stderr
        path = Path(out[f"sbom_{a}_path"])
        assert path.is_file()
        doc = json.loads(path.read_text())
        p = props(doc)
        assert p["sdlc-foundry:image:arch"] == a
        assert p["sdlc-foundry:image:digest"] == "sha256:" + ARCH_DIGEST[a]
        assert p["keep"] == "me"
    # the uploaded artifact is not touched
    original = json.loads((tmp_path / "sbom" / "sbom-amd64" / "sbom-amd64.cdx.json").read_text())
    assert "sdlc-foundry:image:arch" not in props(original)


def test_stamping_replaces_old_image_properties_ac_280_2(tmp_path):  # AC-280.2
    def setup(tp):
        old = sbom([{"name": "sdlc-foundry:image:arch", "value": "bogus"}, {"name": "sdlc-foundry:image:digest", "value": "sha256:0"},
                    {"name": "other", "value": "1"}])
        (tp / "sbom" / "sbom-amd64" / "sbom-amd64.cdx.json").write_text(json.dumps(old))

    r, out, _ = prepare(tmp_path, setup=setup)
    assert r.returncode == 0, r.stderr
    assert out["sbom_amd64_path"], r.stderr
    doc = json.loads(Path(out["sbom_amd64_path"]).read_text())
    names = [p["name"] for p in doc["metadata"]["component"]["properties"]]
    assert names.count("sdlc-foundry:image:arch") == 1 and names.count("sdlc-foundry:image:digest") == 1
    assert props(doc)["sdlc-foundry:image:arch"] == "amd64" and props(doc)["other"] == "1"


def test_an_sbom_without_properties_is_stamped_too_ac_280_2(tmp_path):  # AC-280.2
    def setup(tp):
        (tp / "sbom" / "sbom-arm64" / "sbom-arm64.cdx.json").write_text(json.dumps(sbom()))

    r, out, _ = prepare(tmp_path, setup=setup)
    assert out["sbom_arm64_path"], r.stderr
    assert props(json.loads(Path(out["sbom_arm64_path"]).read_text()))["sdlc-foundry:image:arch"] == "arm64"


def test_an_sbom_directly_in_the_directory_is_found_ac_280_2(tmp_path):  # AC-280.2
    def setup(tp):
        (tp / "sbom" / "sbom-arm64" / "sbom-arm64.cdx.json").rename(tp / "sbom" / "sbom-arm64.cdx.json")
        (tp / "sbom" / "sbom-arm64").rmdir()

    r, out, _ = prepare(tmp_path, setup=setup)
    assert r.returncode == 0, r.stderr
    assert out["sbom_arm64"] == "true" and not out["missing"]


def test_a_user_owned_private_repository_is_never_tried_ac_280_5(tmp_path):  # AC-280.5
    r, out, calls = prepare(tmp_path, private="true", owner_type="User")
    assert r.returncode == 0, r.stderr
    assert out["mode"] == "never"
    assert out["image"] == f"ghcr.io/{LOWER}" and out["digest"] == MANIFEST_DIGEST
    assert out["provenance"] == "false" and out["sbom_amd64"] == "false" and out["sbom_arm64"] == "false"
    assert not [c for c in calls if c.startswith("attestation")]
    assert annotations(r.stdout) == []


@pytest.mark.parametrize("private, owner", [("true", "Organization"), ("false", "User"), ("false", "Organization")])
def test_every_other_repository_is_tried_ac_280_6(tmp_path, private, owner):  # AC-280.6
    r, out, _ = prepare(tmp_path, private=private, owner_type=owner)
    assert out["mode"] == "try" and out["provenance"] == "true"


def test_an_unresolvable_manifest_exits_1_ac_280_6(tmp_path):  # AC-280.6
    r, _, _ = prepare(tmp_path, flags={"docker-fail": "1"})
    assert r.returncode == 1
    assert annotations(r.stdout) == []


@pytest.mark.parametrize("what, expect", [
    ("no-file", "sbom arm64: no file sbom-arm64.cdx.json"),
    ("bad-json", "sbom arm64"),
    ("too-big", "is over the 16 MB limit"),
])
def test_a_missing_bad_or_huge_sbom_is_reported_and_unflagged_ac_280_6(tmp_path, what, expect):  # AC-280.6
    def setup(tp):
        p = tp / "sbom" / "sbom-arm64" / "sbom-arm64.cdx.json"
        if what == "no-file":
            p.unlink()
        elif what == "bad-json":
            p.write_text("{not json")
        else:
            p.write_text(json.dumps(sbom([{"name": "pad", "value": "x" * 17_500_000}])))

    r, out, _ = prepare(tmp_path, setup=setup)
    assert r.returncode == 0, r.stderr
    assert expect in out["missing"]
    assert out["sbom_arm64"] == "false" and out["sbom_amd64"] == "true" and out["provenance"] == "true"
    assert annotations(r.stdout) == []


def test_an_architecture_without_an_attest_step_is_reported_ac_280_6(tmp_path):  # AC-280.6
    r, out, _ = prepare(tmp_path, archs=("amd64", "riscv64"))
    assert r.returncode == 0, r.stderr
    assert "sbom riscv64: no attest step for this architecture" in out["missing"]
    assert out["sbom_amd64"] == "true"


def test_the_lookup_asks_for_this_images_attestations_ac_280_6(tmp_path):  # AC-280.6
    _, _, calls = prepare(tmp_path)
    verifies = [c for c in calls if c.startswith("attestation verify")]
    assert any(f"oci://ghcr.io/{LOWER}@{MANIFEST_DIGEST}" in c and f"--repo {REPO}" in c
               and f"--signer-workflow {REPO}/.github/workflows/ci.yml" in c and "--format json" in c
               and "--predicate-type" not in c for c in verifies)
    assert any("--predicate-type https://cyclonedx.org/bom" in c for c in verifies)


def verify_doc(run_id: str, arch: str | None = None) -> str:
    cert = {"runInvocationURI": f"https://github.com/{REPO}/actions/runs/{run_id}/attempts/1"}
    entry = {"verificationResult": {"signature": {"certificate": cert}}}
    if arch:
        entry["attestation"] = {"bundle": {}}
        entry["verificationResult"]["statement"] = {"predicate": sbom([{"name": "sdlc-foundry:image:arch", "value": arch}])}
    return json.dumps([entry])


def test_what_this_run_already_attested_is_not_attested_again_ac_280_6(tmp_path):  # AC-280.6
    # a successful rerun adds only what is missing: provenance and amd64 exist, arm64 does not
    flags = {"verify-provenance.json": verify_doc(RUN_ID), "verify-sbom.json": verify_doc(RUN_ID, "amd64")}
    r, out, _ = prepare(tmp_path, flags=flags)
    assert r.returncode == 0, r.stderr
    assert out["provenance"] == "false"
    assert out["sbom_amd64"] == "false" and out["sbom_arm64"] == "true"


def test_an_attestation_of_another_run_does_not_count_ac_280_6(tmp_path):  # AC-280.6
    flags = {"verify-provenance.json": verify_doc("111"), "verify-sbom.json": verify_doc("111", "amd64")}
    r, out, _ = prepare(tmp_path, flags=flags)
    assert out["provenance"] == "true" and out["sbom_amd64"] == "true" and out["sbom_arm64"] == "true"


# ---------------- report ----------------

SUBJECT = f"ghcr.io/{LOWER}@{MANIFEST_DIGEST}"
RUN_URL = f"https://github.example/{REPO}/actions/runs/{RUN_ID}"


def report(tmp_path: Path, **over):
    env = {**os.environ, "MODE": "try", "IMAGE": f"ghcr.io/{LOWER}", "DIGEST": MANIFEST_DIGEST, "SHA": SHA, "PRIVATE": "false",
           "MISSING": "", "PREPARE": "success", "PROVENANCE": "success", "SBOM_AMD64": "success", "SBOM_ARM64": "success",
           "RUN_URL": RUN_URL, "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    env.update(over)
    (tmp_path / "summary").write_text("")
    r = subprocess.run(["bash", str(SCRIPT), "report"], env=env, capture_output=True, text=True, timeout=60)
    return r, (tmp_path / "summary").read_text()


def test_report_on_success_prints_no_annotation_ac_280_6(tmp_path):  # AC-280.6
    r, summary = report(tmp_path)
    assert r.returncode == 0, r.stderr
    assert annotations(r.stdout) == []
    assert "attested" in r.stdout and SUBJECT in r.stdout


def test_report_of_a_never_mode_is_one_notice_ac_280_5(tmp_path):  # AC-280.5
    r, summary = report(tmp_path, MODE="never", PRIVATE="true", PROVENANCE="skipped", SBOM_AMD64="skipped", SBOM_ARM64="skipped")
    assert r.returncode == 0, r.stderr
    notes = annotations(r.stdout)
    assert len(notes) == 1 and notes[0].startswith("::notice::")
    assert f"no attestation for {SUBJECT}" in notes[0]
    assert "::warning::" not in r.stdout and "::error::" not in r.stdout
    assert "no attestation" in summary


@pytest.mark.parametrize("over, problem", [
    ({"PROVENANCE": "failure", "SBOM_AMD64": "skipped", "SBOM_ARM64": "skipped"}, "provenance failure"),
    ({"SBOM_ARM64": "cancelled"}, "sbom arm64 cancelled"),
    ({"PREPARE": "failure", "PROVENANCE": "skipped", "SBOM_AMD64": "skipped", "SBOM_ARM64": "skipped"}, "prepare failure"),
    ({"MISSING": "sbom arm64: no file sbom-arm64.cdx.json"}, "sbom arm64: no file sbom-arm64.cdx.json"),
])
def test_a_refusal_in_a_private_repository_is_one_notice_ac_280_5(tmp_path, over, problem):  # AC-280.5
    r, summary = report(tmp_path, PRIVATE="true", **over)
    assert r.returncode == 0, r.stderr
    notes = annotations(r.stdout)
    assert len(notes) == 1 and notes[0].startswith("::notice::")
    assert f"no attestation for {SUBJECT}" in notes[0] and problem in notes[0]
    assert problem in summary


@pytest.mark.parametrize("over, problem", [
    ({"PROVENANCE": "failure"}, "provenance failure"),
    ({"SBOM_AMD64": "cancelled"}, "sbom amd64 cancelled"),
    ({"PREPARE": "failure"}, "prepare failure"),
    ({"MISSING": "sbom amd64: 17.2 MB is over the 16 MB limit"}, "is over the 16 MB limit"),
])
def test_a_failure_in_a_public_repository_is_one_warning_naming_digest_and_rerun_ac_280_6(tmp_path, over, problem):  # AC-280.6
    r, summary = report(tmp_path, **over)
    assert r.returncode == 0, r.stderr
    notes = annotations(r.stdout)
    assert len(notes) == 1 and notes[0].startswith("::warning::")
    assert MANIFEST_DIGEST in notes[0] and problem in notes[0]
    assert "rerun" in notes[0] and RUN_URL in notes[0] and "attest" in notes[0]
    assert "::notice::" not in r.stdout
    assert problem in summary


def test_a_skipped_step_is_no_problem_ac_280_6(tmp_path):  # AC-280.6
    r, _ = report(tmp_path, SBOM_ARM64="skipped")
    assert r.returncode == 0, r.stderr
    assert annotations(r.stdout) == []
    assert SUBJECT in r.stdout


def test_every_step_skipped_after_a_good_prepare_means_already_attested_ac_280_6(tmp_path):  # AC-280.6
    r, _ = report(tmp_path, PROVENANCE="skipped", SBOM_AMD64="skipped", SBOM_ARM64="skipped")
    assert r.returncode == 0, r.stderr
    assert annotations(r.stdout) == []
    assert "already attested by this run" in r.stdout and SUBJECT in r.stdout


def test_report_without_a_digest_names_the_sha_tag_ac_280_6(tmp_path):  # AC-280.6
    r, _ = report(tmp_path, DIGEST="", PREPARE="failure")
    notes = annotations(r.stdout)
    assert len(notes) == 1 and f"ghcr.io/{LOWER}:sha-{SHA}" in notes[0]


# ---------------- one script, six identical copies, no Jinja tokens ----------------

def test_the_script_is_in_every_image_template_without_jinja_tokens_ac_280_6():  # AC-280.6
    assert SCRIPT.is_file()
    src = SCRIPT.read_bytes()
    assert src.startswith(b"#!") and b"prepare" in src and b"report" in src
    for token in (b"{{", b"{%", b"{#"):
        assert token not in src
    for t in IMAGE:
        assert (TEMPLATES / t / "scripts" / "image-attest.sh").read_bytes() == src, t


def test_the_copy_sync_keeps_the_five_copies_ac_280_6():  # AC-280.6
    import importlib.util

    spec = importlib.util.spec_from_file_location("sync_template_copies", ROOT / "scripts" / "sync-template-copies.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pairs = {(s, d) for s, d in mod.COPIES}
    for t in ("service-go", "service-java", "service-typescript", "service-dotnet", "web-nextjs"):
        assert (SCRIPT, TEMPLATES / t / "scripts" / "image-attest.sh") in pairs, t
