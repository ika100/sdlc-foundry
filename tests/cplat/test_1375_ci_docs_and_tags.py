"""#1375: a docs-only pull request skips the code jobs of a generated repo's CI, and a release tag runs no gate again.

Seams: each template's `ci.yml` read as YAML with the Copier escapes undone (`shapes.workflow`), and the two scripts the
change adds run for real with bash: the `changes` job's diff in a git repo with an `origin/main`, and the `main-ci` job's
check of main's ci run with a fake `curl` that answers from the GitHub API fixtures of each case (and a `sleep` that returns).
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

import core  # noqa: F401  (puts scripts/ on sys.path)
import shapes  # noqa: E402
from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ["service-python", "service-go", "service-java", "service-typescript", "service-dotnet", "web-nextjs"]
LIBRARIES = ["library-python", "library-java", "library-typescript", "library-dotnet"]
TEMPLATES = SERVICES + LIBRARIES
CODE_JOBS = ["quality", "test", "ci-extra"]
SHA = "a" * 40


def jobs(template: str) -> dict:
    return shapes.workflow(ROOT / "templates" / template / ".github" / "workflows" / "ci.yml")["jobs"]


def needs(job: dict) -> list[str]:
    n = job.get("needs") or []
    return [n] if isinstance(n, str) else list(n)


def gate_needs(job: dict) -> list[str]:
    """The needs of a code job without `reuse` (spec 255: the reuse form adds that job; it is no gate)."""
    return [n for n in needs(job) if n != "reuse"]


def unreused(cond: str) -> str:
    """A step `if` without the reuse form's leading `env.REUSED != 'true' && ` (spec 255) and the parentheses around the rest."""
    prefix = "env.REUSED != 'true' && "
    if cond.startswith(prefix):
        cond = cond[len(prefix):]
        if cond.startswith("(") and cond.endswith(")"):
            cond = cond[1:-1]
    return cond


def release_job(template: str) -> str:
    return "release-image" if template in SERVICES else "publish"


# ---------------- structure: the changes job decides, the code jobs follow ----------------

@pytest.mark.parametrize("template", TEMPLATES)
def test_the_code_jobs_need_the_changes_job_and_skip_on_a_docs_only_change(template):
    js = jobs(template)
    assert js["changes"]["outputs"]["code"] == "${{ steps.diff.outputs.code }}"
    for name in CODE_JOBS + (["docker"] if template in SERVICES else []):
        assert gate_needs(js[name]) == ["changes"], name
        cond = js[name]["if"]
        # a failed changes job leaves the output empty: `!= 'false'` then runs the job, and !cancelled() lets it run
        assert "needs.changes.outputs.code != 'false'" in cond and "!cancelled()" in cond, name
    for name in ("pr-title",):
        assert "changes" not in needs(js[name])                     # the cheap checks always run


@pytest.mark.parametrize("template", TEMPLATES)
def test_security_always_runs_on_a_pull_request_and_scans_secrets_alone_on_docs(template):
    sec = jobs(template)["security"]
    assert gate_needs(sec) == ["changes"] and "code" not in sec["if"] and "github.ref_type != 'tag'" in sec["if"]
    steps = {str(s.get("run")): s for s in sec["steps"] if s.get("run")}
    assert unreused(steps["devbox run security"]["if"]) == "needs.changes.outputs.code != 'false'"
    assert unreused(steps["devbox run secrets-scan"]["if"]) == "needs.changes.outputs.code == 'false'"
    for run, step in steps.items():
        if run.startswith("devbox run install"):
            assert unreused(step["if"]) == "needs.changes.outputs.code != 'false'"   # docs need no dependency install


@pytest.mark.parametrize("template", TEMPLATES)
def test_pull_requests_are_not_filtered_by_paths(template):
    """Workflow-level path filters leave required checks pending; the job-level skip reports them as skipped."""
    wf = shapes.workflow(ROOT / "templates" / template / ".github" / "workflows" / "ci.yml")
    on = wf.get("on", wf.get(True))
    assert not {"paths", "paths-ignore"} & set(on["pull_request"])


# ---------------- structure: a tag publishes only after main-ci ----------------

@pytest.mark.parametrize("template", TEMPLATES)
def test_the_tag_job_needs_only_main_ci_which_runs_only_on_the_tag(template):
    js = jobs(template)
    rel = js[release_job(template)]
    assert needs(rel) == ["main-ci"]
    gate = js["main-ci"]
    assert gate["if"] == "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')" == rel["if"]
    assert gate["permissions"] == {"actions": "read"}
    assert not any(s.get("uses") for s in gate["steps"])            # no checkout, no third-party action
    for name in ("security", "docker") if template in SERVICES else ("security",):
        assert "github.ref_type != 'tag'" in js[name]["if"]        # quality, test, ci-extra skip by the tag's code=false


@pytest.mark.parametrize("template", SERVICES)
def test_main_still_runs_every_gate_before_the_image_is_tagged(template):
    js = jobs(template)
    assert sorted(needs(js["docker-publish"])) == sorted(["quality", "test", "security", "ci-extra", "docker", "reuse"])
    assert needs(js["pin-dev"]) == ["docker-publish"]


