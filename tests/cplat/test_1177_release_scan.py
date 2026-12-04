"""#1177 (journey 35): `cplat component release wait` gave GREEN although main's run had reported fixable HIGH/CRITICAL
findings in its image scan (exit-code 0 on main), so the tag's release-image job failed the same scan and no image existed;
and the release was reported done before the tag's image job had run.

Seams: `ship.gh` (run list, run view --json jobs, run view --job --log) and the clock of `waits`.
"""
import json
import subprocess

import pytest

import cplat
import comprelease
import ship

SHA = "2b9da3e" + "0" * 33
TS = "2026-12-04T14:30:00.0000000Z"
STEP = "Scan the image for fixable HIGHCRITICAL vulnerabilities"


def trivy_log(job, rows):
    """A `gh run view --job --log` of a docker job whose scan printed Trivy's table with `rows` (pkg, id, severity)."""
    lines = [f"{job}\tBuild\t{TS} #12 DONE 3.1s",
             f"{job}\t{STEP}\t{TS} ghcr.io/acme/web@sha256:abc (debian 13.8)",
             f"{job}\t{STEP}\t{TS} Total: {len(rows)} (HIGH: {len(rows)}, CRITICAL: 0)"]
    lines += [f"{job}\t{STEP}\t{TS} │ {pkg} │ {cve} │ {sev} │ fixed │ 3.5.1-1 │ 3.5.1-2 │ openssl: x │" for pkg, cve, sev in rows]
    return "\n".join(lines) + "\n"


FINDINGS = [("libssl3", "CVE-2026-107494", "HIGH"), ("libssl3", "CVE-2026-124709", "HIGH")]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    repo = tmp_path / "web"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/acme/web.git"], cwd=repo, check=True)
    t = {"now": 100.0}
    monkeypatch.setattr("waits.now", lambda: t["now"])
    monkeypatch.setattr("waits.sleep", lambda s: t.__setitem__("now", t["now"] + s))
    w = {"runs": [{"databaseId": 42, "status": "completed", "conclusion": "success"}],
         "jobs": [{"databaseId": 7, "name": "docker (amd64)", "conclusion": "success"},
                  {"databaseId": 8, "name": "docker (arm64)", "conclusion": "success"},
                  {"databaseId": 9, "name": "test (vitest + coverage)", "conclusion": "success"}],
         "logs": {}, "log_error": 0, "calls": []}

    def gh(args, *, cwd, check=True):
        w["calls"].append(args)
        key = " ".join(args[:2])
        ship.GH_ERRORS[key] = ""
        if args[:2] == ["run", "list"]:
            return json.dumps(w["runs"])
        if args[:2] == ["run", "view"] and "--job" in args:
            if w["log_error"]:
                w["log_error"] -= 1
                ship.GH_ERRORS[key] = "error connecting to api.github.com"
                return ""
            job = args[args.index("--job") + 1]
            return w["logs"].get(job, f"x\tBuild\t{TS} ok\n")
        if args[:2] == ["run", "view"] and "--log-failed" in args:
            return "release-image\tScan\t##[error] Process completed with exit code 1.\n"
        if args[:2] == ["run", "view"]:
            return json.dumps({"jobs": w["jobs"]})
        if args[:1] == ["api"]:
            return SHA + "\n"
        return ""
    monkeypatch.setattr(ship, "gh", gh)
    return repo, w, t


def wait(capsys, repo, *args):
    capsys.readouterr()
    rc = cplat.main(["component", "release", "wait", "--repo", str(repo), *args])
    return rc, capsys.readouterr().out.splitlines()


def test_findings_in_mains_image_scan_refuse_the_tag_and_name_the_cves(world, capsys):
    repo, w, _ = world
    w["logs"] = {"7": trivy_log("docker (amd64)", FINDINGS), "8": trivy_log("docker (arm64)", FINDINGS)}
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 1 and not any(ln.startswith("GREEN:") for ln in out)
    assert out[0].startswith("RED:") and "CVE-2026-107494, CVE-2026-124709" in out[0]
    assert out[-1].startswith("Next:") and "patched base image" in out[-1] and "No tag is pushed" in out[-1]
    read = [c for c in w["calls"] if "--job" in c]
    assert sorted(c[c.index("--job") + 1] for c in read) == ["7", "8"]     # only the image jobs' logs


