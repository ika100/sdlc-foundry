"""Spec 258 acceptance test, the cluster test (AC-258.7).

tests/e2e/run.sh needs a cluster, so test-fast checks what the script does by reading it: a scheduled component `e2e-job` on
`*/1 * * * *` in dev, its rendered overlay, a run that completes within three minutes, `cplat system status` showing `succeeded`, and a
suspended CronJob that starts no new run. Contract: docs/specs/258-.../plan.md task t9. A test names its criterion in a `# AC-258.n` comment."""
import re
from pathlib import Path

import pytest

RUN = Path(__file__).resolve().parents[2] / "tests" / "e2e" / "run.sh"


@pytest.fixture(scope="module")
def run_sh():
    return RUN.read_text()


def block(run_sh: str) -> str:
    """The part of the script about the scheduled component: from its first mention of e2e-job to the last."""
    hits = [m.start() for m in re.finditer(r"e2e-job(?![\w])", run_sh)]     # not the events stream e2e-jobs
    assert hits, "tests/e2e/run.sh declares no scheduled component e2e-job"
    return run_sh[hits[0]:hits[-1] + 4000]


def test_the_script_declares_a_scheduled_component_on_every_minute_in_dev_ac_258_7(run_sh):  # AC-258.7
    text = block(run_sh)
    assert "*/1 * * * *" in text
    assert re.search(r"""['"]?schedule['"]?\s*[:=]""", text), "the component carries a schedule"
    assert re.search(r"""['"]?command['"]?\s*[:=]""", text), "its command exits 0 under a read-only root filesystem"
    assert not re.search(r"e2e-job[^\n]*['\"]port['\"]", text), "a scheduled component has no port"


def test_the_script_checks_the_rendered_overlay_ac_258_7(run_sh):  # AC-258.7
    text = block(run_sh)
    for name in ("cronjob.yaml", "deployment.yaml", "service.yaml", "httproute.yaml"):
        assert re.search(rf"e2e-job(?![\w])[^\n]*{re.escape(name)}|{re.escape(name)}[^\n]*e2e-job(?![\w])", text), (
            f"the script looks at {name} of e2e-job (present for cronjob.yaml, absent for the others)")
    assert "cronjobs" in text, "the dev policy covers cronjobs"


def test_the_script_applies_the_overlay_so_that_the_enforced_policy_admits_it_ac_258_7(run_sh):  # AC-258.7
    assert re.search(r"apply\s+-k[^\n]*e2e-job(?![\w])|e2e-job(?![\w])[^\n]*apply\s+-k", block(run_sh))


def test_the_script_waits_at_most_180_seconds_for_a_completed_job_ac_258_7(run_sh):  # AC-258.7
    text = block(run_sh)
    assert re.search(r"(?i)complete", text) and re.search(r"\b180\b", text), "a Job with condition Complete within 180 s (three minutes)"
    assert re.search(r"(?i)kubectl[^\n]*get\s+jobs?\b|get\s+jobs?\b", text)


def test_the_script_reads_the_result_from_system_status_ac_258_7(run_sh):  # AC-258.7
    text = block(run_sh)
    assert "system status" in text and "--json" in text
    assert re.search(r"\bjob\b", text) and "succeeded" in text and "last_run" in text


def test_the_script_proves_a_suspended_cronjob_starts_no_new_run_ac_258_7(run_sh):  # AC-258.7
    text = block(run_sh)
    assert re.search(r"suspend['\"]?\s*[:=]\s*(True|true)", text), "instances.dev.suspend: true"
    assert re.search(r"\b90\b", text), "it waits 90 s and counts the Jobs again"
    assert ".spec.suspend" in text, "the CronJob in the cluster says suspend: true"
    assert "suspended" in text, "status shows suspended: true"


def test_the_script_cleans_up_the_scheduled_component_ac_258_7(run_sh):  # AC-258.7
    text = block(run_sh)
    assert re.search(r"(?i)(remove|delete|clean)[^\n]*e2e-job(?![\w])|e2e-job(?![\w])[^\n]*(remove|delete)", text)
