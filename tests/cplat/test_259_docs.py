"""Spec 259 acceptance tests, the docs and the changelog (AC-259.10) and the cluster test (AC-259.6).

The domain model lists `port: none`, exec probes and `migrate`; a guide says that migrations run in a transaction or can run again and stay
compatible with the version before; a changelog fragment lists the change. tests/e2e/run.sh needs a cluster, so test-fast checks what the
script does by reading it: a migrating component whose migration completes before its pods start, and a failing migration that fails the sync,
keeps the old version and shows as `migration failed` in `cplat system status`. A test names its criterion in a `# AC-259.n` comment."""
import re
from pathlib import Path

import pytest

from changelog_support import changelog_entry

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "tests" / "e2e" / "run.sh"


def text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_the_domain_model_describes_port_none_exec_probes_and_migrate_ac_259_10():  # AC-259.10
    doc = text("docs/DOMAIN-MODEL.md")
    assert "`migrate`" in doc and "exec" in doc
    assert re.search(r"port:\s*none|`none`", doc), "port none is described"
    fences = re.findall(r"```yaml\n(.*?)```", doc, re.S)
    assert any("port: none" in f and "migrate:" in f and "exec:" in f for f in fences), "a YAML example uses port none, exec probes and migrate"


def test_the_guide_explains_transactions_repeatability_and_compatibility_ac_259_10():  # AC-259.10
    guides = [p for p in (ROOT / "docs").rglob("*.md")
              if not {"specs", "adr", "changelog.d"} & set(p.relative_to(ROOT / "docs").parts) and p.name != "CHANGELOG.md"]
    hits = []
    for p in guides:
        body = p.read_text(encoding="utf-8").lower()
        if "migrate" in body and "transaction" in body and re.search(r"run again|repeat|rerun|re-run", body) and re.search(r"roll ?back", body) and "compatible" in body:
            hits.append(p)
    assert hits, "a guide covers migrate: a transaction, safe to run again, compatible with the version before (a rollback does not undo them)"


def test_a_changelog_fragment_lists_the_change_ac_259_10():  # AC-259.10
    entries = changelog_entry(re.compile(r"(?is)(?=.*port: none)(?=.*migrate)"), fragment="259-*.added.md")
    assert entries, "a fragment docs/changelog.d/259-<slug>.added.md describes workers and migrations"


# ---------------- AC-259.6: the cluster test ----------------

@pytest.fixture(scope="module")
def script() -> str:
    return RUN.read_text()


def test_the_script_declares_a_migrating_component_ac_259_6(script):  # AC-259.6
    assert re.search(r"""migrate['"]?\s*[:=]\s*\[?\s*['"]""", script), "a component with migrate in system.yaml"
    assert re.search(r"(?i)database|\"type\": \"database\"|type: database", script)


def test_the_script_waits_for_the_migration_job_to_complete_ac_259_6(script):  # AC-259.6
    assert re.search(r"-migrate\b", script)
    assert re.search(r"(?is)-migrate.{0,400}\bComplete\b|\bComplete\b.{0,400}-migrate", script), "the Job <component>-migrate reaches Complete"


def test_the_script_checks_the_job_ran_before_the_new_pods_ac_259_6(script):  # AC-259.6
    assert re.search(r"(?is)-migrate.{0,1500}(creationTimestamp|startTime|completionTime|\.startedAt)|(creationTimestamp|startTime|completionTime).{0,1500}-migrate", script)


def test_the_script_runs_a_failing_migration_and_keeps_the_old_version_ac_259_6(script):  # AC-259.6
    assert re.search(r"(?i)migration failed", script), "cplat system status shows `migration failed`"
    assert re.search(r"system status[^\n]*--json|--json[^\n]*system status", script)
    assert re.search(r"(?is)(exit 1|false)[^\n]*\]?.{0,2000}(migration failed)|(migration failed).{0,2000}(readyReplicas|ready replicas|old version|rollout status)", script), \
        "the old version still has ready replicas after the failed migration"
