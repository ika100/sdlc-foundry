"""Spec 280 acceptance tests: main's ci run attests the published manifest (workflow structure of the six image templates) and
SECURITY.md shows how to verify it.

What only a real GitHub run proves (AC-280.1 to AC-280.3 live) is covered by plan task t9; here the workflow structure, the
documentation and the unchanged scan/upload/release lines are checked.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import core  # noqa: F401  (puts scripts/ on sys.path)
import shapes  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "templates"
IMAGE = ["service-python", "service-go", "service-java", "service-typescript", "service-dotnet", "web-nextjs"]
SBOM_TYPE = "https://cyclonedx.org/bom"


def workflow(template: str) -> dict:
    return shapes.workflow(TEMPLATES / template / ".github" / "workflows" / "ci.yml")


def jobs(template: str) -> dict:
    return workflow(template)["jobs"]


def attest(template: str) -> dict:
    j = jobs(template)
    assert "attest" in j, f"{template}: the workflow has no job 'attest'"
    return j["attest"]


def as_list(v) -> list:
    return [] if v is None else ([v] if isinstance(v, str) else list(v))


def step(template: str, sid: str) -> dict:
    for s in attest(template)["steps"]:
        if s.get("id") == sid:
            return s
    raise AssertionError(f"{template}: attest has no step {sid!r}")


def uses(template: str, name: str) -> list[dict]:
    return [s for s in attest(template)["steps"] if str(s.get("uses", "")).startswith(name + "@")]


@pytest.mark.parametrize("t", IMAGE)
def test_attest_runs_after_the_publish_on_main_only_ac_280_4(t):  # AC-280.4
    a = attest(t)
    assert {"docker", "image-scan", "docker-publish", "publish-reused"} <= set(as_list(a["needs"]))
    cond = str(a["if"])
    assert "refs/heads/main" in cond and "push" in cond and "!cancelled()" in cond
    assert "needs.docker-publish.result == 'success'" in cond and "needs.publish-reused.result == 'success'" in cond


@pytest.mark.parametrize("t", IMAGE)
def test_nothing_that_pins_dev_waits_for_attest_ac_280_4(t):  # AC-280.4
    j = jobs(t)
    attest(t)                                                 # the job exists: the absence checks below mean something
    assert as_list(j["pin-dev"]["needs"]) == ["docker-publish"]
    for name, job in j.items():
        if name != "attest":
            assert "attest" not in as_list(job.get("needs")), f"{t}: {name} waits for attest"
    # the reused path dispatches inline, before attest starts
    assert "attest" not in as_list(j["publish-reused"].get("needs"))
    assert "attest" not in as_list(j["docker-publish"].get("needs"))


@pytest.mark.parametrize("t", IMAGE)
def test_attest_has_the_permissions_for_provenance_and_the_registry_ac_280_1(t):  # AC-280.1
    p = attest(t)["permissions"]
    assert p["id-token"] == "write" and p["attestations"] == "write" and p["packages"] == "write" and p["contents"] == "read"


@pytest.mark.parametrize("t", IMAGE)
def test_the_provenance_is_attested_for_the_manifest_digest_ac_280_1(t):  # AC-280.1
    s = step(t, "provenance")
    assert str(s["uses"]).startswith("actions/attest-build-provenance@")
    assert re.search(r"@[0-9a-f]{40}", s["uses"])
    w = s["with"]
    assert w["push-to-registry"] in (True, "true")
    assert "steps.prepare.outputs.digest" in str(w["subject-digest"]) and "steps.prepare.outputs.image" in str(w["subject-name"])


@pytest.mark.parametrize("t", IMAGE)
@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_one_cyclonedx_sbom_is_attested_for_each_architecture_ac_280_2(t, arch):  # AC-280.2
    s = step(t, f"sbom-{arch}")
    assert str(s["uses"]).startswith("actions/attest@") and re.search(r"@[0-9a-f]{40}", s["uses"])
    w = s["with"]
    assert w["predicate-type"] == SBOM_TYPE
    assert f"sbom_{arch}_path" in str(w["predicate-path"])
    assert "steps.prepare.outputs.digest" in str(w["subject-digest"])
    assert w["push-to-registry"] in (True, "true")
    assert f"sbom_{arch}" in str(s["if"])


@pytest.mark.parametrize("t", IMAGE)
def test_provenance_then_sbom_amd64_then_sbom_arm64_in_one_job_ac_280_2(t):  # AC-280.2
    ids = [s.get("id") for s in attest(t)["steps"]]
    assert ids.index("prepare") < ids.index("provenance") < ids.index("sbom-amd64") < ids.index("sbom-arm64")
    assert "strategy" not in attest(t)                       # a matrix would make several jobs report


@pytest.mark.parametrize("t", IMAGE)
def test_no_attest_step_can_fail_the_run_ac_280_6(t):  # AC-280.6
    steps = attest(t)["steps"]
    report = [s for s in steps if "image-attest.sh report" in str(s.get("run", ""))]
    assert len(report) == 1 and report[0].get("if") == "always()"
    for s in steps:
        if s is not report[0]:
            assert s.get("continue-on-error") in (True, "true"), f"{t}: {s.get('name') or s.get('uses')} can fail the job"
    for sid in ("provenance", "sbom-amd64", "sbom-arm64"):
        assert step(t, sid)["timeout-minutes"] == 5


@pytest.mark.parametrize("t", IMAGE)
def test_the_job_runs_the_script_and_gives_it_the_run_context_ac_280_5(t):  # AC-280.5
    prep = step(t, "prepare")
    assert "image-attest.sh prepare" in prep["run"]
    for k in ("REPO", "SHA", "RUN_ID", "PRIVATE", "OWNER_TYPE", "SBOM_DIR", "DIGESTS_DIR", "OUT_DIR"):
        assert k in prep["env"], f"{t}: prepare lacks {k}"
    rep = [s for s in attest(t)["steps"] if "image-attest.sh report" in str(s.get("run", ""))][0]
    for k in ("MODE", "IMAGE", "DIGEST", "SHA", "PRIVATE", "MISSING", "PREPARE", "PROVENANCE", "SBOM_AMD64", "SBOM_ARM64", "RUN_URL"):
        assert k in rep["env"], f"{t}: report lacks {k}"


@pytest.mark.parametrize("t", IMAGE)
def test_the_job_logs_in_to_ghcr_and_checks_out_the_script_ac_280_1(t):  # AC-280.1
    login = uses(t, "docker/login-action")
    assert login and all(s["with"].get("registry") == "ghcr.io" for s in login)
    checkout = uses(t, "actions/checkout")
    assert checkout and any("scripts/image-attest.sh" in str(s.get("with", {}).get("sparse-checkout", "")) for s in checkout)


@pytest.mark.parametrize("t", IMAGE)
def test_the_job_reads_this_runs_sbom_and_digest_artifacts_ac_280_2(t):  # AC-280.2
    dl = uses(t, "actions/download-artifact")
    patterns = {str(s["with"].get("pattern")): s["with"] for s in dl}
    assert "sbom-*" in patterns and "digests-*" in patterns
    assert not patterns["digests-*"].get("merge-multiple")            # prepare reads one directory per architecture


@pytest.mark.parametrize("t", IMAGE)
def test_the_release_run_creates_no_attestation_ac_280_3(t):  # AC-280.3
    attest(t)                                                 # the job exists: the absence checks below mean something
    rel = jobs(t)["release-image"]
    perms = rel.get("permissions") or {}
    assert "id-token" not in perms and "attestations" not in perms
    for s in rel["steps"]:
        assert "attest" not in str(s.get("uses", "")), f"{t}: release-image attests"
        assert "image-attest" not in str(s.get("run", ""))
    assert "attest" not in as_list(rel.get("needs"))


@pytest.mark.parametrize("t", IMAGE)
def test_attest_is_never_run_for_a_tag_ac_280_3(t):  # AC-280.3
    cond = str(attest(t)["if"])
    assert "github.ref == 'refs/heads/main'" in cond and "github.event_name == 'push'" in cond
    assert "refs/tags" not in cond


@pytest.mark.parametrize("t", IMAGE)
def test_sboms_are_still_uploaded_for_90_days_and_scans_still_report_only_ac_280_8(t):  # AC-280.8
    j = jobs(t)
    for job in ("docker", "image-scan"):                              # both upload sbom-<arch>
        sboms = [s for s in j[job]["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@")
                 and str(s["with"].get("name", "")).startswith("sbom-")]
        assert sboms, f"{t}: {job} uploads no sbom-<arch>"
        assert all(str(s["with"].get("retention-days")) == "90" for s in sboms), f"{t}: {job} sbom retention is not 90 days"
    docker_scans = [s for s in j["docker"]["steps"] if "trivy-action" in str(s.get("uses", "")) and "exit-code" in s["with"]]
    assert docker_scans
    for s in docker_scans:                                            # report-only on main, blocking only for a tag
        ec = str(s["with"].get("exit-code"))
        assert ec == "0" or ec == "${{ startsWith(github.ref, 'refs/tags/v') && '1' || '0' }}", f"{t}: docker scan exit-code {ec}"
    scan = [s for s in j["image-scan"]["steps"] if "trivy" in str(s.get("uses", "")) and "exit-code" in s["with"]]
    assert scan and all(str(s["with"].get("exit-code")) == "0" for s in scan)
    rel = [s for s in j["release-image"]["steps"] if "trivy" in str(s.get("uses", "")) and "exit-code" in s["with"]]
    assert rel and all(str(s["with"].get("exit-code")) == "1" for s in rel)
    assert as_list(j["release-image"]["needs"]) == ["main-ci"] or "main-ci" in as_list(j["release-image"]["needs"])


# ---------------- AC-280.7: the docs ----------------

def section() -> str:
    text = (ROOT / "SECURITY.md").read_text()
    m = re.search(r"^## Verifying a service image\s*$(.*?)(?=^## |\Z)", text, re.S | re.M)
    assert m, "SECURITY.md has no section '## Verifying a service image'"
    return m.group(1)


def test_the_section_shows_both_verify_commands_ac_280_7():  # AC-280.7
    s = section()
    assert "gh attestation verify oci://ghcr.io/<owner>/<repo>:" in s
    assert "--repo <owner>/<repo>" in s
    assert "--signer-workflow <owner>/<repo>/.github/workflows/ci.yml" in s
    assert f"--predicate-type {SBOM_TYPE}" in s
    assert s.count("gh attestation verify") >= 2 and "--format json" in s


def test_the_section_says_which_repositories_have_attestations_ac_280_7():  # AC-280.7
    s = section().lower()
    assert "public" in s and "private" in s and "enterprise cloud" in s
    assert "notice" in s                                              # a user-owned private repository's main run prints one


def test_the_section_explains_the_reused_image_attestations_ac_280_7():  # AC-280.7
    s = " ".join(section().split())
    assert "reused" in s
    assert "main's run" in s and "pull request's run" in s
    assert "per-architecture" in s


def test_the_section_follows_the_hardening_list_ac_280_7():  # AC-280.7
    text = (ROOT / "SECURITY.md").read_text()
    assert "## Verifying a service image" in text, "SECURITY.md has no section '## Verifying a service image'"
    assert text.index("## Hardening already in place") < text.index("## Verifying a service image")
