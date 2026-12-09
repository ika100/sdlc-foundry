"""Spec 238: `scripts/ci-rerun.py` reruns 1 to 5 failed tests of a shard once and ends its log with one verdict line per test
(AC-238.1); its header names the shard's estimated time or the round-robin note (AC-238.6).

The pytest of the script is a stub: a Python file that exits with the code the test configured for the test id it is given.
"""
import json
import os
import sys

import pytest

from support238 import NO_DURATIONS, NO_QUARANTINE, run_script, shard_report, write_json

STUB = '''import json, os, sys
cfg = json.load(open(os.environ["STUB_CFG"]))
test_id = sys.argv[-1]
with open(cfg["log"], "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
print("stub pytest ran " + test_id)
sys.exit(cfg["codes"].get(test_id, 0))
'''

IDS = [f"tests/cplat/test_a.py::test_{c}" for c in "abcdefgh"]


class Rig:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.stub = tmp_path / "stub_pytest.py"
        self.stub.write_text(STUB)
        self.log = tmp_path / "calls.log"
        self.cfg = tmp_path / "stub.json"
        self.report = tmp_path / "shard-2.json"

    def run(self, report, rc, codes=None, *, raw_report=None):
        write_json(self.cfg, {"log": str(self.log), "codes": codes or {}})
        if raw_report is not None:
            self.report.write_text(raw_report)
        elif report is not None:
            write_json(self.report, report)
        env = {**os.environ, "STUB_CFG": str(self.cfg)}
        return run_script("ci-rerun.py", "--report", self.report, "--exit-code", str(rc), "--", sys.executable, self.stub, env=env,
                          cwd=self.tmp)

    def calls(self):
        return [json.loads(ln) for ln in self.log.read_text().splitlines()] if self.log.exists() else []


@pytest.fixture()
def rig(tmp_path):
    return Rig(tmp_path)


def failing(*ids):
    return {i: f"traceback of {i}\nAssertionError" for i in ids}


def red_report(*failed_ids, **extra):
    return shard_report(2, collected=IDS, ran=IDS[:5], failed=failing(*failed_ids), **extra)


def test_a_green_shard_exits_0_without_a_rerun_ac_238_1(rig):  # AC-238.1
    r = rig.run(shard_report(2, collected=IDS, ran=IDS[:5]), 0)
    assert r.returncode == 0, r.stdout + r.stderr
    assert rig.calls() == []


def test_one_to_five_failed_tests_are_rerun_once_each_serially_ac_238_1(rig):  # AC-238.1
    failed = IDS[:3]
    r = rig.run(red_report(*failed), 1)
    assert r.returncode == 0, r.stdout + r.stderr
    calls = rig.calls()
    assert [c[-1] for c in calls] == sorted(failed)                          # once per id, sorted
    for c in calls:
        assert c[:-1] == ["-n", "0", "-p", "no:cacheprovider"]               # the pytest argv, then the serial flags, then the id


def test_a_test_that_passes_on_the_rerun_is_flaky_and_does_not_fail_the_shard_ac_238_1(rig):  # AC-238.1
    failed = [IDS[2], IDS[0]]
    r = rig.run(red_report(*failed), 1)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.splitlines()[-2:] == [f"flaky {IDS[0]}", f"flaky {IDS[2]}"]


def test_a_test_that_fails_again_is_failed_and_fails_the_shard_ac_238_1(rig):  # AC-238.1
    r = rig.run(red_report(IDS[0], IDS[1], IDS[2]), 1, {IDS[1]: 1})
    assert r.returncode == 1, r.stdout + r.stderr
    assert r.stdout.splitlines()[-3:] == [f"flaky {IDS[0]}", f"failed {IDS[1]}", f"flaky {IDS[2]}"]


def test_the_log_ends_with_one_verdict_line_per_rerun_test_sorted_by_id_ac_238_1(rig):  # AC-238.1
    r = rig.run(red_report(*IDS[:5]), 1, {IDS[4]: 1, IDS[0]: 1})
    lines = r.stdout.splitlines()
    want = [f"{'failed' if i in (IDS[0], IDS[4]) else 'flaky'} {i}" for i in sorted(IDS[:5])]
    assert lines[-5:] == want
    assert "stub pytest ran " + IDS[0] in lines[:-5]                         # the rerun output comes before the verdicts


