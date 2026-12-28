"""Spec 236 (#1263), AC-236.2 and AC-236.3: the scan verdict of `release wait` comes from Trivy's JSON report, uploaded as an
`image-scan-*` artifact by the templates; a run without a readable report is UNKNOWN, never RED or GREEN from the log.

Contract: design.md, "Template scan steps", "scanresult.py" and "`cplat component release wait`"."""
import json
import re
from pathlib import Path

import pytest
import yaml

from gates236_support import IGNORE, ReleaseWorld, report

ROOT = Path(__file__).resolve().parents[2]
IMAGE_TEMPLATES = ["service-python", "service-go", "service-java", "service-typescript", "service-dotnet", "web-nextjs"]
SCAN_NAME = "Scan the image for fixable HIGH/CRITICAL vulnerabilities"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return ReleaseWorld(tmp_path, monkeypatch)


# ---------------- the templates ----------------

def scan_steps(template, job):
    """The workflow text of `template` cut at its `job:` header, then the steps (Jinja escapes undone) as a YAML list."""
    text = (ROOT / "templates" / template / ".github" / "workflows" / "ci.yml").read_text()
    text = text.replace("{{ '{{' }}", "{{").replace("{{ '}}' }}", "}}")
    text = re.sub(r"\{%.*?%\}", "", text)
    text = re.sub(r"\{\{\s*(?!\s*(?:github|matrix|steps|secrets|env|runner|inputs|needs|vars|format|always|contains|startsWith|fromJSON|hashFiles)).*?\}\}", "x", text)
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    return ((doc.get("jobs") or {}).get(job) or {}).get("steps")


@pytest.mark.parametrize("template", IMAGE_TEMPLATES)
def test_the_docker_job_writes_the_scan_as_json_and_uploads_it_ac_236_2(template):  # AC-236.2
    steps = scan_steps(template, "docker")
    assert steps, f"{template}: ci.yml does not parse or has no docker job"
    scan = next(s for s in steps if s.get("name") == SCAN_NAME)
    assert scan["with"].get("format") == "json" and scan["with"].get("output") == "image-scan-${{ matrix.arch }}.json"
    assert scan["with"].get("severity") == "CRITICAL,HIGH" and scan["with"].get("ignore-unfixed") is True
    up = next((s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact@") and
               (s.get("with") or {}).get("name") == "image-scan-${{ matrix.arch }}"), None)
    assert up is not None, "no upload step for the image scan"
    assert "always()" in up["if"] and up["with"]["path"] == "image-scan-${{ matrix.arch }}.json"
    assert up["with"]["if-no-files-found"] == "ignore" and "retention-days" not in up["with"]
    assert any(s.get("name") == "Show the scan findings" and "jq" in s.get("run", "") for s in steps)


@pytest.mark.parametrize("template", IMAGE_TEMPLATES)
def test_the_release_image_job_uploads_its_scan_even_when_it_fails_ac_236_2(template):  # AC-236.2
    steps = scan_steps(template, "release-image")
    assert steps, f"{template}: ci.yml does not parse or has no release-image job"
    scan = next(s for s in steps if s.get("name") == SCAN_NAME)
    assert scan["with"].get("format") == "json" and scan["with"].get("output") == "image-scan-release.json"
    assert str(scan["with"].get("exit-code")) == "1"
    up = next((s for s in steps if (s.get("with") or {}).get("name") == "image-scan-release"), None)
    assert up is not None, "no upload step for image-scan-release"
    assert str(up["uses"]).startswith("actions/upload-artifact@") and up["if"].strip() == "always()"


# ---------------- scanresult ----------------

def test_blocking_counts_high_critical_fixed_and_not_accepted_ac_236_2():  # AC-236.2
    import scanresult
    rep = report(("CVE-2026-1", "HIGH", "1.2"), ("CVE-2026-2", "CRITICAL", "2.0"), ("CVE-2026-3", "MEDIUM", "3"),
                 ("CVE-2026-4", "HIGH", ""), ("CVE-2026-5", "HIGH", "5"), ("CVE-2026-1", "HIGH", "1.2"))
    found = scanresult.blocking(rep, {"CVE-2026-5"})
    assert [f.id for f in found] == ["CVE-2026-1", "CVE-2026-2"]
    assert found[0].severity == "HIGH" and found[0].fixed == "1.2" and found[0].pkg == "libssl3" and found[0].installed == "3.5.1-1"


