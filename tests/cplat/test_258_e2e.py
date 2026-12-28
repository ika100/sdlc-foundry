"""Spec 258 acceptance test, the cluster test (AC-258.7).

tests/e2e/run.sh needs a cluster, so test-fast checks what the script does by reading it: a scheduled component `e2e-job` on
`*/1 * * * *` in dev, a run that completes within three minutes of the sync, `cplat system status` showing it as `succeeded`, and a
suspended component (`suspend: true`) that starts no new run. A test names its criterion in a `# AC-258.n` comment."""
import re
from pathlib import Path

import pytest

RUN = Path(__file__).resolve().parents[2] / "tests" / "e2e" / "run.sh"
NAME = r"e2e-job(?![\w])"          # not the events stream e2e-jobs


@pytest.fixture(scope="module")
def part():
    """The script from the first mention of the scheduled component to its end."""
    text = RUN.read_text()
    hit = re.search(NAME, text)
    return text[hit.start():] if hit else ""       # empty: no scheduled component yet, every test below fails on its own assertion


def test_the_script_declares_the_component_on_every_minute_ac_258_7(part):  # AC-258.7
    assert re.search(r"""schedule['"]?\s*[:=]\s*['"]?\*/1 \* \* \* \*""", part)


def test_a_run_completes_within_three_minutes_ac_258_7(part):  # AC-258.7
    assert re.search(r"(?is)\bComplete\b.{0,300}\b180\b|\b180\b.{0,300}\bComplete\b", part), "a Job of e2e-job reaches Complete within 180 s"


def test_status_shows_the_run_as_succeeded_ac_258_7(part):  # AC-258.7
    assert re.search(r"system status[^\n]*--json|--json[^\n]*system status", part)
    assert re.search(r"(?i)result[^\n]*succeeded|succeeded[^\n]*result", part)


def test_a_suspended_job_starts_no_new_run_ac_258_7(part):  # AC-258.7
    sus = re.search(r"suspend['\"]?\s*[:=]\s*(True|true)", part)
    assert sus, "the script sets suspend: true for e2e-job"
    after = part[sus.end():]
    assert re.search(r"sleep\s+90\b", after), "it waits, then counts the Jobs again"
    assert re.search(r"(?i)no new (run|job)|-eq|-gt|-le|!=", after), "it compares the Job count with the earlier one"