@pytest.mark.parametrize("template", LIBRARIES)
def test_the_library_templates_meet_the_publish_contract(template):
    registry = shapes.get(template)["publish"]["registry"]
    assert shapes.publish_errors(template, ROOT / "templates" / template, registry) == []


def test_a_publish_job_that_skips_main_ci_breaks_the_contract(tmp_path):
    import shutil
    tdir = tmp_path / "library-python"
    shutil.copytree(ROOT / "templates" / "library-python", tdir)
    ci = tdir / ".github" / "workflows" / "ci.yml"
    ci.write_text(ci.read_text().replace("    needs: main-ci   #", "    needs: [quality]   #"))
    errs = shapes.publish_errors("library-python", tdir, "github-release")
    assert any("must need main-ci" in e for e in errs), errs


# ---------------- behaviour: the changes script ----------------

def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def pr_repo(tmp_path):
    """A clone whose origin/main has one commit; the caller commits the PR's files on top."""
    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "main")
    _git(origin, "config", "user.email", "t@example.com")
    _git(origin, "config", "user.name", "t")
    (origin / "README.md").write_text("x\n")
    (origin / "src.py").write_text("x = 1\n")
    _git(origin, "add", "-A")
    _git(origin, "commit", "-qm", "init")
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", str(origin), str(clone))
    _git(clone, "config", "user.email", "t@example.com")
    _git(clone, "config", "user.name", "t")
    _git(clone, "checkout", "-qb", "feature")
    return clone


def run_changes(template: str, cwd: Path, event: str, ref_type: str = "branch") -> str:
    step = next(s for s in jobs(template)["changes"]["steps"] if s.get("id") == "diff")
    out = cwd / "gh-output"
    out.write_text("")
    env = {**os.environ, "GITHUB_EVENT_NAME": event, "GITHUB_REF_TYPE": ref_type, "GITHUB_BASE_REF": "main",
           "GITHUB_SHA": SHA, "GITHUB_OUTPUT": str(out)}
    subprocess.run(["bash", "-c", step["run"]], cwd=cwd, env=env, check=True, capture_output=True, text=True)
    return dict(line.split("=", 1) for line in out.read_text().split())["code"]


def _commit(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "change")


@pytest.mark.parametrize("template", ["service-python", "library-java"])
@pytest.mark.parametrize("files, code", [
    ({"docs/specs/001-x/spec.md": "spec\n", "CHANGELOG.md": "## 1.0.0\n"}, "false"),   # spec, plan, changelog PRs
    ({"docs/plan/001.md": "plan\n"}, "false"),
    ({"docs/specs/001-x/spec.md": "spec\n", "src.py": "x = 2\n"}, "true"),             # any code file runs every gate
    ({"README.md": "y\n"}, "true"),                                                    # only docs/** and CHANGELOG.md skip
    ({"pom.xml": "<project/>\n", "CHANGELOG.md": "## 1.0.0\n"}, "true"),               # a version bump is a code change
    ({"src/docs/x.md": "x\n"}, "true"),
])
def test_only_docs_and_the_changelog_count_as_docs_only(template, pr_repo, files, code):
    _commit(pr_repo, files)
    assert run_changes(template, pr_repo, "pull_request") == code


def test_main_and_dispatch_always_run_the_code_jobs_and_a_tag_never(pr_repo):
    _commit(pr_repo, {"docs/a.md": "a\n"})
    assert run_changes("service-python", pr_repo, "push") == "true"
    assert run_changes("service-python", pr_repo, "workflow_dispatch") == "true"
    assert run_changes("service-python", pr_repo, "push", ref_type="tag") == "false"


