"""#1177 (journey 35): `cplat component release wait` gave GREEN although main's run had reported fixable HIGH/CRITICAL
findings in its image scan (exit-code 0 on main), so the tag's release-image job failed the same scan and no image existed;
and the release was reported done before the tag's image job had run.

Since spec 236 the scan verdict comes from Trivy's JSON report (the `image-scan-*` artifact), never from the log.

Seams: `ship.gh` (run list, run view --json jobs, the artifact list, run download) and the clock of `waits`.
"""
import json
import subprocess
from pathlib import Path

import pytest

import cplat
import ship
from trivy_fixtures import trivy_report

SHA = "2b9da3e" + "0" * 33
FINDINGS = [("libssl3", "CVE-2026-107494", "HIGH"), ("libssl3", "CVE-2026-124709", "HIGH")]
IMAGE_JOBS = [{"databaseId": 7, "name": "docker (amd64, ubuntu-latest)", "conclusion": "success"},
              {"databaseId": 8, "name": "docker (arm64, ubuntu-24.04-arm)", "conclusion": "success"},
              {"databaseId": 9, "name": "test (vitest + coverage)", "conclusion": "success"}]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    repo = tmp_path / "web"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/acme/web.git"], cwd=repo, check=True)
    t = {"now": 100.0}
    monkeypatch.setattr("waits.now", lambda: t["now"])
    monkeypatch.setattr("waits.sleep", lambda s: t.__setitem__("now", t["now"] + s))
    w = {"runs": [{"databaseId": 42, "status": "completed", "conclusion": "success"}], "jobs": list(IMAGE_JOBS),
         "reports": {"image-scan-amd64": trivy_report([]), "image-scan-arm64": trivy_report([])}, "calls": []}

    def gh(args, *, cwd, check=True):
        w["calls"].append(args)
        key = " ".join(args[:2])
        ship.GH_ERRORS[key] = ""
        if args[:2] == ["run", "list"]:
            return json.dumps(w["runs"])
        if args[:2] == ["run", "download"]:
            name, out = args[args.index("-n") + 1], Path(args[args.index("-D") + 1])
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{name}.json").write_text(json.dumps(w["reports"][name]))
            return ""
        if args[:2] == ["run", "view"] and "--log-failed" in args:
            return "release-image\tScan\t##[error] Process completed with exit code 1.\n"
        if args[:2] == ["run", "view"]:
            return json.dumps({"url": "https://github.com/acme/web/actions/runs/42", "jobs": w["jobs"]})
        if args[:1] == ["api"] and "/artifacts" in args[1]:
            return json.dumps({"artifacts": [{"name": n, "expired": False} for n in w["reports"]]})
        if args[:1] == ["api"]:
            return SHA + "\n"
        return ""
    monkeypatch.setattr(ship, "gh", gh)
    return repo, w, t


def wait(capsys, repo, *args):
    capsys.readouterr()
    rc = cplat.main(["component", "release", "wait", "--repo", str(repo), *args])
    out = capsys.readouterr().out.splitlines()
    assert out[0] in (f"Commit: {SHA}", "Tag: v0.1.0")
    return rc, out[1:]


def test_findings_in_mains_image_scan_refuse_the_tag_and_name_the_cves(world, capsys):
    repo, w, _ = world
    w["reports"] = {"image-scan-amd64": trivy_report(FINDINGS), "image-scan-arm64": trivy_report(FINDINGS)}
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 1 and not any(ln.startswith("GREEN:") for ln in out)
    assert out[0].startswith("RED:") and "CVE-2026-107494, CVE-2026-124709" in out[0]
    assert out[-1].startswith("Next:") and "patched base image" in out[-1] and "No tag is pushed" in out[-1]
    read = [c for c in w["calls"] if c[:2] == ["run", "download"]]
    assert sorted(c[c.index("-n") + 1] for c in read) == ["image-scan-amd64", "image-scan-arm64"]   # only the image jobs' results
    assert not [c for c in w["calls"] if "--log" in c or "--job" in c]                               # no log is read


def test_a_clean_image_scan_gives_green(world, capsys):
    repo, w, _ = world
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 0 and out == [f"GREEN: main's ci run 42 on {SHA} passed; its image can be tagged"]


def test_an_unreadable_scan_result_is_unknown_and_never_green(world, capsys):
    repo, w, _ = world
    w["reports"] = {}
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 3 and out[0].startswith("UNKNOWN: the image scan result image-scan-amd64 of run 42: ")
    assert out[1].startswith("Re-check: gh run rerun 42 --job 7 -R acme/web, then cplat component release wait --commit")
    assert not any(ln.startswith(("GREEN:", "RED:")) for ln in out)


