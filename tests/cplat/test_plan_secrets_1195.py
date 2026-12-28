"""#1195 (journey 32): planner prose ("`PGPASSWORD` from the Secret `<name>`") failed the plan PR's detect-secrets check in CI.
`plan.py validate` (`devbox run plan-check`, which the planner and `/system:plan` run before the push) now runs the repo's own
detect-secrets hook on each plan and its spec's files and names each flagged line with the fix.

Seam: a fake `detect-secrets-hook` on PATH that answers in the hook's own words; the real hook is used when installed."""
import os
import shutil
import stat
import subprocess
import sys

import pytest

from test_plan import PLAN, SCRIPT
from waiting import with_prelude

FLAGGED = "gives `api` the variables `PGUSER`, `PGPASSWORD` from the Secret `shop-postgres-app`; that carries AC-001.1."   # pragma: allowlist secret
FAKE_HOOK = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["HOOK_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if "--baseline" in args:
    open(args[args.index("--baseline") + 1], "w").write("rewritten")
hits = []
for f in [a for a in args if a.endswith(".md")]:
    for n, line in enumerate(open(f).read().splitlines(), 1):
        if "Secret `" in line and "pragma: allowlist secret" not in line:
            hits.append(f"Secret Type: Secret Keyword\\nLocation:    {f}:{n}\\n")
if hits:
    print("ERROR: Potential secrets about to be committed to git repo!\\n\\n" + "\\n".join(hits))
    sys.exit(1)
"""


@pytest.fixture()
def repo(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts" / "plan.py")
    (tmp_path / "docs" / "plan").mkdir(parents=True)
    (tmp_path / "docs" / "plan" / "billing.md").write_text(PLAN + "\n" + FLAGGED + "\n")
    (tmp_path / ".secrets.baseline.json").write_text('{"version": "1.5.0", "results": {}}')
    return tmp_path


@pytest.fixture()
def hook(tmp_path_factory, monkeypatch):
    bin_dir = tmp_path_factory.mktemp("bin")
    exe = bin_dir / "detect-secrets-hook"
    exe.write_text(with_prelude(FAKE_HOOK))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    log = bin_dir / "calls.jsonl"
    monkeypatch.setenv("HOOK_LOG", str(log))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def validate(repo, *args):
    return subprocess.run([sys.executable, str(repo / "scripts" / "plan.py"), "validate", *args], capture_output=True, text=True,
                          cwd=repo)


def test_a_plan_line_that_trips_detect_secrets_fails_plan_check_with_the_fix(repo, hook):
    out = validate(repo)
    assert out.returncode == 1
    line = len((PLAN + "\n").splitlines()) + 1
    err = next(ln for ln in out.stderr.splitlines() if "detect-secrets" in ln)
    assert err.startswith(f"ERROR: docs/plan/billing.md:{line}: reads as a secret to detect-secrets (Secret Keyword)")
    assert "reword the line" in err and "<!-- pragma: allowlist secret -->" in err


def test_a_marked_or_reworded_line_passes_and_the_baseline_is_not_rewritten(repo, hook):
    plan = repo / "docs" / "plan" / "billing.md"
    plan.write_text(PLAN + "\n" + FLAGGED + " <!-- pragma: allowlist secret -->\n")
    out = validate(repo)
    assert out.returncode == 0, out.stderr
    assert (repo / ".secrets.baseline.json").read_text() == '{"version": "1.5.0", "results": {}}'
    calls = [ln for ln in hook.read_text().splitlines() if ln]
    assert len(calls) == 1 and "docs/plan/billing.md" in calls[0] and "--baseline" in calls[0]
    assert "detect_secrets.filters.gibberish.should_exclude_secret" in calls[0]


def test_the_files_of_the_plans_spec_are_scanned_too(repo, hook):
    spec = repo / "docs" / "specs" / "012-billing"
    spec.mkdir(parents=True)
    (spec / "spec.md").write_text("# spec\n\nthe Secret `x` exists\n")
    (repo / "docs" / "plan" / "billing.md").write_text(PLAN.replace("status: draft", "spec: 012-billing\nstatus: draft"))
    validate(repo)
    assert "docs/specs/012-billing/spec.md" in hook.read_text()


def test_without_the_hook_on_path_the_scan_is_named_as_skipped(repo, monkeypatch):
    monkeypatch.setenv("PATH", os.path.dirname(sys.executable))
    out = validate(repo)
    assert "note: detect-secrets-hook is not on PATH: the plan was not scanned for secrets" in out.stdout


@pytest.mark.skipif(shutil.which("detect-secrets-hook") is None, reason="detect-secrets is not installed")
def test_the_real_hook_flags_the_journey_32_line(repo):   # pragma: no cover  (runs where detect-secrets is installed)
    shutil.copy(SCRIPT.parents[1] / ".secrets.baseline.json", repo / ".secrets.baseline.json")
    out = validate(repo)
    assert out.returncode == 1 and "reads as a secret to detect-secrets (Secret Keyword)" in out.stderr