def test_a_diff_that_fails_fails_the_changes_job(tmp_path):
    """No origin/main: the job fails, its output stays empty, and the code jobs' `!= 'false'` runs them."""
    _git(tmp_path, "init", "-q", "-b", "feature")
    step = next(s for s in jobs("service-go")["changes"]["steps"] if s.get("id") == "diff")
    out = tmp_path / "gh-output"
    out.write_text("")
    env = {**os.environ, "GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF_TYPE": "branch", "GITHUB_BASE_REF": "main",
           "GITHUB_OUTPUT": str(out)}
    r = subprocess.run(["bash", "-c", step["run"]], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert r.returncode != 0 and out.read_text() == ""


# ---------------- behaviour: the main-ci script ----------------

FAKE_CURL = """#!/usr/bin/env bash
url="${@: -1}"
echo "$url" >> "$FIX/calls"
case "$url" in
  */jobs*) cat "$FIX/jobs.json" ;;
  *)
    n=$(cat "$FIX/n" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$FIX/n"
    f="$FIX/runs-$n.json"; [ -f "$f" ] || f=$(ls "$FIX"/runs-*.json | sort | tail -1)
    cat "$f" ;;
esac
"""


def _run(rid: int, status: str = "completed", conclusion: str | None = "success", sha: str = SHA, branch: str = "main",
         event: str = "push") -> dict:
    return {"id": rid, "status": status, "conclusion": conclusion, "head_sha": sha, "head_branch": branch, "event": event,
            "html_url": f"https://github.example/o/r/actions/runs/{rid}"}


def _jobs(**conclusions: str) -> dict:
    names = {"quality": "quality (ruff + mypy)", "test": "test (pytest + coverage)",
             "security": "security (pip-audit + detect-secrets + bandit)", "ci_extra": "ci-extra"}
    return {"jobs": [{"name": names[k], "conclusion": v} for k, v in conclusions.items()]}


GREEN_JOBS = _jobs(quality="success", test="success", security="success", ci_extra="success")


def run_main_ci(tmp_path: Path, template: str, runs: list[list[dict]], job_doc: dict = GREEN_JOBS):
    fix = tmp_path / "fix"
    bin_ = tmp_path / "bin"
    fix.mkdir()
    bin_.mkdir()
    for i, rs in enumerate(runs, 1):
        (fix / f"runs-{i}.json").write_text(json.dumps({"workflow_runs": rs}))
    (fix / "jobs.json").write_text(json.dumps(job_doc))
    for name, text in (("curl", FAKE_CURL), ("sleep", "#!/bin/sh\nexit 0\n")):
        (bin_ / name).write_text(with_prelude(text))
        (bin_ / name).chmod((bin_ / name).stat().st_mode | stat.S_IEXEC)
    step = jobs(template)["main-ci"]["steps"][0]
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "FIX": str(fix), "GH_TOKEN": "t", "GITHUB_SHA": SHA,
           "GITHUB_API_URL": "https://api.github.example", "GITHUB_REPOSITORY": "o/r"}
    r = subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True, text=True)
    calls = (fix / "calls").read_text().split() if (fix / "calls").exists() else []
    return r.returncode, r.stdout + r.stderr, calls


@pytest.mark.parametrize("template", ["service-python", "library-java"])
def test_a_green_main_run_with_every_gate_passed_lets_the_tag_publish(tmp_path, template):
    rc, out, calls = run_main_ci(tmp_path, template, [[_run(5, conclusion="failure"), _run(7)]])
    assert rc == 0, out
    assert "OK: main's ci run https://github.example/o/r/actions/runs/7 passed" in out     # the newest run counts
    assert calls[0] == ("https://api.github.example/repos/o/r/actions/workflows/ci.yml/runs"
                        f"?branch=main&event=push&head_sha={SHA}&per_page=50")
    assert calls[1] == "https://api.github.example/repos/o/r/actions/runs/7/jobs?per_page=100"


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "skipped"])
def test_a_main_run_that_did_not_pass_stops_the_tag(tmp_path, conclusion):
    rc, out, _ = run_main_ci(tmp_path, "library-java", [[_run(7, conclusion=conclusion)]])
    assert rc == 1 and f"concluded {conclusion}" in out and "Nothing is published" in out


@pytest.mark.parametrize("runs", [
    [],                                                       # the commit never ran on main (tagged off a branch)
    [_run(7, branch="feature")],                              # a run of another branch
    [_run(7, sha="b" * 40)],                                  # a run of another commit
    [_run(7, event="pull_request")],                          # a pull request run is not main's
])
def test_a_tag_on_a_commit_main_never_built_stops_the_tag(tmp_path, runs):
    rc, out, calls = run_main_ci(tmp_path, "service-go", [runs])
    assert rc == 1 and "no ci run on main for" in out and "Nothing is published" in out
    assert len(calls) == 6                                    # it waits a little for a run that is still being created


@pytest.mark.parametrize("job_doc, why", [
    (_jobs(quality="skipped", test="success", security="success"), "gate quality: quality (ruff + mypy): skipped"),
    (_jobs(quality="success", security="success"), "gate test: no such job"),
    (_jobs(quality="success", test="success", security="failure"), "gate security:"),
])
def test_a_green_run_without_every_gate_passed_stops_the_tag(tmp_path, job_doc, why):
    rc, out, _ = run_main_ci(tmp_path, "service-python", [[_run(7)]], job_doc)
    assert rc == 1 and why in out and "Nothing is published" in out


def test_a_main_run_still_going_is_waited_for(tmp_path):
    rc, out, calls = run_main_ci(tmp_path, "web-nextjs", [[], [_run(7, status="queued", conclusion=None)],
                                                          [_run(7, status="in_progress", conclusion=None)], [_run(7)]])
    assert rc == 0, out
    assert "is in_progress" in out and sum("workflows/ci.yml/runs" in c for c in calls) == 4


def test_a_main_run_that_never_finishes_stops_the_tag(tmp_path):
    rc, out, calls = run_main_ci(tmp_path, "service-dotnet", [[_run(7, status="in_progress", conclusion=None)]])
    assert rc == 1 and "has not finished after 45 minutes" in out and len(calls) == 90