def test_a_clean_image_scan_gives_green(world, capsys):
    repo, w, _ = world
    w["logs"] = {"7": trivy_log("docker (amd64)", []), "8": trivy_log("docker (arm64)", [])}
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 0 and out == [f"GREEN: main's ci run on {SHA[:7]} passed; its image can be tagged"]


def test_a_network_blip_reading_the_log_is_retried(world, capsys):
    repo, w, _ = world
    w["logs"] = {"7": trivy_log("docker (amd64)", FINDINGS)}
    w["log_error"] = 1
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 1 and "CVE-2026-107494" in out[0]


def test_an_unreadable_scan_says_so_and_does_not_block(world, capsys):
    repo, w, _ = world
    w["log_error"] = 99
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 0 and out[0].startswith("GREEN:")
    assert out[1].startswith("WARNING: cannot read the image scan of ci run 42") and "--tag" in out[1]


def test_a_run_without_an_image_job_is_green_without_reading_logs(world, capsys):
    repo, w, _ = world
    w["jobs"] = [{"databaseId": 9, "name": "test (pytest + coverage)", "conclusion": "success"}]
    rc, out = wait(capsys, repo, "--commit", SHA)
    assert rc == 0 and len(out) == 1 and not [c for c in w["calls"] if "--job" in c]


def test_scan_findings_counts_totals_and_collects_ids_once():
    log = trivy_log("docker (amd64)", FINDINGS) + trivy_log("docker (amd64)", [("node", "GHSA-abcd-efgh-ijkl", "CRITICAL")])
    assert comprelease.scan_findings(log) == (3, ["CVE-2026-107494", "CVE-2026-124709", "GHSA-abcd-efgh-ijkl"])


# ---------------- wait --tag: the release is done only once the tag's image job passed ----------------

def test_the_tags_run_passing_is_green_and_ready_for_prod(world, capsys):
    repo, w, _ = world
    w["jobs"] = [{"databaseId": 11, "name": "release-image (re-tag the image main already built and tested)",
                  "conclusion": "success"}]
    rc, out = wait(capsys, repo, "--tag", "v0.1.0")
    listed = next(c for c in w["calls"] if c[:2] == ["run", "list"])
    assert listed[listed.index("--branch") + 1] == "v0.1.0"
    assert rc == 0 and out[0].startswith("GREEN:") and "release-image" in out[0] and "ready for prod" in out[0]


def test_the_tags_image_job_failing_on_the_scan_is_red_with_the_cves_and_next_step(world, capsys):
    repo, w, _ = world
    w["runs"] = [{"databaseId": 47357069378, "status": "completed", "conclusion": "failure"}]
    w["jobs"] = [{"databaseId": 11, "name": "release-image (re-tag the image main already built and tested)",
                  "conclusion": "failure"}]
    w["logs"] = {"11": trivy_log("release-image", FINDINGS)}
    rc, out = wait(capsys, repo, "--tag", "0.1.0")
    assert rc == 1 and out[0].startswith("RED: v0.1.0's ci run 47357069378 failure")
    assert "no 0.1.0 image exists" in out[0] and "not ready for prod" in out[0]
    assert any(ln.startswith("Cause:") and "CVE-2026-124709" in ln for ln in out)
    assert out[-1].startswith("Next:") and "patched base image" in out[-1] and "stays without an image" in out[-1]


def test_the_tags_run_failing_otherwise_names_the_rerun(world, capsys):
    repo, w, _ = world
    w["runs"] = [{"databaseId": 5, "status": "completed", "conclusion": "failure"}]
    w["jobs"] = [{"databaseId": 11, "name": "release-image (re-tag)", "conclusion": "failure"}]
    rc, out = wait(capsys, repo, "--tag", "v0.1.0")
    assert rc == 1 and not any(ln.startswith("Cause:") for ln in out)
    assert any("exit code 1" in ln for ln in out) and "gh run rerun 5 --failed" in out[-1]


def test_no_run_for_the_tag_is_red_after_the_grace(world, capsys):
    repo, w, t = world
    w["runs"] = []
    rc, out = wait(capsys, repo, "--tag", "v0.1.0")
    assert rc == 1 and out[0].startswith("NO RUN:") and t["now"] - 100 >= 120


def test_a_tag_run_still_going_times_out_with_2(world, capsys):
    repo, w, _ = world
    w["runs"] = [{"databaseId": 5, "status": "in_progress", "conclusion": ""}]
    rc, out = wait(capsys, repo, "--tag", "v0.1.0", "--timeout", "60")
    assert rc == 2 and out[0].startswith("TIMEOUT:")
