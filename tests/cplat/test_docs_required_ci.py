"""Unit tests of the docs rule's CI entry points (spec 289, t2): scripts/check-docs-required.py, scripts/check-pr-local.py,
the `docs` rule of `cplat platform pr-check` and the structure of the `docs-required` job in ci.yml."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import core
import house_rules

ROOT = core.PLATFORM_ROOT
CI_SCRIPT = ROOT / "scripts" / "check-docs-required.py"
LOCAL_SCRIPT = ROOT / "scripts" / "check-pr-local.py"
SYNC = "export const pages = [\n  { src: 'docs/guide.md' },\n]\n"
FEAT = "feat(cplat): a change"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True, check=True).stdout.strip()


def make_repo(path: Path, sync: bool = True) -> Path:
    r = path / "repo"
    (r / "site/scripts").mkdir(parents=True)
    (r / "docs").mkdir()
    (r / "README.md").write_text("# Readme\n")
    (r / "docs/guide.md").write_text("# Guide\n")
    if sync:
        (r / "site/scripts/sync-docs.mjs").write_text(SYNC)
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "t")
    git(r, "config", "user.email", "t@t")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "base")
    git(r, "checkout", "-q", "-b", "feature/x")
    return r


def commit(repo: Path, rel: str) -> None:
    f = repo / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("changed\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"change {rel}")


def run_ci(repo: Path, title: str, body: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PR_TITLE": title, "PR_BODY": body, "BASE_SHA": git(repo, "rev-parse", "main"), "HEAD_SHA": git(repo, "rev-parse", "HEAD")}
    return subprocess.run([sys.executable, str(CI_SCRIPT)], cwd=repo, env=env, capture_output=True, text=True, timeout=120)


def test_the_ci_script_prints_the_config_error_when_the_reader_page_list_is_missing(tmp_path):
    r = make_repo(tmp_path, sync=False)
    commit(r, "docs/guide.md")
    p = run_ci(r, FEAT, "")
    assert p.returncode == 1
    assert p.stdout.strip() == ("ERROR: docs: the reader-page list site/scripts/sync-docs.mjs is missing, "
                                "so the docs rule cannot run")


def test_the_ci_script_is_ok_for_a_reader_page_and_for_a_docs_line(tmp_path):
    r = make_repo(tmp_path)
    commit(r, "scripts/x.py")
    commit(r, "docs/guide.md")
    p = run_ci(r, FEAT, "")
    assert (p.returncode, p.stdout.strip()) == (0, "OK: docs rule satisfied")
    r2 = make_repo(tmp_path / "two")
    commit(r2, "scripts/x.py")
    assert run_ci(r2, FEAT, "Docs: none, internal only").returncode == 0


def test_the_ci_line_equals_the_pr_check_line_for_the_same_diff(tmp_path):
    r = make_repo(tmp_path)
    commit(r, "scripts/x.py")
    p = run_ci(r, FEAT, "")
    _, problems = house_rules.check(r, title=FEAT, body="", labels=[], base="main", fix=False, rules=("docs",))
    assert p.returncode == 1 and problems == [p.stdout.strip().removeprefix("ERROR: ")]
    assert problems[0].startswith("docs: ")


def test_the_docs_rule_is_named_in_pr_check_rules_but_not_in_the_pr_open_rules():
    assert house_rules.RULES.index("docs") == house_rules.RULES.index("spec-required") + 1
    assert "docs" not in house_rules.PR_OPEN_RULES


def test_the_local_check_prints_the_docs_line(tmp_path):
    r = make_repo(tmp_path)
    commit(r, "scripts/x.py")
    git(r, "update-ref", "refs/remotes/origin/main", "main")
    env = {**os.environ, "PR_TITLE": FEAT, "PR_BODY": ""}
    p = subprocess.run([sys.executable, str(LOCAL_SCRIPT)], cwd=r, env=env, capture_output=True, text=True, timeout=120)
    assert p.returncode == 1 and "ERROR: docs: this feat PR changes 1 platform file(s) (scripts/x.py)" in p.stdout
    env["PR_BODY"] = "Docs: none, internal only"
    p = subprocess.run([sys.executable, str(LOCAL_SCRIPT)], cwd=r, env=env, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0 and "docs: OK: docs rule satisfied" in p.stdout


def test_the_local_check_skips_the_docs_rule_without_a_pull_request(tmp_path):
    r = make_repo(tmp_path)
    env = {k: v for k, v in os.environ.items() if k not in ("PR_TITLE", "PR_BODY")}
    env["PATH"] = str(tmp_path)   # no gh: no pull request
    p = subprocess.run([sys.executable, str(LOCAL_SCRIPT)], cwd=r, env=env, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0 and "docs: skipped (no pull request yet)" in p.stdout


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())


def test_the_workflow_job_is_wired(workflow):
    jobs = workflow["jobs"]
    job = jobs["docs-required"]
    assert job["if"] == "github.event_name == 'pull_request'"
    assert "github.event.action" not in yaml.safe_dump(job)
    assert "docs-required" in jobs["ci-success"]["needs"]
    own = [s["env"]["OWN_JOBS"] for s in jobs["ci-success"]["steps"] if "OWN_JOBS" in s.get("env", {})]
    assert own == ["spec-required,pr-title,docs-required,ci-success"]
