"""Spec 247 acceptance tests: the migration's end-to-end script (AC-247.10) and the 6.0 release material (AC-247.11).

The end-to-end script needs a cluster, so its delivery is read here (it exists, it prints its success line, its job runs it in CI) and the script itself
runs in the e2e workflow. The release tests read the changelog fragment, the new ADR, the guides and the plugin behaviour of a plain update and of the
fleet update on a 5.x gitops-app repo."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

import cplat
import fleet_pr
from changelog_support import changelog_entry
from support_247_migrate import OLD, five_x_repo, install_stubs, snapshot
from system_fixtures import ROOT, git

E2E = ROOT / "tests" / "e2e" / "migrate.sh"
ADR = ROOT / "docs" / "adr" / "162-cluster-repo-owns-operators.md"


# ---------------- AC-247.10: the end-to-end test of the migration ----------------

def test_ac_247_10_the_migration_e2e_script_exists_and_prints_its_success_line():  # AC-247.10
    assert E2E.is_file(), "tests/e2e/migrate.sh is missing"
    text = E2E.read_text()
    assert "E2E MIGRATE OK" in text
    assert subprocess.run(["bash", "-n", str(E2E)], capture_output=True).returncode == 0


def test_ac_247_10_the_script_checks_uids_restarts_data_and_the_adopted_root_application():  # AC-247.10
    assert E2E.is_file(), "tests/e2e/migrate.sh is missing"
    text = E2E.read_text()
    for needle in ("metadata.uid", "restartCount", "--no-github", "--cluster-dir", "-root", "system-", "cloudnative-pg"):
        assert needle in text, needle
    assert "update --migrate" in text and text.count("--migrate") >= 2, "both runs of the migration"
    assert "bootstrap" in text


def test_ac_247_10_the_e2e_workflow_has_a_job_that_runs_the_script():  # AC-247.10
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "e2e.yml").read_text())
    jobs = [j for j in wf["jobs"].values() if any("bash tests/e2e/migrate.sh" in (s.get("run") or "") for s in j.get("steps", []))]
    assert len(jobs) == 1, "one job runs tests/e2e/migrate.sh"
    assert "e2e" in wf["jobs"] and "e2e-cluster" in wf["jobs"], "the existing jobs stay"


# ---------------- AC-247.11: release ----------------

def test_ac_247_11_the_changelog_entry_is_marked_breaking():  # AC-247.11
    entries = changelog_entry("**BREAKING: the cluster repo is the only owner of operators.**")
    assert entries, "docs/changelog.d/247-cluster-repo-owns-operators.changed.md (or the released CHANGELOG paragraph) is missing"
    assert any("/platform:update --migrate" in e and "**Action:**" in e for e in entries)
    frag = ROOT / "docs" / "changelog.d" / "247-cluster-repo-owns-operators.changed.md"
    if frag.is_file():
        assert frag.read_text().startswith("**BREAKING: the cluster repo is the only owner of operators.**")


def test_ac_247_11_a_new_adr_records_the_single_owner_and_what_it_supersedes():  # AC-247.11
    assert ADR.is_file(), "docs/adr/162-cluster-repo-owns-operators.md is missing"
    text = ADR.read_text()
    assert "cluster repo is the single owner of a cluster's operators" in text
    assert "ADR-058" in text and "ADR-060" in text and re.search(r"decisions? 2, 3 and 5", text)
    assert "a system that does not use a cluster repo keeps ADR-058 unchanged" in text
    index = (ROOT / "docs" / "adr" / "README.md").read_text()
    assert "162-cluster-repo-owns-operators.md" in index


def test_ac_247_11_the_cluster_guide_no_longer_holds_the_hand_written_move_steps():  # AC-247.11
    text = (ROOT / "docs" / "CLUSTERS.md").read_text()
    assert "Set `operators: owner` in every environment of every system" not in text
    assert "List every operator in the owning system's `operators/apps/`" not in text
    assert "/platform:update --migrate" in text


def test_ac_247_11_the_quickstart_runs_cluster_up_in_the_cluster_repo():  # AC-247.11
    text = (ROOT / "docs" / "QUICKSTART.md").read_text()
    step = text.split("## 3.", 1)[1].split("\n## 4.", 1)[0]
    assert re.search(r"cd \S*-cluster\b", step) and "devbox run cluster-up" in step, step


def test_ac_247_11_a_plain_update_of_a_5x_gitops_repo_refuses_as_it_did_for_5_0(tmp_path, monkeypatch, capsys):  # AC-247.11
    install_stubs(tmp_path, monkeypatch)
    repo = five_x_repo(tmp_path)
    before = snapshot(repo)
    rc = cplat.main(["platform", "update", "--repo", str(repo)])
    cap = capsys.readouterr()
    assert rc == 1, cap.out + cap.err
    assert f"this repo is on platform {OLD}: 6.0 moves the operators to a cluster repo" in cap.err
    assert "/platform:update --migrate (preview with --dry-run)" in cap.err
    assert snapshot(repo) == before and git(repo, "branch", "--list", "--format=%(refname:short)").split() == ["main"]


def test_ac_247_11_the_fleet_update_opens_no_migration_pr(tmp_path, monkeypatch):  # AC-247.11
    install_stubs(tmp_path, monkeypatch)
    repo = five_x_repo(tmp_path)
    calls = []

    def gh(args, input=None):
        calls.append(list(args))
        return 0, "[]", ""
    ctx = fleet_pr.Ctx("acme/shop-gitops", repo, "main", gh, lambda s: None, 1.0)
    before = snapshot(repo)
    result = fleet_pr.update(ctx, OLD, "6.0.0", None)
    line = f"{result.outcome}: {result.reason}"
    assert "skipped: run /platform:update --migrate in acme/shop-gitops (6.0 moves its operators to a cluster repo)" in line, line
    assert not any(c[:2] in (["pr", "create"], ["pr", "edit"], ["pr", "merge"]) for c in calls), calls
    assert snapshot(repo) == before
