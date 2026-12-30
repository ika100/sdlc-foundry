"""Spec 255 acceptance tests: `scripts/image-reuse.sh record` (the PR) and `decide` (main).

Seams: the real script run with bash against a fake `gh` (answers from JSON fixtures by URL) and a fake `docker` (`buildx imagetools
inspect`) on PATH, in a git repo for `record`. Outputs and the job summary are read as the runner would.
"""
from __future__ import annotations

import importlib.util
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
SCRIPT = TEMPLATES / "service-python" / "scripts" / "image-reuse.sh"

REPO = "acme/shop-api"
SHA = "c" * 40
HEAD = "d" * 40
OLD_HEAD = "9" * 40
TREE = "4f1c9a" + "0" * 34
OTHER_TREE = "9e8d7c" + "1" * 34
DIGESTS = {"amd64": "sha256:" + "a" * 64, "arm64": "sha256:" + "b" * 64}
MATRIX = json.dumps([{"arch": "amd64", "runner": "ubuntu-latest"}, {"arch": "arm64", "runner": "ubuntu-24.04-arm"}])

FAKE_GH = f"""#!{sys.executable}
import json, os, subprocess, sys
fix = os.environ["FIX"]
args = sys.argv[1:]
with open(fix + "/calls", "a") as f:
    f.write(" ".join(args) + "\\n")
if os.path.exists(fix + "/gh-fail"):
    sys.stderr.write("gh: connection reset by peer\\n")
    sys.exit(1)


def load(name):
    p = fix + "/" + name + ".json"
    if not os.path.exists(p):
        sys.stderr.write("gh: HTTP 404: Not Found (" + name + ")\\n")
        sys.exit(1)
    return open(p).read()


jq = None
for i, a in enumerate(args):
    if a in ("--jq", "-q"):
        jq = args[i + 1]


def out(text):
    if jq:
        r = subprocess.run(["jq", "-r", jq], input=text, capture_output=True, text=True)
        sys.stderr.write(r.stderr)
        sys.stdout.write(r.stdout)
        sys.exit(r.returncode)
    sys.stdout.write(text)
    sys.exit(0)


if args[0] == "attestation":
    if os.path.exists(fix + "/attest-none"):
        sys.stderr.write("Error: no attestations found for subject\\n")
        sys.exit(1)
    if os.path.exists(fix + "/attest-fail"):
        sys.stderr.write("verification failed\\n")
        sys.exit(1)
    sys.exit(0)
if args[0] == "run" and args[1] == "download":
    text = load("record")
    d = "."
    for i, a in enumerate(args):
        if a in ("-D", "--dir"):
            d = args[i + 1]
    open(d + "/image-record.json", "w").write(text)
    sys.exit(0)
url = next((a for a in args if a.startswith("repos/")), "")
if "/git/commits/" in url:
    out(load("commit"))
if "/commits/" in url and url.split("?")[0].endswith("/pulls"):
    out(load("pulls"))
if "/pulls/" in url and "/files" in url:
    out(load("files"))
if "/pulls/" in url:
    out(json.dumps(json.loads(load("pulls"))[0]))
if "/actions/runs/" in url and "/jobs" in url:
    out(load("jobs"))
if "/actions/workflows/" in url:
    query = dict(kv.split("=", 1) for kv in url.split("?", 1)[1].split("&")) if "?" in url else dict()
    doc = json.loads(load("runs"))
    doc["workflow_runs"] = [r for r in doc["workflow_runs"]
                            if all(r.get(k) == query[k] for k in ("head_sha", "event") if k in query)]
    out(json.dumps(doc))
sys.stderr.write("gh: unexpected call " + " ".join(args) + "\\n")
sys.exit(1)
"""

FAKE_DOCKER = """#!/bin/sh
echo "$@" >> "$FIX/docker-calls"
if [ -f "$FIX/docker-fail" ] && grep -q -F -f "$FIX/docker-fail" <<EOF
$*
EOF
then
  echo "ERROR: not found" >&2
  exit 1
fi
exit 0
"""