def test_the_verdicts_and_failure_tails_are_written_into_the_report_ac_238_1(rig):  # AC-238.1
    rig.run(red_report(IDS[0], IDS[1]), 1, {IDS[1]: 3})
    data = json.loads(rig.report.read_text(encoding="utf-8"))
    assert "rerun" in data, data
    assert data["rerun"] == [{"id": IDS[0], "result": "flaky", "tail": f"traceback of {IDS[0]}\nAssertionError"},
                             {"id": IDS[1], "result": "failed", "tail": f"traceback of {IDS[1]}\nAssertionError"}]


def test_exactly_five_failed_tests_are_still_rerun_ac_238_1(rig):  # AC-238.1
    r = rig.run(red_report(*IDS[:5]), 1)
    assert len(rig.calls()) == 5 and r.returncode == 0, r.stdout + r.stderr


def test_more_than_five_failed_tests_are_not_rerun_and_fail_the_shard_ac_238_1(rig):  # AC-238.1
    r = rig.run(red_report(*IDS[:6]), 1)
    assert r.returncode == 1
    assert rig.calls() == []
    assert "no rerun: 6 tests failed (more than 5)" in r.stdout.splitlines()
    assert not any(ln.startswith(("flaky ", "failed ")) for ln in r.stdout.splitlines())


@pytest.mark.parametrize("rc", [2, 3, 4, 5])
def test_an_exit_code_other_than_0_or_1_is_passed_on_without_a_rerun_ac_238_1(rig, rc):  # AC-238.1
    r = rig.run(red_report(IDS[0]), rc)
    assert r.returncode == rc and rig.calls() == []
    assert r.stdout.splitlines()[:1] == ["shard 2/4: 5 of 8 tests, estimated 10.5 s"], r.stdout + r.stderr    # the script ran


def test_a_red_shard_without_recorded_failures_stays_red_ac_238_1(rig):  # AC-238.1
    r = rig.run(red_report(), 1)
    assert r.returncode == 1 and rig.calls() == []


@pytest.mark.parametrize("rc, want", [(1, 1), (0, 1), (2, 2)])
def test_an_unreadable_report_never_turns_a_shard_green_ac_238_1(rig, rc, want):  # AC-238.1
    r = rig.run(None, rc, raw_report="{not json")
    assert r.returncode == want and rig.calls() == []
    assert "can't open file" not in r.stderr, "the script does not exist"


# ---------------------------------------------------------------- header (AC-238.6)

def test_the_header_names_the_estimated_time_of_a_duration_split_ac_238_6(rig):  # AC-238.6
    r = rig.run(shard_report(2, collected=IDS, ran=IDS[:5], split="duration", estimate_s=1834.24), 0)
    assert r.stdout.splitlines()[:1] == ["shard 2/4: 5 of 8 tests, estimated 1834.2 s"], r.stdout + r.stderr


def test_the_header_of_a_round_robin_shard_says_so_and_names_each_note_ac_238_6(rig):  # AC-238.6
    report = shard_report(2, collected=IDS, ran=IDS[:5], split="round-robin", estimate_s=None, notes=[NO_DURATIONS, NO_QUARANTINE])
    r = rig.run(report, 0)
    assert r.stdout.splitlines()[:3] == ["shard 2/4: 5 of 8 tests", NO_DURATIONS, NO_QUARANTINE], r.stdout
    assert r.stdout.count(NO_DURATIONS) == 1


def test_the_header_comes_before_any_rerun_output_ac_238_6(rig):  # AC-238.6
    r = rig.run(red_report(IDS[0], estimate_s=12.0), 1)
    lines = r.stdout.splitlines()
    assert lines[:1] == ["shard 2/4: 5 of 8 tests, estimated 12.0 s"], r.stdout + r.stderr
    assert "stub pytest ran " + IDS[0] in lines[1:]
