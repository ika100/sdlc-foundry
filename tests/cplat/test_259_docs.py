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
    rows = {ln.split("|")[1].strip(): ln for ln in doc.splitlines() if ln.startswith("| ") and ln.count("|") >= 3}
    service = rows["service or website component"]
    assert "`migrate`" in service and "`exec`" in service and "`none`" in service, "the key table lists migrate, probes.exec and port none"
    fences = re.findall(r"```yaml\n(.*?)```", doc, re.S)
    assert any("port: none" in f and "migrate:" in f and "exec:" in f for f in fences), "a YAML example uses port none, exec probes and migrate"


def test_the_domain_model_explains_transactions_repeatability_and_compatibility_ac_259_10():  # AC-259.10
    doc = text("docs/DOMAIN-MODEL.md").lower()
    assert "transaction" in doc, "a migration runs in a transaction"
    assert re.search(r"safe to run again|run again|repeat", doc), "or is safe to run again"
    assert "compatible with the version before" in doc or "compatible with the previous version" in doc, "and stays compatible with the version before"
    assert re.search(r"roll(ing)? ?back[^.\n]*(not|never|does not)[^.\n]*undo|does not undo", doc), "a rollback does not undo a migration"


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


def test_the_script_compares_the_jobs_completion_with_the_new_replicasets_creation_ac_259_6(script):  # AC-259.6
    assert "completionTime" in script, "the Job's completionTime is read"
    assert re.search(r"(?i)replicaset|\brs\b", script) and "creationTimestamp" in script, "the new ReplicaSet's creationTimestamp is read"
    assert re.search(r"(?s)completionTime.{0,800}(\[\[[^\n]*[<>][^\n]*\]\]|-lt\b|-le\b|-gt\b|-ge\b|sort -[cC])", script), "the two timestamps are compared"


def test_the_script_runs_a_failing_migration_and_keeps_the_old_version_ac_259_6(script):  # AC-259.6
    assert re.search(r"system status[^\n]*--json|--json[^\n]*system status", script)
    assert re.search(r"""migration\W{0,3}\]?\W{0,3}state\W{0,6}(==|=|-eq)?\W{0,3}["']?failed|migration[^\n]*state[^\n]*failed""", script), \
        "cplat system status --json shows migration.state == failed"
    assert "readyReplicas" in script, "the pods of the old version still count as ready after the failed migration"