def job(name: str, conclusion: str = "success") -> dict:
    return {"name": name, "conclusion": conclusion, "html_url": f"https://github.example/{REPO}/actions/runs/123/job/{abs(hash(name)) % 10**6}"}


def good_jobs() -> list[dict]:
    return [job("changes (code or docs only)"), job("quality (ruff + mypy)"), job("test (pytest + coverage)"),
            job("security (pip-audit + detect-secrets + bandit)"), job("ci-extra"), job("docker (amd64)"), job("docker (arm64)"),
            job("docker (publish multi-arch manifest)", "skipped"), job("pr-title (conventional commits)")]


def pr(**kw) -> dict:
    base = {"number": 12, "merged_at": "2026-12-14T10:00:00Z", "merge_commit_sha": SHA, "base": {"ref": "main"},
            "head": {"sha": HEAD, "repo": {"full_name": REPO}}, "changed_files": 2}
    base.update(kw)
    return base


def rn(rid: int, conclusion: str, pr: int | None = 12, head: str = HEAD, event: str = "pull_request") -> dict:
    prs = [] if pr is None else [{"number": pr}]
    return {"id": rid, "conclusion": conclusion, "pull_requests": prs, "head_sha": head, "event": event}


def world(tmp_path: Path, **over) -> Path:
    fix = tmp_path / "fix"
    bin_ = tmp_path / "bin"
    fix.mkdir()
    bin_.mkdir()
    ok = {"pulls": [pr()], "files": [{"filename": "src/app.py"}, {"filename": "README.md"}],
          # the ci runs of the repository: only 123 is the highest successful pull_request run of PR 12 on its last head
          "runs": {"workflow_runs": [rn(100, "failure"), rn(119, "success"), rn(123, "success"),
                                     rn(130, "success", event="push"),                  # a push run is not the PR's
                                     rn(150, "success", pr=99),                         # another PR's run
                                     rn(200, "success", head=OLD_HEAD)]},               # a success on an older head of PR 12

          "jobs": {"jobs": good_jobs()},
          "record": {"schema": 1, "repository": REPO, "pr": 12, "run_id": 123, "run_attempt": 1, "commit": HEAD, "tree": TREE,
                     "images": DIGESTS},
          "commit": {"tree": {"sha": TREE}}}
    ok.update(over)
    for name, doc in ok.items():
        if doc is not None:
            (fix / f"{name}.json").write_text(doc if isinstance(doc, str) else json.dumps(doc))
    for name, text in (("gh", FAKE_GH), ("docker", FAKE_DOCKER)):
        (bin_ / name).write_text(with_prelude(text))
        (bin_ / name).chmod((bin_ / name).stat().st_mode | stat.S_IEXEC)
    return fix


class Outputs(dict):
    """The step outputs; a missing one reads as None, so a missing script fails the assertion, not the lookup."""

    def __missing__(self, key):
        return None