def test_blocking_tolerates_null_results_and_refuses_a_non_report_ac_236_2():  # AC-236.2
    import scanresult
    import verdict
    assert scanresult.blocking({"Results": None}, set()) == []
    assert scanresult.blocking({"Results": [{"Target": "x", "Vulnerabilities": None}, {"Target": "y"}]}, set()) == []
    with pytest.raises(verdict.Unreadable):
        scanresult.blocking({"unrelated": 1}, set())
    with pytest.raises(verdict.Unreadable):
        scanresult.blocking(["not", "a", "dict"], set())  # type: ignore[arg-type]


def test_the_artifact_of_an_image_job_is_named_after_its_arch_ac_236_2():  # AC-236.2
    import scanresult
    assert scanresult.ARTIFACT_PREFIX == "image-scan-" and scanresult.RELEASE_ARTIFACT == "image-scan-release"
    assert scanresult.expected_artifact("docker (amd64, ubuntu-latest)") == "image-scan-amd64"
    assert scanresult.expected_artifact("docker (arm64, ubuntu-24.04-arm)") == "image-scan-arm64"
    assert scanresult.expected_artifact("release-image (ubuntu-latest)") == "image-scan-release"
    assert scanresult.expected_artifact("test") is None and scanresult.expected_artifact("pin-dev") is None


def test_wait_counts_only_the_findings_of_the_report_ac_236_2(world, capsys):  # AC-236.2
    world.reports["image-scan-amd64"] = report(("CVE-2026-107494", "HIGH", "1"), ("CVE-2026-124709", "CRITICAL", "2"),
                                               ("CVE-2026-9", "LOW", "3"))
    rc, out = world.wait(capsys)
    lines = out.splitlines()
    assert rc == 1 and any(ln.startswith("RED:") and "CVE-2026-124709" in ln for ln in lines)
    assert not any(ln.startswith("RED:") and ("CVE-2026-107494" in ln or "CVE-2026-9" in ln) for ln in lines)


def test_an_id_only_in_the_log_text_never_changes_the_verdict_ac_236_2(world, capsys):  # AC-236.2
    world.logs = ("docker\tScan the image\t2026-12-04T14:30:00Z #   - id: CVE-2026-00000\n"
                  "docker\tScan the image\t2026-12-04T14:30:00Z │ libssl3 │ CVE-2026-777 │ HIGH │ fixed │\n")
    rc, out = world.wait(capsys, "--commit", world.sha, "--json")
    d = json.loads(out)
    assert rc == 0 and d["verdict"] == "green" and d["findings"] == []


def test_an_accepted_id_does_not_block_at_the_commit_ac_236_2(world, capsys):  # AC-236.2
    assert "CVE-2026-107494" in IGNORE
    world.reports["image-scan-amd64"] = report(("CVE-2026-107494", "HIGH", "1"))
    rc, out = world.wait(capsys)
    assert rc == 0 and out.splitlines()[1].startswith("GREEN:")


def test_a_failed_tag_run_names_the_blocking_ids_of_the_release_scan_ac_236_2(world, capsys):  # AC-236.2
    world.tag_runs = [{"databaseId": 43, "status": "completed", "conclusion": "failure"}]
    world.jobs = [{"databaseId": 9, "name": "release-image (ubuntu-latest)", "status": "completed", "conclusion": "failure"}]
    world.artifacts = [{"name": "image-scan-release", "expired": False}]
    world.reports = {"image-scan-release": report(("CVE-2026-555", "HIGH", "1"))}
    rc, out = world.wait(capsys, "--tag", "v0.1.0")
    assert rc == 1 and "RED:" in out and any(ln.startswith("Cause:") and "CVE-2026-555" in ln for ln in out.splitlines())


def test_a_failed_tag_run_without_a_readable_scan_result_says_so_in_its_cause_ac_236_2(world, capsys):  # AC-236.2, AC-236.3
    world.tag_runs = [{"databaseId": 43, "status": "completed", "conclusion": "failure"}]
    world.jobs = [{"databaseId": 9, "name": "release-image (ubuntu-latest)", "status": "completed", "conclusion": "failure"}]
    world.artifacts = []
    rc, out = world.wait(capsys, "--tag", "v0.1.0")
    lines = out.splitlines()
    assert rc == 1 and any(ln.startswith("RED:") for ln in lines)
    assert any(ln.startswith("Cause: the scan result could not be read (") and ln.endswith(")") for ln in lines)


