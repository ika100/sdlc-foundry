"""Spec 238: the `ci` workflow wires plan, shards with rerun, the always-green quarantined job and the cover job (AC-238.1 to AC-238.6), and
`scripts/check-shards.py` proves that every test ran in exactly one of the 4 shards or the quarantined job (AC-238.5, replaces AC-112.10).

The workflow is parsed as YAML; no assertion matches the serialized text of a job except for the commands the contract names.
"""
import json
import subprocess
import sys

import pytest
import yaml

from support238 import ROOT, SCRIPTS
from test_185_suite_time import four_timed
from test_fast_suite_112 import CHECK, ci, good_reports, steps_text

WORKFLOWS = ROOT / ".github" / "workflows"
Q = "tests/cplat/test_t.py::test_timing"


def job_of(name):
    jobs = ci()["jobs"]
    assert name in jobs, f"ci.yml has no job {name!r}"
    return jobs[name]


def uses(job, prefix):
    return [s for s in job["steps"] if str(s.get("uses", "")).startswith(prefix)]


def step_with(job, text):
    found = [s for s in job["steps"] if text in str(s.get("run", ""))]
    assert found, f"no step runs {text!r}"
    return found[0]


def run_check(tmp_path, reports):
    paths = []
    for k, rep in enumerate(reports):
        p = tmp_path / f"r{k}.json"
        p.write_text(rep if isinstance(rep, str) else json.dumps(rep))
        paths.append(str(p))
    r = subprocess.run([sys.executable, str(CHECK), *paths], capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout


def with_quarantine(reports=None, *, ran_q=True):
    """The 4 shard reports and the report of the quarantined job (shard 0) for a suite of 5 tests plus the quarantined `Q`."""
    shards = reports if reports is not None else good_reports()
    collected = sorted([*shards[0]["collected"], Q])
    out = []
    for r in shards:
        out.append({**r, "collected": collected, "quarantined": [Q]})
    out.append({"shard": 0, "total": 4, "collected": collected, "ran": [Q] if ran_q else [], "quarantined": [Q],
                "quarantine_issues": {Q: 1240}})
    return out


# ---------------------------------------------------------------- check-shards (AC-238.5)

def test_check_shards_accepts_shards_and_the_quarantined_job_that_cover_the_suite_ac_238_5(tmp_path):  # AC-238.5
    code, out = run_check(tmp_path, with_quarantine())
    assert code == 0, out
    assert out.splitlines()[0] == "OK: 6 tests ran in exactly one of 4 shards or the quarantined tests job"


def test_check_shards_without_quarantine_uses_the_same_ok_line_ac_238_5(tmp_path):  # AC-238.5
    code, out = run_check(tmp_path, good_reports())
    assert code == 0, out
    assert out.strip() == "OK: 5 tests ran in exactly one of 4 shards or the quarantined tests job"


def baseline_ok(tmp_path):
    """The complete run is accepted with the OK line of AC-238.5; each finding below is read against it."""
    code, out = run_check(tmp_path, with_quarantine())
    assert code == 0 and out.splitlines()[0] == "OK: 6 tests ran in exactly one of 4 shards or the quarantined tests job", out


def test_check_shards_names_a_quarantined_test_that_ran_nowhere_ac_238_5(tmp_path):  # AC-238.5
    baseline_ok(tmp_path)
    code, out = run_check(tmp_path, with_quarantine(ran_q=False))
    assert code == 1
    assert f"{Q}: ran in no shard" in out and "ERROR: 1 finding(s)" in out


def test_check_shards_names_a_quarantined_test_that_ran_twice_ac_238_5(tmp_path):  # AC-238.5
    baseline_ok(tmp_path)
    reps = with_quarantine()
    reps[1]["ran"] = reps[1]["ran"] + [Q]
    code, out = run_check(tmp_path, reps)
    assert code == 1 and f"{Q}: ran in shards 0, 2" in out


def test_check_shards_requires_the_quarantined_report_when_a_test_is_quarantined_ac_238_5(tmp_path):  # AC-238.5
    code, out = run_check(tmp_path, with_quarantine()[:4])
    assert code == 1
    assert "missing report for the quarantined tests job" in out.splitlines()


def test_check_shards_flags_reports_that_disagree_on_the_quarantined_tests_ac_238_5(tmp_path):  # AC-238.5
    reps = with_quarantine()
    reps[2]["quarantined"] = []
    code, out = run_check(tmp_path, reps)
    assert code == 1 and "shard reports disagree on the quarantined tests" in out.splitlines()


def test_check_shards_flags_a_test_that_ran_twice_among_the_shards_ac_238_5(tmp_path):  # AC-238.5
    baseline_ok(tmp_path)
    reps = with_quarantine()
    reps[3]["ran"] = reps[3]["ran"] + ["a::1"]
    code, out = run_check(tmp_path, reps)
    assert code == 1 and "a::1: ran in shards 1, 4" in out


def test_check_shards_flags_a_test_that_ran_nowhere_ac_238_5(tmp_path):  # AC-238.5
    baseline_ok(tmp_path)
    reps = with_quarantine()
    lost = reps[2]["ran"][0]
    reps[2]["ran"] = reps[2]["ran"][1:]
    code, out = run_check(tmp_path, reps)
    assert code == 1 and f"{lost}: ran in no shard" in out


def test_check_shards_flags_a_quarantined_test_that_was_not_collected_ac_238_5(tmp_path):  # AC-238.5
    baseline_ok(tmp_path)
    reps = with_quarantine()
    reps[4]["ran"] = [Q, "zzz::ghost"]
    code, out = run_check(tmp_path, reps)
    assert code == 1 and "zzz::ghost: ran in shard 0 but was not collected" in out


@pytest.mark.parametrize("bad", [{"quarantined": "x"}, {"quarantined": [1]}, {"quarantine_issues": [1]}, {"failed": ["a"]}, {"estimate_s": "slow"}],
                         ids=["q-type", "q-item", "issues-type", "failed-type", "estimate-type"])
def test_check_shards_type_checks_the_new_report_keys_ac_238_5(tmp_path, bad):  # AC-238.5
    reps = with_quarantine()
    reps[0].update(bad)
    code, out = run_check(tmp_path, reps)
    assert code == 2 and "not a shard report" in out


def test_the_suite_time_ignores_the_quarantined_job_ac_238_5(tmp_path):  # AC-238.5
    reps = four_timed()
    reps.append({"shard": 0, "total": 4, "collected": reps[0]["collected"], "ran": [], "quarantined": [], "wall_s": 999.0,
                 "slowest": [{"id": "x::slow", "s": 500.0}]})
    code, out = run_check(tmp_path, reps)
    assert code == 0, out
    assert "suite time: 284.6 s over 4 shards (slowest shard 75.1 s)" in out.splitlines()
    assert "x::slow" not in out


# ---------------------------------------------------------------- ci.yml: shard-plan (AC-238.4, AC-238.6)

def test_the_shard_plan_job_reads_issues_and_durations_and_uploads_the_plan_ac_238_6():  # AC-238.6
    job = job_of("shard-plan")
    assert job["name"] == "plan cplat shards"
    assert "needs" not in job and "strategy" not in job
    assert job["permissions"] == {"contents": "read", "issues": "read", "actions": "read"}
    assert "scripts/ci-shard-plan.py" in steps_text(job)
    step = step_with(job, "ci-shard-plan.py")
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"
    (up,) = uses(job, "actions/upload-artifact@")
    assert up["with"]["name"] == "cplat-test-plan" and up["with"]["retention-days"] == 1
    assert "shard-plan.json" in str(up["with"]["path"])


def test_the_shard_plan_is_the_one_source_of_quarantine_and_durations_ac_238_4():  # AC-238.4
    for name in ("platform-tests", "quarantined-tests"):
        job = job_of(name)
        assert "shard-plan" in job["needs"] and "changes" in job["needs"]
        downs = [s for s in uses(job, "actions/download-artifact@") if s["with"].get("name") == "cplat-test-plan"]
        assert downs and downs[0].get("continue-on-error") is True
        assert "scripts/ci-shard-plan.py" not in steps_text(job)                       # the jobs read the plan, not GitHub


# ---------------------------------------------------------------- ci.yml: platform-tests (AC-238.1, AC-238.6)

def test_the_shard_runs_pytest_with_the_plan_and_then_the_rerun_script_ac_238_1():  # AC-238.1
    job = job_of("platform-tests")
    assert job["strategy"]["matrix"]["shard"] == [1, 2, 3, 4] and job["strategy"]["fail-fast"] is False
    text = steps_text(job)
    assert "pytest tests/cplat -q -n auto --shard ${{ matrix.shard }}/4 --shard-plan shard-plan.json --shard-report shard-${{ matrix.shard }}.json" in text
    assert 'scripts/ci-rerun.py --report shard-${{ matrix.shard }}.json --exit-code "$rc" --' in text
    assert "uv run --with-requirements requirements-test.txt pytest" in text.split("ci-rerun.py", 1)[1]
    step = step_with(job, "ci-rerun.py")
    assert "set +e" in step["run"] and "rc=$?" in step["run"] and "set -e" in step["run"]
    assert step["run"].index("--shard-plan") < step["run"].index("ci-rerun.py")


def test_the_shards_start_when_the_plan_is_done_and_even_if_it_failed_ac_238_6():  # AC-238.6
    job = job_of("platform-tests")
    assert job["needs"] == ["changes", "shard-plan"]
    assert "!cancelled()" in job["if"] and "needs.changes.outputs.code == 'true'" in job["if"]


def test_the_shard_report_is_uploaded_even_when_the_shard_fails_ac_238_1():  # AC-238.1
    job = job_of("platform-tests")
    assert "--shard-plan shard-plan.json" in steps_text(job) and "ci-rerun.py" in steps_text(job)      # the run this report belongs to
    up = next(s for s in uses(job, "actions/upload-artifact@") if s["with"]["name"] == "cplat-shard-${{ matrix.shard }}")
    assert up["if"] == "always()" and up["with"]["path"] == "shard-${{ matrix.shard }}.json" and up["with"]["retention-days"] == 1


# ---------------------------------------------------------------- ci.yml: quarantined tests (AC-238.4)

def test_the_quarantined_tests_job_runs_the_quarantined_tests_and_logs_them_ac_238_4():  # AC-238.4
    job = job_of("quarantined-tests")
    assert job["name"] == "quarantined tests"
    assert job["needs"] == ["changes", "shard-plan"] and "!cancelled()" in job["if"] and "needs.changes.outputs.code == 'true'" in job["if"]
    text = steps_text(job)
    assert "pytest tests/cplat -q -n auto --quarantined --shard-plan shard-plan.json --shard-report shard-q.json" in text
    assert "scripts/ci-flaky.py quarantine-log shard-q.json" in text
    assert text.index("--quarantined") < text.index("quarantine-log")
    (up,) = [s for s in uses(job, "actions/upload-artifact@") if s["with"]["name"] == "cplat-shard-q"]
    assert up["with"]["path"] == "shard-q.json"


def test_every_step_of_the_quarantined_tests_job_continues_on_error_ac_238_4():  # AC-238.4
    job = job_of("quarantined-tests")
    assert job["steps"] and all(s.get("continue-on-error") is True for s in job["steps"]), [s for s in job["steps"] if not s.get("continue-on-error")]


def test_the_quarantined_job_never_fails_ci_success_ac_238_4():  # AC-238.4
    doc = ci()
    assert "quarantined-tests" in doc["jobs"] and "shard-plan" in doc["jobs"]
    needs = doc["jobs"]["ci-success"]["needs"]
    assert "quarantined-tests" not in needs and "shard-plan" not in needs
    assert "platform-tests" in needs and "platform-tests-cover" in needs

# ---------------------------------------------------------------- ci.yml: cover job, filing, records (AC-238.2, .3, .5)

def test_the_cover_job_waits_for_the_quarantined_job_and_may_write_issues_ac_238_5():  # AC-238.5
    job = job_of("platform-tests-cover")
    assert job["needs"] == ["changes", "platform-tests", "quarantined-tests"]
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert "always()" in job["if"] and "needs.changes.outputs.code == 'true'" in job["if"]
    down = next(s for s in uses(job, "actions/download-artifact@"))
    assert down["with"]["pattern"] == "cplat-shard-*" and down["with"]["merge-multiple"] is True and down["with"]["path"] == "shards"
    assert "python3 scripts/check-shards.py --timing-out suite-time.json shards/*.json" in steps_text(job)


def test_the_filing_step_never_changes_the_job_result_ac_238_3():  # AC-238.3
    job = job_of("platform-tests-cover")
    step = step_with(job, "ci-flaky.py file")
    assert "scripts/ci-flaky.py file shards/*.json" in step["run"]
    assert step["if"] == "always()" and step["continue-on-error"] is True
    env = step["env"]
    assert env["FORK"] == "${{ github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name != github.repository }}"
    assert env["GH_TOKEN"] == "${{ github.token }}" and "RUN_URL" in env
    names = [str(s.get("run", "")) for s in job["steps"]]
    assert next(k for k, t in enumerate(names) if "check-shards.py" in t) < next(k for k, t in enumerate(names) if "ci-flaky.py file" in t)
    assert any("ci-flaky.py record" in t for t in names)


def test_the_ci_workflow_alone_may_write_issues_ac_238_2():  # AC-238.2
    writers = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        if (doc.get("permissions") or {}).get("issues") == "write":
            writers.append((path.name, "<workflow>"))
        for name, job in (doc.get("jobs") or {}).items():
            if isinstance(job.get("permissions"), dict) and job["permissions"].get("issues") == "write":
                writers.append((path.name, name))
    assert writers == [("ci.yml", "platform-tests-cover"), ("template-install.yml", "report")]   # the second: AC-276.3
    install = yaml.safe_load((WORKFLOWS / "template-install.yml").read_text(encoding="utf-8"))
    assert "github.event_name != 'pull_request'" in install["jobs"]["report"]["if"]
    assert install["permissions"] == {"contents": "read"}
    assert ci()["permissions"] == {"contents": "read"}


def test_the_cover_job_keeps_durations_reruns_and_suite_time_as_artifacts_ac_238_6():  # AC-238.6
    job = job_of("platform-tests-cover")
    ups = {s["with"]["name"]: s for s in uses(job, "actions/upload-artifact@")}
    assert {"cplat-test-durations", "cplat-ci-reruns", "cplat-suite-time"} <= set(ups), sorted(ups)
    durations = ups["cplat-test-durations"]
    assert durations["with"]["retention-days"] == 14
    assert "github.event_name == 'push'" in durations["if"] and "refs/heads/main" in durations["if"]
    reruns = ups["cplat-ci-reruns"]
    assert reruns["with"]["retention-days"] == 35 and reruns["with"]["if-no-files-found"] == "ignore"
    suite = ups["cplat-suite-time"]
    assert suite["with"]["retention-days"] == 35 and suite["with"]["path"] == "suite-time.json"
    run = steps_text(job)
    assert "--durations-out" in run and "--reruns-out" in run


def test_the_workflow_actions_are_still_pinned_and_the_scripts_exist_ac_238_5():  # AC-238.5
    r = subprocess.run([sys.executable, str(SCRIPTS / "pin-actions.py"), "--check"], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    for name in ("ci-rerun.py", "ci-shard-plan.py", "ci-flaky.py"):
        assert (SCRIPTS / name).is_file(), name
        assert f"scripts/{name}" in (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")


def test_a_changelog_entry_names_the_flaky_test_rerun_and_quarantine_ac_238_1():  # AC-238.1
    from changelog_support import changelog_entry
    found = changelog_entry("#1265")
    assert found, "no changelog entry names #1265"