def decide(tmp_path: Path, *, attest: str = "true", flags: dict[str, str] | None = None, **over):
    fix = world(tmp_path, **over)
    for name, text in (flags or {}).items():
        (fix / name).write_text(text)
    out, summary = tmp_path / "output", tmp_path / "summary"
    out.write_text("")
    summary.write_text("")
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "FIX": str(fix), "GH_TOKEN": "t",
           "GITHUB_REPOSITORY": REPO, "GITHUB_SHA": SHA, "GITHUB_SERVER_URL": "https://github.example",
           "IMAGE": f"ghcr.io/{REPO}", "MATRIX": MATRIX, "ATTEST": attest, "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary)}
    r = subprocess.run(["bash", str(SCRIPT), "decide"], env=env, capture_output=True, text=True, timeout=60)
    outputs = Outputs(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    calls = (fix / "calls").read_text().splitlines() if (fix / "calls").exists() else []
    return r, outputs, summary.read_text(), calls


# ---------------- AC-255.3: the decision ----------------

def test_the_trees_match_and_every_check_passes_so_main_reuses_ac_255_3(tmp_path):  # AC-255.3
    r, out, summary, calls = decide(tmp_path)
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "true" and out["pr"] == "12" and out["run"] == "123"          # the highest successful run of PR 12
    assert out["run_url"] == f"https://github.example/{REPO}/actions/runs/123"
    assert out["tree"] == TREE
    assert json.loads(out["digests"]) == DIGESTS
    assert json.loads(out["archs"]) == ["amd64", "arm64"]
    assert summary.splitlines()[0] == "reuse: PR #12 run 123 on tree 4f1c9a000000…"
    assert any("commits/" + SHA + "/pulls" in c for c in calls)
    runs_call = next(c for c in calls if "/actions/workflows/ci.yml/runs" in c)           # the PR's last head, pull_request runs only
    assert f"head_sha={HEAD}" in runs_call and "event=pull_request" in runs_call
    assert any("/actions/runs/123/jobs" in c for c in calls) and not any("/actions/runs/200/" in c for c in calls)


@pytest.mark.parametrize("over, first, later", [
    # check 4 (workflow file) before check 8 (tree) and check 6 (a failed job)
    ({"files": [{"filename": ".github/workflows/ci.yml"}, {"filename": "x"}], "commit": {"tree": {"sha": OTHER_TREE}},
      "jobs": {"jobs": [job("quality (ruff + mypy)", "failure")]}}, "PR #12 changes .github/workflows/ci.yml", "built tree"),
    # check 6 (a failed job) before check 8 (tree) and check 9 (a missing architecture)
    ({"jobs": {"jobs": [job("quality (ruff + mypy)", "failure") if j["name"].startswith("quality") else j for j in good_jobs()]},
      "commit": {"tree": {"sha": OTHER_TREE}},
      "record": {"schema": 1, "repository": REPO, "pr": 12, "run_id": 123, "tree": TREE, "images": {"amd64": DIGESTS["amd64"]}}},
     "PR run 123: quality (ruff + mypy) concluded failure", "built tree"),
    # check 8 (tree) before check 9 (a missing architecture)
    ({"commit": {"tree": {"sha": OTHER_TREE}},
      "record": {"schema": 1, "repository": REPO, "pr": 12, "run_id": 123, "tree": TREE, "images": {"amd64": DIGESTS["amd64"]}}},
     "built tree", "built no arm64 image"),
    # check 2 (a fork) before check 4 (a workflow file)
    ({"pulls": [pr(head={"sha": HEAD, "repo": {"full_name": "fork/shop-api"}})],
      "files": [{"filename": ".github/workflows/ci.yml"}, {"filename": "x"}]}, "comes from a fork", "changes .github"),
])
def test_the_first_failed_check_in_the_contract_order_names_the_reason_ac_255_3(tmp_path, over, first, later):  # AC-255.3
    r, out, summary, _ = decide(tmp_path, **over)
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "false"
    assert first in summary.splitlines()[0] and later not in summary.splitlines()[0]


@pytest.mark.parametrize("over, reason", [
    ({"pulls": []}, f"no pull request was merged as {SHA[:7]}"),
    ({"pulls": [pr(merged_at=None)]}, f"no pull request was merged as {SHA[:7]}"),
    ({"pulls": [pr(merge_commit_sha="e" * 40)]}, f"no pull request was merged as {SHA[:7]}"),
    ({"pulls": [pr(base={"ref": "release"})]}, f"no pull request was merged as {SHA[:7]}"),
    ({"pulls": [pr(head={"sha": HEAD, "repo": {"full_name": "fork/shop-api"}})]}, "PR #12 comes from a fork"),
    ({"pulls": [pr(changed_files=5)]}, "PR #12 lists 2 of 5 changed files"),
    ({"files": [{"filename": "src/app.py"}, {"filename": ".github/workflows/ci.yml"}]}, "PR #12 changes .github/workflows/ci.yml"),
    ({"files": [{"filename": "src/app.py"}, {"filename": "svc/Dockerfile.prod"}]}, "PR #12 changes svc/Dockerfile.prod"),
    ({"files": [{"filename": "Dockerfile"}, {"filename": "x"}]}, "PR #12 changes Dockerfile"),
    ({"files": [{"filename": "src/app.py"}, {"filename": ".trivyignore.yaml"}]}, "PR #12 changes .trivyignore.yaml"),
    ({"files": [{"filename": "src/app.py"}, {"filename": "ok.txt", "previous_filename": ".github/workflows/ci.yml"}]},
     "PR #12 changes .github/workflows/ci.yml"),
    ({"runs": {"workflow_runs": [rn(100, "failure")]}}, f"PR #12 has no successful ci run on its head {HEAD[:7]}"),
    ({"runs": {"workflow_runs": [rn(150, "success", pr=99)]}}, f"PR #12 has no successful ci run on its head {HEAD[:7]}"),
    ({"runs": {"workflow_runs": [rn(200, "success", head=OLD_HEAD)]}}, f"PR #12 has no successful ci run on its head {HEAD[:7]}"),
    ({"runs": {"workflow_runs": [rn(130, "success", event="push")]}}, f"PR #12 has no successful ci run on its head {HEAD[:7]}"),
    ({"jobs": {"jobs": [j for j in good_jobs() if not j["name"].startswith("quality")]}}, "PR run 123: no quality job"),
    ({"jobs": {"jobs": [j for j in good_jobs() if j["name"] != "ci-extra"]}}, "PR run 123: no ci-extra job"),
    ({"jobs": {"jobs": [j for j in good_jobs() if not j["name"].startswith("docker (a")]}}, "PR run 123: no docker job"),
    ({"jobs": {"jobs": [job("quality (ruff + mypy)", "failure") if j["name"].startswith("quality") else j for j in good_jobs()]}},
     "PR run 123: quality (ruff + mypy) concluded failure"),
    ({"jobs": {"jobs": [job("docker (arm64)", "cancelled") if j["name"] == "docker (arm64)" else j for j in good_jobs()]}},
     "PR run 123: docker (arm64) concluded cancelled"),
    ({"jobs": {"jobs": [job("test (pytest + coverage)", "skipped") if j["name"].startswith("test") else j for j in good_jobs()]}},
     "PR run 123: test (pytest + coverage) concluded skipped"),
    ({"record": None}, "PR run 123 has no image-record"),
    ({"record": {"schema": 1, "repository": REPO, "pr": 99, "run_id": 123, "tree": TREE, "images": DIGESTS}}, "image-record pr is 99"),
    ({"record": {"schema": 2, "repository": REPO, "pr": 12, "run_id": 123, "tree": TREE, "images": DIGESTS}}, "image-record schema is 2"),
    ({"record": {"schema": 1, "repository": REPO, "pr": 12, "run_id": 7, "tree": TREE, "images": DIGESTS}}, "image-record run_id is 7"),
    ({"record": {"schema": 1, "repository": "x/y", "pr": 12, "run_id": 123, "tree": TREE, "images": DIGESTS}},
     "image-record repository is x/y"),
    ({"commit": {"tree": {"sha": OTHER_TREE}}}, f"PR run 123 built tree {TREE[:12]}, main's commit has tree {OTHER_TREE[:12]}"),
    ({"record": {"schema": 1, "repository": REPO, "pr": 12, "run_id": 123, "tree": TREE, "images": {"amd64": DIGESTS["amd64"]}}},
     "PR run 123 built no arm64 image"),
    ({"record": {"schema": 1, "repository": REPO, "pr": 12, "run_id": 123, "tree": TREE,
                 "images": {"amd64": DIGESTS["amd64"], "arm64": "sha256:xyz; rm -rf /"}}}, "PR run 123 built no arm64 image"),
])
def test_the_first_failed_condition_makes_a_full_run_and_is_named_ac_255_3(tmp_path, over, reason):  # AC-255.3
    r, out, summary, _ = decide(tmp_path, **over)
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "false" and reason in out["reason"]
    assert summary.splitlines()[0].startswith("full run: ") and reason in summary.splitlines()[0]
    assert "pr" not in out and "digests" not in out                                    # nothing but the decision on a full run


def test_a_merged_prs_run_with_empty_pull_requests_is_still_found_ac_255_12(tmp_path):  # AC-255.12
    # GitHub empties pull_requests of a run once its PR is merged; the head sha and the event find the run
    r, out, _summary, _calls = decide(tmp_path, runs={"workflow_runs": [rn(123, "success", pr=None)]})
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "true" and out["run"] == "123"


def test_a_digest_without_any_attestation_reuses_on_the_match_with_one_notice_ac_255_12(tmp_path):  # AC-255.12
    # a private repository on a plan without attestations: `gh attestation verify` finds none for the recorded digests
    r, out, _summary, calls = decide(tmp_path, attest="true", flags={"attest-none": "1"})
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "true" and out["run"] == "123"
    assert len([c for c in calls if c.startswith("attestation verify")]) == 2         # both digests were asked
    notices = [ln for ln in r.stdout.splitlines() if ln.startswith("::notice::")]
    assert len(notices) == 1 and "reused unattested" in notices[0]


def test_a_verified_attestation_prints_no_unattested_notice_ac_255_12(tmp_path):  # AC-255.12
    r, out, _summary, _calls = decide(tmp_path, attest="true")
    assert out["reuse"] == "true" and "reused unattested" not in r.stdout


def test_the_reason_of_a_full_run_is_in_the_job_log_ac_255_12(tmp_path):  # AC-255.12
    r, out, _summary, _calls = decide(tmp_path, runs={"workflow_runs": [rn(100, "failure")]})
    assert out["reuse"] == "false"
    assert f"image-reuse: full run: {out['reason']}" in r.stdout


def test_a_digest_that_does_not_resolve_in_ghcr_is_a_full_run_ac_255_3(tmp_path):  # AC-255.3
    r, out, summary, _ = decide(tmp_path, flags={"docker-fail": DIGESTS["arm64"] + "\n"})
    assert r.returncode == 0 and out["reuse"] == "false"
    assert f"ghcr.io/{REPO}@{DIGESTS['arm64']} does not resolve in GHCR" in summary.splitlines()[0]


def test_the_digests_are_inspected_by_image_and_digest_ac_255_3(tmp_path):  # AC-255.3
    r, out, _, _ = decide(tmp_path)
    assert out["reuse"] == "true"
    calls = (tmp_path / "fix" / "docker-calls").read_text()
    for d in DIGESTS.values():
        assert f"ghcr.io/{REPO}@{d}" in calls and "imagetools inspect" in calls


# ---------------- a failed lookup never fails the run (part of the decision, AC-255.3) ----------------

@pytest.mark.parametrize("flags, over, expect", [
    ({"gh-fail": "1"}, {}, "full run: lookup failed: "),
    ({}, {"pulls": "not json at all"}, "full run: lookup failed: "),
    ({}, {"commit": None}, "full run: lookup failed: "),
    ({}, {"jobs": None}, "full run: lookup failed: "),
    ({}, {"runs": "<html>502</html>"}, "full run: lookup failed: "),
])
def test_a_failed_lookup_is_a_full_run_not_a_failure_ac_255_3(tmp_path, flags, over, expect):  # AC-255.3
    r, out, summary, _ = decide(tmp_path, flags=flags, **over)
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "false" and out["reason"].startswith("lookup failed: ")
    assert summary.splitlines()[0].startswith(expect)


def test_a_missing_tool_is_a_full_run_too_ac_255_3(tmp_path):  # AC-255.3
    fix = world(tmp_path)
    (tmp_path / "bin" / "gh").unlink()
    out, summary = tmp_path / "output", tmp_path / "summary"
    out.write_text("")
    summary.write_text("")
    env = {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "FIX": str(fix), "GH_TOKEN": "t", "GITHUB_REPOSITORY": REPO, "GITHUB_SHA": SHA,
           "GITHUB_SERVER_URL": "https://github.example", "IMAGE": f"ghcr.io/{REPO}", "MATRIX": MATRIX, "ATTEST": "false",
           "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary),
           # #1812: /usr/bin may hold a real `gh` (a CI runner does); with no HOME or XDG_STATE_HOME it keeps its state
           # (`.local/state/gh/device-id`) below the working directory, which was the checkout
           "HOME": str(tmp_path / "home"), "XDG_STATE_HOME": str(tmp_path / "state"), "GH_CONFIG_DIR": str(tmp_path / "gh-config")}
    r = subprocess.run(["bash", str(SCRIPT), "decide"], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "reuse=false" in out.read_text() and summary.read_text().startswith("full run: ")


def slow_decide(tmp_path: Path, delay: int, deadline: str | None):
    """Run decide with a gh whose first call takes `delay` s; returns (result, outputs, summary, elapsed seconds)."""
    import time

    fix = world(tmp_path)
    real = tmp_path / "bin" / "gh"
    real.rename(tmp_path / "bin" / "gh-real")
    real.write_text(with_prelude(f'#!/bin/sh\nif [ ! -f "$FIX/slept" ]; then touch "$FIX/slept"; sleep {delay}; fi\nexec "$(dirname "$0")/gh-real" "$@"\n'))
    real.chmod(real.stat().st_mode | stat.S_IEXEC)
    out, summary = tmp_path / "output", tmp_path / "summary"
    out.write_text("")
    summary.write_text("")
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "FIX": str(fix), "GH_TOKEN": "t",
           "GITHUB_REPOSITORY": REPO, "GITHUB_SHA": SHA, "GITHUB_SERVER_URL": "https://github.example",
           "IMAGE": f"ghcr.io/{REPO}", "MATRIX": MATRIX, "ATTEST": "true", "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary)}
    env.pop("IMAGE_REUSE_DEADLINE_SECONDS", None)
    if deadline is not None:
        env["IMAGE_REUSE_DEADLINE_SECONDS"] = deadline
    start = time.monotonic()
    r = subprocess.run(["bash", str(SCRIPT), "decide"], env=env, capture_output=True, text=True, timeout=90)
    elapsed = time.monotonic() - start
    outputs = Outputs(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return r, outputs, summary.read_text(), elapsed


def test_a_decision_past_its_deadline_is_a_full_run_returned_in_time_ac_255_3(tmp_path):  # AC-255.3
    r, out, summary, elapsed = slow_decide(tmp_path, delay=20, deadline="2")
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "false"
    assert out["reason"] == "the reuse decision took over 2 s"
    assert summary.splitlines()[0].startswith("full run: the reuse decision took over 2 s")
    assert "image-reuse: full run: the reuse decision took over 2 s" in r.stdout
    assert elapsed < 15, f"decide returned after {elapsed:.1f} s, long after its 2 s deadline"


def test_the_default_deadline_is_30_s_for_a_lookup_that_takes_longer_ac_255_3(tmp_path):  # AC-255.3
    # no IMAGE_REUSE_DEADLINE_SECONDS: a first job `reuse` decides in under 30 s, so a 45 s lookup must be cut at 30 s
    r, out, summary, elapsed = slow_decide(tmp_path, delay=45, deadline=None)
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "false"
    assert out["reason"] == "the reuse decision took over 30 s"
    assert summary.splitlines()[0].startswith("full run: the reuse decision took over 30 s")
    assert elapsed < 40, f"decide returned after {elapsed:.1f} s, past the 30 s default deadline"


@pytest.mark.parametrize("deadline", [None, "0", "-5", "abc", "2.5", ""])
def test_the_deadline_defaults_to_30_s_and_a_bad_value_falls_back_to_it_ac_255_3(tmp_path, deadline):  # AC-255.3
    # a 4 s lookup is within 30 s: had the bad value meant "no time" (0, empty) or a short limit, decide would have given up
    r, out, _summary, elapsed = slow_decide(tmp_path, delay=4, deadline=deadline)
    assert r.returncode == 0, r.stderr
    assert out["reuse"] == "true", out
    assert elapsed >= 4


def test_a_decision_within_the_deadline_is_not_cut_short_ac_255_3(tmp_path):  # AC-255.3
    r, out, _summary, _elapsed = slow_decide(tmp_path, delay=1, deadline="20")
    assert r.returncode == 0 and out["reuse"] == "true"


# ---------------- AC-255.6: the evidence of each reused gate ----------------

def test_the_summary_links_the_pr_run_job_behind_each_gate_ac_255_6(tmp_path):  # AC-255.6
    _, out, summary, _ = decide(tmp_path)
    assert out["reuse"] == "true"
    assert "| gate | PR run job | conclusion |" in summary
    rows = [ln for ln in summary.splitlines() if ln.startswith("|") and "---" not in ln][1:]
    jobs = [j for j in good_jobs() if j["name"].split(" ")[0] in ("quality", "test", "security", "ci-extra", "docker")
            and not j["name"].startswith("docker (publish")]
    assert len(rows) == len(jobs) == 6
    for j in jobs:
        row = next(r for r in rows if j["name"] in r)
        assert j["html_url"] in row and "success" in row                              # the job name links to its page
    assert not any("publish multi-arch" in r for r in rows)                           # the skipped publish job is no gate


# ---------------- AC-255.9: attestations ----------------

def test_each_digest_is_verified_against_the_workflow_that_built_it_ac_255_9(tmp_path):  # AC-255.9
    _, out, summary, calls = decide(tmp_path, attest="true")
    assert out["reuse"] == "true" and "no attestation" not in summary
    verifies = [c for c in calls if c.startswith("attestation verify")]
    assert len(verifies) == 2
    for d in DIGESTS.values():
        assert any(f"oci://ghcr.io/{REPO}@{d}" in c and f"--repo {REPO}" in c
                   and f"--signer-workflow {REPO}/.github/workflows/ci.yml" in c for c in verifies)


def test_a_digest_that_does_not_verify_is_a_full_run_ac_255_9(tmp_path):  # AC-255.9
    r, out, summary, _ = decide(tmp_path, attest="true", flags={"attest-fail": "1"})
    assert r.returncode == 0 and out["reuse"] == "false"
    assert f"attestation of ghcr.io/{REPO}@{DIGESTS['amd64']} not verified" in summary.splitlines()[0]


def test_a_user_owned_private_repository_reuses_on_the_run_record_ac_255_9(tmp_path):  # AC-255.9
    _, out, summary, calls = decide(tmp_path, attest="false")
    assert out["reuse"] == "true"
    assert "no attestation: reuse rests on the run record" in summary
    assert not [c for c in calls if c.startswith("attestation")]


# ---------------- AC-255.1: record ----------------

def git(cwd: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "commit.gpgsign=false", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def pr_checkout(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "x")
    return repo


def record(repo: Path, digests: dict[str, list[str]] | None = None, **env_over):
    d = repo.parent / "digests"
    d.mkdir(exist_ok=True)
    for sub, names in (digests if digests is not None else {"digests-amd64": ["a" * 64], "digests-arm64": ["b" * 64]}).items():
        (d / sub).mkdir(exist_ok=True)
        for n in names:
            (d / sub / n).write_text("")
    env = {**os.environ, "GITHUB_REPOSITORY": REPO, "GITHUB_SHA": HEAD, "GITHUB_RUN_ID": "123456789", "GITHUB_RUN_ATTEMPT": "1",
           "PR_NUMBER": "12", "DIGESTS_DIR": str(d)}
    for k, v in env_over.items():
        env.pop(k, None) if v is None else env.__setitem__(k, v)
    return subprocess.run(["bash", str(SCRIPT), "record"], cwd=repo, env=env, capture_output=True, text=True, timeout=60)


def test_record_writes_the_digests_commit_tree_pr_and_run_ac_255_1(pr_checkout):  # AC-255.1
    r = record(pr_checkout)
    assert r.returncode == 0, r.stderr
    doc = json.loads((pr_checkout / "image-record.json").read_text())
    assert doc == {"schema": 1, "repository": REPO, "pr": 12, "run_id": 123456789, "run_attempt": 1, "commit": HEAD,
                   "tree": git(pr_checkout, "rev-parse", "HEAD^{tree}"), "images": {"amd64": "sha256:" + "a" * 64, "arm64": "sha256:" + "b" * 64}}


def test_record_of_one_architecture_lists_one_image_ac_255_1(pr_checkout):  # AC-255.1
    r = record(pr_checkout, {"digests-amd64": ["c" * 64]})
    assert r.returncode == 0, r.stderr
    assert json.loads((pr_checkout / "image-record.json").read_text())["images"] == {"amd64": "sha256:" + "c" * 64}


@pytest.mark.parametrize("digests, env_over", [
    ({}, {}),                                                          # no digest artifact at all
    ({"digests-amd64": []}, {}),                                       # an empty subdirectory
    ({"digests-amd64": ["a" * 64, "b" * 64]}, {}),                     # two files
    ({"digests-amd64": ["not-a-digest"]}, {}),
    ({"digests-amd64": ["A" * 64]}, {}),                               # upper case is no digest
    ({"digests-amd64": ["a" * 63]}, {}),
    (None, {"PR_NUMBER": None}),
    (None, {"GITHUB_RUN_ID": None}),
    (None, {"GITHUB_SHA": None}),
    (None, {"DIGESTS_DIR": "/nonexistent/digests"}),
])
def test_record_refuses_a_bad_input_with_one_line_ac_255_1(pr_checkout, digests, env_over):  # AC-255.1
    r = record(pr_checkout, digests, **env_over)
    assert r.returncode == 1
    assert len(r.stderr.strip().splitlines()) == 1
    assert not (pr_checkout / "image-record.json").exists()


# ---------------- AC-255.1 / AC-255.3: one script, six byte-identical copies, no Jinja tokens ----------------

def test_the_script_is_in_every_image_template_without_jinja_tokens_ac_255_3():  # AC-255.3
    assert SCRIPT.is_file()
    src = SCRIPT.read_bytes()
    assert src.startswith(b"#!") and b"decide" in src and b"record" in src
    for token in (b"{{", b"{%", b"{#"):
        assert token not in src
    for t in IMAGE:
        assert (TEMPLATES / t / "scripts" / "image-reuse.sh").read_bytes() == src, t


def test_the_copy_sync_keeps_the_five_copies_ac_255_3():  # AC-255.3
    spec = importlib.util.spec_from_file_location("sync_template_copies", ROOT / "scripts" / "sync-template-copies.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pairs = {(s, d) for s, d in mod.COPIES}
    for t in ("service-go", "service-java", "service-typescript", "service-dotnet", "web-nextjs"):
        assert (SCRIPT, TEMPLATES / t / "scripts" / "image-reuse.sh") in pairs, t
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "sync-template-copies.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