def test_accepted_ids_come_from_the_trivyignore_at_the_given_commit_not_at_head_ac_236_2(world, capsys):  # AC-236.2
    """c1 accepts the CVE; c2 (the clone's HEAD) removes the file. The same report is GREEN at c1 and RED at c2."""
    from gates236_support import git
    c1 = world.sha
    git(world.repo, "rm", "-q", ".trivyignore.yaml")
    git(world.repo, "commit", "-q", "-m", "drop the accepted entry")
    c2 = git(world.repo, "rev-parse", "HEAD")
    world.reports["image-scan-amd64"] = report(("CVE-2026-107494", "HIGH", "1"))
    world.sha = c1
    rc, out = world.wait(capsys, "--commit", c1, "--json")
    assert rc == 0 and json.loads(out)["verdict"] == "green"
    world.sha = c2
    rc, out = world.wait(capsys, "--commit", c2, "--json")
    d = json.loads(out)
    assert rc == 1 and d["verdict"] == "red" and d["findings"] == ["CVE-2026-107494"]


# ---------------- UNKNOWN on a missing result ----------------

@pytest.mark.parametrize("kind", ["missing", "expired", "list failed", "download failed", "not json", "not a report"])
def test_a_run_without_a_readable_scan_result_is_unknown_naming_run_and_result_ac_236_3(world, capsys, kind):  # AC-236.3, AC-236.7
    if kind == "missing":
        world.artifacts = []
    elif kind == "expired":
        world.artifacts = [{"name": "image-scan-amd64", "expired": True}]
    elif kind == "list failed":
        world.fail["api"] = "HTTP 502"
    elif kind == "download failed":
        world.fail["run download"] = "HTTP 410: expired"
    elif kind == "not json":
        world.reports["image-scan-amd64"] = '{"Results": [ this is not json'     # written as it is: unparseable text
    else:
        world.reports["image-scan-amd64"] = {"unrelated": 1}                      # valid JSON, but no Trivy report
    rc, out = world.wait(capsys)
    lines = out.splitlines()
    assert rc == 3
    assert any(ln.startswith("UNKNOWN: the image scan result image-scan-amd64 of run 42: ") for ln in lines)
    rechecks = [ln for ln in lines if ln.startswith("Re-check: ")]
    assert len(rechecks) == 1 and "gh run rerun 42 --job 7 -R acme/web" in rechecks[0] and "cplat component release wait --commit" in rechecks[0]  # interface: the command line a caller runs to re-check
    assert not any(ln.startswith(("GREEN:", "RED:")) for ln in lines)


def test_a_missing_result_never_falls_back_to_the_log_ac_236_3(world, capsys):  # AC-236.3
    world.artifacts = []
    world.logs = "docker\tScan\t2026-12-04T14:30:00Z │ libssl3 │ CVE-2026-777 │ HIGH │ fixed │\n"
    rc, out = world.wait(capsys)
    assert rc == 3 and "CVE-2026-777" not in out


def test_a_repo_from_an_older_template_is_told_to_update_ac_236_3(world, capsys):  # AC-236.3
    (world.repo / ".github" / "workflows" / "ci.yml").write_text("jobs:\n  docker:\n    steps:\n      - run: echo old\n")
    from gates236_support import git
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-q", "-m", "old template")
    sha = git(world.repo, "rev-parse", "HEAD")
    world.sha = sha
    world.artifacts = []
    rc, out = world.wait(capsys, "--commit", sha, "--json")
    d = json.loads(out)
    assert rc == 3 and d["verdict"] == "unknown" and "/platform:update" in d["reason"] and "predates" in d["reason"]
    assert "gh run rerun" in d["recheck"]


def test_a_current_template_is_not_told_to_update_ac_236_3(world, capsys):  # AC-236.3
    world.artifacts = []
    rc, out = world.wait(capsys, "--commit", world.sha, "--json")
    assert rc == 3 and "/platform:update" not in json.loads(out)["reason"]


def test_predates_reads_the_workflow_at_the_commit_ac_236_3(world):  # AC-236.3
    import scanresult
    assert scanresult.predates(world.repo, world.sha) is False
    (world.repo / ".github" / "workflows" / "ci.yml").write_text("jobs: {}\n")
    from gates236_support import git
    git(world.repo, "commit", "-qam", "older")
    assert scanresult.predates(world.repo, git(world.repo, "rev-parse", "HEAD")) is True


def test_read_returns_one_report_per_image_job_that_ran_ac_236_3(world):  # AC-236.3, AC-236.7
    import scanresult
    import verdict
    jobs = world.jobs + [{"databaseId": 8, "name": "docker (arm64, ubuntu-24.04-arm)", "conclusion": "skipped"},
                         {"databaseId": 6, "name": "test", "conclusion": "success"}]
    got = scanresult.read(world.repo, "acme/web", "42", jobs)
    assert list(got) == ["image-scan-amd64"] and got["image-scan-amd64"]["Results"] is not None
    world.artifacts = []
    with pytest.raises(verdict.Unreadable) as e:
        scanresult.read(world.repo, "acme/web", "42", jobs)
    assert e.value.what == "the image scan result image-scan-amd64 of run 42"
