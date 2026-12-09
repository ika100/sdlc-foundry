"""Spec 238: `scripts/ci-shard-plan.py` writes `shard-plan.json` from the open `flaky` issues (AC-238.4) and the durations of the last green
ci run on main (AC-238.6). GitHub is the fake `gh` of support238."""
import json

import pytest

from support238 import NO_DURATIONS, NO_QUARANTINE, REPO, FakeGh, issue, run_script, sig

A, B, C = "tests/cplat/test_a.py::test_x", "tests/cplat/test_b.py::test_y", "tests/cplat/test_c.py::test_z"
DURATIONS = {A: 1.5, B: 2.25, C: 0.5}


def durations_doc(run_id, durations=None):
    return {"schema": 1, "sha": "f" * 40, "run_id": run_id, "durations": DURATIONS if durations is None else durations}


def green_main(*run_ids):
    return [{"id": int(i), "head_sha": "f" * 40, "conclusion": "success", "head_branch": "main", "event": "push"} for i in run_ids]


def artifacts(**by_run):
    return {run: [{"name": "cplat-test-durations", "expired": expired, "id": int(run) * 10}] for run, expired in by_run.items()}


def plan(tmp_path, gh):
    out = tmp_path / "shard-plan.json"
    r = run_script("ci-shard-plan.py", "--repo", REPO, "--out", out, env=gh.env())
    return r, (json.loads(out.read_text(encoding="utf-8")) if out.exists() else None)


def test_open_flaky_issues_become_the_quarantine_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path, issues=[issue(1240, A), issue(1241, B)], runs=green_main("20"), artifacts=artifacts(**{"20": False}),
                downloads={"20": durations_doc("20")})
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["schema"] == 1 and doc["quarantine"] == {sig(A): 1240, sig(B): 1241}
    assert "quarantined: 2 tests (#1240, #1241)" in r.stdout.splitlines()


def test_closed_issues_and_issues_without_a_signature_do_not_quarantine_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path, issues=[issue(1100, A, state="closed", closed="2026-12-02T08:00:00Z"), issue(1101, None),
                                  issue(1102, None, body="Signature: platform:0123456789abcdef"), issue(1241, B)])
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["quarantine"] == {sig(B): 1241}


def test_the_lowest_issue_number_wins_for_a_signature_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path, issues=[issue(1300, A), issue(1240, A), issue(1280, A)])
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["quarantine"] == {sig(A): 1240}


def test_no_open_flaky_issue_means_an_empty_quarantine_not_an_unreadable_one_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path)
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0 and doc["quarantine"] == {} and NO_QUARANTINE not in doc["notes"]
    assert "quarantined: 0 tests" in r.stdout


def test_unreadable_issues_make_the_quarantine_null_and_say_so_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path, fail="HTTP 502: bad gateway")
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["quarantine"] is None and NO_QUARANTINE in doc["notes"]
    assert NO_QUARANTINE in r.stdout.splitlines()


def test_the_newest_unexpired_durations_of_a_green_main_run_are_used_ac_238_6(tmp_path):  # AC-238.6
    gh = FakeGh(tmp_path, runs=green_main("30", "20", "10"), artifacts=artifacts(**{"30": True, "20": False, "10": False}),
                downloads={"30": durations_doc("30", {A: 99.0}), "20": durations_doc("20"), "10": durations_doc("10", {A: 5.0})})
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["durations"] == DURATIONS
    assert doc["durations_source"]["run_id"] == "20" and doc["notes"] == []
    assert "durations: 3 tests from run 20" in r.stdout.splitlines()
    runs_call = next(c for c in gh.calls() if any("actions/workflows/ci.yml/runs" in a for a in c))
    joined = " ".join(runs_call)
    assert "branch=main" in joined and "event=push" in joined and "status=success" in joined


def test_without_a_green_main_run_the_durations_are_null_and_say_so_ac_238_6(tmp_path):  # AC-238.6
    gh = FakeGh(tmp_path, issues=[issue(1240, A)], runs=[])
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["durations"] is None and NO_DURATIONS in doc["notes"] and NO_QUARANTINE not in doc["notes"]
    assert doc["quarantine"] == {sig(A): 1240}
    assert NO_DURATIONS in r.stdout.splitlines()


def test_a_run_whose_artifacts_have_all_expired_gives_null_durations_ac_238_6(tmp_path):  # AC-238.6
    gh = FakeGh(tmp_path, runs=green_main("20"), artifacts=artifacts(**{"20": True}), downloads={"20": durations_doc("20")})
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0 and doc["durations"] is None and NO_DURATIONS in doc["notes"]


@pytest.mark.parametrize("payload", ["FAIL", "not json", {"schema": 1, "durations": {"a": "slow"}}, {"schema": 1, "durations": [1, 2]}],
                         ids=["download-fails", "not-json", "bad-value", "bad-shape"])
def test_durations_that_cannot_be_read_are_null_ac_238_6(tmp_path, payload):  # AC-238.6
    gh = FakeGh(tmp_path, runs=green_main("20"), artifacts=artifacts(**{"20": False}), downloads={"20": payload})
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["durations"] is None and NO_DURATIONS in doc["notes"]


def test_when_nothing_can_be_read_the_plan_is_all_null_and_the_exit_code_is_0_ac_238_6(tmp_path):  # AC-238.6
    gh = FakeGh(tmp_path, fail="no network")
    r, doc = plan(tmp_path, gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["quarantine"] is None and doc["durations"] is None
    assert set(doc["notes"]) == {NO_DURATIONS, NO_QUARANTINE}
    assert {NO_DURATIONS, NO_QUARANTINE} <= set(r.stdout.splitlines())


def test_a_missing_gh_still_writes_a_plan_and_exits_0_ac_238_4(tmp_path):  # AC-238.4
    gh = FakeGh(tmp_path)
    env = gh.env()
    env["PATH"] = "/nonexistent-dir"
    out = tmp_path / "shard-plan.json"
    r = run_script("ci-shard-plan.py", "--repo", REPO, "--out", out, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["quarantine"] is None and doc["durations"] is None