def test_a_run_without_an_image_job_is_green_without_reading_a_result(world, capsys):
    repo, w, _ = world
    w["jobs"] = [{"databaseId": 9, "name": "test (pytest + coverage)", "conclusion": "success"}]
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 0 and len(out) == 1 and not [c for c in w["calls"] if c[:2] == ["run", "download"]]


# ---------------- wait --tag: the release is done only once the tag's image job passed ----------------

def test_the_tags_run_passing_is_green_and_ready_for_prod(world, capsys):
    repo, w, _ = world
    w["jobs"] = [{"databaseId": 11, "name": "release-image (re-tag the image main already built and tested)",
                  "conclusion": "success"}]
    rc, out = wait(capsys, repo, "--tag", "v0.1.0")
    listed = next(c for c in w["calls"] if c[:2] == ["run", "list"])
    assert listed[listed.index("--branch") + 1] == "v0.1.0" and listed[listed.index("--commit") + 1] == SHA
    assert rc == 0 and out[0].startswith("GREEN:") and "release-image" in out[0] and "ready for prod" in out[0]


def test_the_tags_image_job_failing_on_the_scan_is_red_with_the_cves_and_next_step(world, capsys):
    repo, w, _ = world
    w["runs"] = [{"databaseId": 47357069378, "status": "completed", "conclusion": "failure"}]
    w["jobs"] = [{"databaseId": 11, "name": "release-image (re-tag the image main already built and tested)",
                  "conclusion": "failure"}]
    w["reports"] = {"image-scan-release": trivy_report(FINDINGS)}
    rc, out = wait(capsys, repo, "--tag", "0.1.0")
    assert rc == 1 and out[0].startswith("RED: v0.1.0's ci run 47357069378 failure")
    assert "no 0.1.0 image exists" in out[0] and "not ready for prod" in out[0]
    assert any(ln.startswith("Cause:") and "CVE-2026-124709" in ln for ln in out)
    assert out[-1].startswith("Next:") and "patched base image" in out[-1] and "stays without an image" in out[-1]


def test_the_tags_run_failing_otherwise_names_the_rerun(world, capsys):
    repo, w, _ = world
    w["runs"] = [{"databaseId": 5, "status": "completed", "conclusion": "failure"}]
    w["jobs"] = [{"databaseId": 11, "name": "release-image (re-tag)", "conclusion": "failure"}]
    w["reports"] = {"image-scan-release": trivy_report([])}
    rc, out = wait(capsys, repo, "--tag", "v0.1.0")
    assert rc == 1 and not any(ln.startswith("Cause:") for ln in out)
    assert any("exit code 1" in ln for ln in out) and "gh run rerun 5 --failed" in out[-1]


def test_a_refused_attestation_is_not_named_transient(world, capsys, monkeypatch):
    """#1365: GitHub refuses provenance attestations on user-owned private repos; a rerun fails the same way."""
    repo, w, _ = world
    w["runs"] = [{"databaseId": 6, "status": "completed", "conclusion": "failure"}]
    w["jobs"] = [{"databaseId": 12, "name": "publish (the jar to GitHub Packages)", "conclusion": "failure"}]
    w["reports"] = {}
    inner = ship.gh

    def gh(args, *, cwd, check=True):
        if args[:2] == ["run", "view"] and "--log-failed" in args:
            return ("publish\tAttest the build provenance\t##[error]Error: Failed to persist attestation: Feature not "
                    "available for user-owned private repositories.\n")
        return inner(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", gh)
    rc, out = wait(capsys, repo, "--tag", "v0.1.0")
    assert rc == 1 and out[0].startswith("RED:")
    assert any(ln.startswith("Cause:") and "not transient" in ln for ln in out)
    assert "gh run rerun" not in out[-1] and "/platform:update" in out[-1]


def test_no_run_for_the_tag_is_red_after_the_grace(world, capsys):
    repo, w, t = world
    w["runs"] = []
    rc, out = wait(capsys, repo, "--tag", "v0.1.0")
    assert rc == 1 and out[0].startswith("NO RUN:") and t["now"] - 100 >= 120


def test_a_tag_run_still_going_at_the_limit_is_unknown_with_3(world, capsys):
    repo, w, _ = world
    w["runs"] = [{"databaseId": 5, "status": "in_progress", "conclusion": ""}]
    rc, out = wait(capsys, repo, "--tag", "v0.1.0", "--timeout", "60")
    assert rc == 3 and out[0].startswith("UNKNOWN:") and out[1].startswith("Re-check: cplat component release wait --tag v0.1.0")
