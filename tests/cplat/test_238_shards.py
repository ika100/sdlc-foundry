"""Spec 238: the CI test core (`citests`) and the shard plugin's plan, quarantine, duration split and report fields.

AC-238.1 (failed tests are recorded for the rerun), AC-238.4 (quarantine, plugin side), AC-238.5 (every test runs once), AC-238.6 (split by
duration). Every import of the new modules happens inside a test, so each test fails on its own while the behaviour is missing.
"""
import hashlib
import json
import os
import random
import statistics
import subprocess
import sys

import pytest

from support238 import CPLAT, NO_DURATIONS, NO_QUARANTINE, SCRIPTS, TESTS, sig, write_json
from test_fast_suite_112 import all_ids, expected, make_project


def citests():
    import citests as mod
    return mod


def run_pytest(cwd, *args):
    """Like test_fast_suite_112.run_pytest, with the cplat scripts on the path as the real suite's conftest has them."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST")}
    env["PYTHONPATH"] = os.pathsep.join([str(TESTS), str(CPLAT)])
    return subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=300)


def plan_file(tmp_path, *, durations=None, quarantine=None, notes=()):
    return write_json(tmp_path / "shard-plan.json", {"schema": 1, "quarantine": quarantine, "durations": durations,
                                                      "durations_source": {"run_id": "1", "sha": "x"}, "notes": list(notes)})


def shard(project, i, plan, *extra):
    report = project / f"shard-{i}.json"
    r = run_pytest(project, "-q", "--shard", f"{i}/4", "--shard-plan", str(plan), "--shard-report", str(report), *extra)
    return r, report


def lpt(durations, ids, total):
    """The split of the design, written out independently: longest first, ties by id, smallest running total, lower index on a tie."""
    median = statistics.median(durations.values()) if durations else 0
    cs = {i: round(durations.get(i, median) * 100) for i in ids}
    shards, sums = [[] for _ in range(total)], [0] * total
    for i in sorted(ids, key=lambda x: (-cs[x], x)):
        k = sums.index(min(sums))
        shards[k].append(i)
        sums[k] += cs[i]
    return shards, [s / 100 for s in sums]


# ---------------------------------------------------------------- citests

def test_the_signature_is_flaky_and_16_hex_of_the_sha256_of_the_test_id_ac_238_2():  # AC-238.2
    test_id = "tests/cplat/test_t.py::test_timing[a-1]"
    assert citests().signature(test_id) == "flaky:" + hashlib.sha256(test_id.encode()).hexdigest()[:16]
    assert citests().signature(test_id) == sig(test_id)
    assert citests().signature(test_id) != citests().signature(test_id.replace("1", "2"))   # digits are not normalised away


def test_the_signature_equals_the_one_of_autoissue_ac_238_2():  # AC-238.2
    import autoissue
    for test_id in ("tests/cplat/test_a.py::test_x", "tests/cplat/test_a.py::test_y[1-2]"):
        assert citests().signature(test_id) == autoissue.raw_signature("flaky", test_id)


def test_the_title_is_prefixed_and_shortened_from_the_left_to_100_characters_ac_238_2():  # AC-238.2
    c = citests()
    assert c.TITLE_PREFIX == "[auto] flaky test: " and len(c.TITLE_PREFIX) == 19
    short = "tests/cplat/test_a.py::test_x"
    assert c.title(short) == c.TITLE_PREFIX + short
    exact = "t" * 81
    assert c.title(exact) == c.TITLE_PREFIX + exact and len(c.title(exact)) == 100
    long = "tests/" + "d" * 150 + "::test_end"
    t = c.title(long)
    assert len(t) <= 100 and t == c.TITLE_PREFIX + "…" + long[-80:]


def test_tail_keeps_the_last_40_lines_without_trailing_whitespace_ac_238_2():  # AC-238.2
    c = citests()
    text = "\n".join(f"line {n}" for n in range(1, 101)) + "   \n\n"
    out = c.tail(text)
    assert out.splitlines() == [f"line {n}" for n in range(61, 101)]
    assert out == out.rstrip()
    assert c.tail(text, 3).splitlines() == ["line 98", "line 99", "line 100"]
    assert c.tail("a\nb") == "a\nb"


def test_the_constants_follow_the_contract_ac_238_1():  # AC-238.1
    c = citests()
    assert c.RERUN_LIMIT == 5 and c.BALANCE == 1.1
    assert c.NO_DURATIONS == NO_DURATIONS and c.NO_QUARANTINE == NO_QUARANTINE


@pytest.mark.parametrize("how", ["missing", "garbage", "none"])
def test_a_plan_that_cannot_be_read_means_no_durations_and_no_quarantine_ac_238_4(tmp_path, how):  # AC-238.4
    path = {"missing": tmp_path / "nope.json", "garbage": tmp_path / "bad.json", "none": None}[how]
    if how == "garbage":
        path.write_text("{not json")
    plan = citests().load_plan(path)
    assert plan.durations is None and plan.quarantine is None
    assert plan.notes == [NO_DURATIONS, NO_QUARANTINE]


def test_a_plan_file_is_loaded_with_its_quarantine_and_durations_ac_238_4(tmp_path):  # AC-238.4
    path = plan_file(tmp_path, durations={"a::t": 1.5}, quarantine={sig("a::t"): 1240})
    plan = citests().load_plan(path)
    assert plan.durations == {"a::t": 1.5} and plan.quarantine == {sig("a::t"): 1240} and plan.notes == []
    path = plan_file(tmp_path, durations=None, quarantine={}, notes=[NO_DURATIONS])
    plan = citests().load_plan(str(path))
    assert plan.durations is None and plan.quarantine == {} and plan.notes == [NO_DURATIONS]


# ---------------------------------------------------------------- split (AC-238.6)

DURATIONS = {"t::a": 10.0, "t::b": 8.0, "t::c": 7.0, "t::d": 5.5, "t::e": 4.0, "t::f": 3.0, "t::g": 2.5, "t::h": 1.0}


def test_the_split_is_longest_first_with_ties_to_the_lower_shard_ac_238_6():  # AC-238.6
    ids = sorted(DURATIONS)
    shards, estimates = citests().split(ids, DURATIONS, 4)
    want_shards, want_estimates = lpt(DURATIONS, ids, 4)
    assert [sorted(s) for s in shards] == [sorted(s) for s in want_shards]
    assert estimates == pytest.approx(want_estimates)
    assert shards[0][0] == "t::a" and shards[1][0] == "t::b"
    flat = [i for s in shards for i in s]
    assert sorted(flat) == ids


def test_equal_durations_go_to_the_shards_in_id_order_ac_238_6():  # AC-238.6
    ids = [f"t::{c}" for c in "abcdefgh"]
    shards, estimates = citests().split(ids, {i: 5.0 for i in ids}, 4)
    assert [sorted(s) for s in shards] == [["t::a", "t::e"], ["t::b", "t::f"], ["t::c", "t::g"], ["t::d", "t::h"]]
    assert estimates == pytest.approx([10.0] * 4)


def test_the_split_is_the_same_for_any_input_order_ac_238_6():  # AC-238.6
    ids = sorted(DURATIONS)
    first, est = citests().split(ids, DURATIONS, 4)
    for seed in range(5):
        shuffled = ids[:]
        random.Random(seed).shuffle(shuffled)
        again, est2 = citests().split(shuffled, dict(reversed(list(DURATIONS.items()))), 4)
        assert [sorted(s) for s in again] == [sorted(s) for s in first] and est2 == pytest.approx(est)


def test_a_test_without_a_recorded_duration_counts_with_the_median_ac_238_6():  # AC-238.6
    known = {"t::a": 10.0, "t::b": 8.0, "t::c": 6.0, "t::d": 4.0}            # median 7.0
    ids = sorted([*known, "t::x", "t::y"])
    shards, estimates = citests().split(ids, known, 4)
    want_shards, want_estimates = lpt(known, ids, 4)
    assert [sorted(s) for s in shards] == [sorted(s) for s in want_shards]
    assert estimates == pytest.approx(want_estimates)
    assert sum(estimates) == pytest.approx(10 + 8 + 6 + 4 + 7 + 7)


def test_the_longest_shard_is_at_most_1_1_times_the_mean_ac_238_6():  # AC-238.6
    ids = [f"t::n{k:03d}" for k in range(80)]
    durations = {i: 1.0 + (k * 7 % 5) * 0.25 + (k % 4) * 0.25 for k, i in enumerate(ids)}   # 1.0 .. 2.75 s each
    shards, estimates = citests().split(ids, durations, 4)
    assert sorted(i for s in shards for i in s) == ids
    assert max(estimates) <= citests().BALANCE * (sum(estimates) / 4)
    assert sum(estimates) == pytest.approx(sum(durations.values()))


@pytest.mark.parametrize("durations", [None, {}], ids=["none", "empty"])
def test_without_recorded_durations_the_split_is_round_robin_ac_238_6(durations):  # AC-238.6
    ids = [f"t::{k:02d}" for k in range(10)]
    shards, estimates = citests().split(ids, durations, 4)
    assert estimates is None
    assert [sorted(s) for s in shards] == [[i for k, i in enumerate(ids) if k % 4 == n] for n in range(4)]


# ---------------------------------------------------------------- plugin: plan, quarantine, report (AC-238.4, .5, .6)

def test_a_shard_with_a_plan_splits_the_suite_by_duration_and_reports_it_ac_238_6(tmp_path):  # AC-238.6
    project = make_project(tmp_path, files=2, per_file=4)                    # 8 tests
    ids = all_ids(project)
    durations = dict(zip(ids, [10.0, 8.0, 7.0, 5.5, 4.0, 3.0, 2.5, 1.0]))
    plan = plan_file(tmp_path, durations=durations, quarantine={})
    want, estimates = lpt(durations, ids, 4)
    seen = []
    for i in range(1, 5):
        r, rep = shard(project, i, plan)
        assert r.returncode == 0, r.stdout + r.stderr
        data = json.loads(rep.read_text(encoding="utf-8"))
        assert data["shard"] == i and data["total"] == 4 and data["collected"] == ids
        assert sorted(data["ran"]) == sorted(want[i - 1])
        assert data["split"] == "duration" and data["estimate_s"] == pytest.approx(estimates[i - 1])
        assert data["notes"] == [] and data["quarantined"] == []
        assert set(data["durations"]) == set(data["ran"]) and all(v >= 0 for v in data["durations"].values())
        seen += data["ran"]
    assert sorted(seen) == ids                                                # AC-238.5: each test ran once


@pytest.mark.parametrize("plan_kind", ["no-durations", "no-plan-file"])
def test_without_durations_the_shard_splits_round_robin_and_says_so_ac_238_6(tmp_path, plan_kind):  # AC-238.6
    project = make_project(tmp_path, files=2, per_file=4)
    ids = all_ids(project)
    plan = (plan_file(tmp_path, durations=None, quarantine={}, notes=[NO_DURATIONS]) if plan_kind == "no-durations"
            else tmp_path / "missing-plan.json")
    r, rep = shard(project, 2, plan)
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert data["split"] == "round-robin" and data["estimate_s"] is None
    assert data["ran"] == expected(ids, 2, 4)
    assert NO_DURATIONS in data["notes"]


def test_a_shard_drops_the_quarantined_tests_and_splits_the_rest_ac_238_4(tmp_path):  # AC-238.4
    project = make_project(tmp_path, files=2, per_file=4)
    ids = all_ids(project)
    victim = ids[3]
    plan = plan_file(tmp_path, durations=None, quarantine={sig(victim): 1240}, notes=[NO_DURATIONS])
    rest = [x for x in ids if x != victim]
    ran = []
    for i in range(1, 5):
        r, rep = shard(project, i, plan)
        assert r.returncode == 0, r.stdout + r.stderr
        data = json.loads(rep.read_text(encoding="utf-8"))
        assert data["collected"] == ids                                       # the full collection, quarantine included
        assert data["quarantined"] == [victim] and data["quarantine_issues"] == {victim: 1240}
        assert data["ran"] == expected(rest, i, 4)
        ran += data["ran"]
    assert victim not in ran and sorted(ran) == rest


def test_the_quarantined_job_runs_only_the_quarantined_tests_as_shard_0_ac_238_4(tmp_path):  # AC-238.4
    project = make_project(tmp_path, files=2, per_file=4)
    ids = all_ids(project)
    victims = [ids[1], ids[6]]
    plan = plan_file(tmp_path, durations=None, quarantine={sig(victims[0]): 1240, sig(victims[1]): 1241}, notes=[NO_DURATIONS])
    report = project / "shard-q.json"
    r = run_pytest(project, "-q", "--quarantined", "--shard-plan", str(plan), "--shard-report", str(report))
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["shard"] == 0 and data["total"] == 4
    assert data["collected"] == ids and sorted(data["ran"]) == sorted(victims)
    assert data["quarantined"] == sorted(victims) and data["quarantine_issues"] == {victims[0]: 1240, victims[1]: 1241}


def test_the_quarantined_job_runs_nothing_for_an_empty_quarantine_ac_238_4(tmp_path):  # AC-238.4
    project = make_project(tmp_path, files=1, per_file=3)
    plan = plan_file(tmp_path, durations=None, quarantine={}, notes=[NO_DURATIONS])
    report = project / "shard-q.json"
    r = run_pytest(project, "-q", "--quarantined", "--shard-plan", str(plan), "--shard-report", str(report))
    assert r.returncode in (0, 5), r.stdout + r.stderr                         # pytest: 5 = no tests collected
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["shard"] == 0 and data["ran"] == [] and data["quarantined"] == []


def test_an_unreadable_quarantine_list_makes_every_test_blocking_ac_238_4(tmp_path):  # AC-238.4
    project = make_project(tmp_path, files=2, per_file=4)
    ids = all_ids(project)
    plan = plan_file(tmp_path, durations={i: 1.0 for i in ids}, quarantine=None, notes=[NO_QUARANTINE])
    ran = []
    for i in range(1, 5):
        r, rep = shard(project, i, plan)
        assert r.returncode == 0, r.stdout + r.stderr
        data = json.loads(rep.read_text(encoding="utf-8"))
        assert data["quarantined"] == [] and NO_QUARANTINE in data["notes"]
        ran += data["ran"]
    assert sorted(ran) == ids


def test_a_closed_issue_releases_the_test_into_a_shard_again_ac_238_4(tmp_path):  # AC-238.4
    project = make_project(tmp_path, files=1, per_file=4)
    ids = all_ids(project)
    victim = ids[0]
    for quarantine, expect_in_shard in (({sig(victim): 1240}, False), ({}, True)):    # the second run: the issue is closed
        plan = plan_file(tmp_path, durations=None, quarantine=quarantine, notes=[NO_DURATIONS])
        ran = []
        for i in range(1, 5):
            r, rep = shard(project, i, plan)
            assert r.returncode == 0, r.stdout + r.stderr
            ran += json.loads(rep.read_text(encoding="utf-8"))["ran"]
        assert (victim in ran) is expect_in_shard


def test_the_plan_split_is_the_same_under_xdist_ac_238_6(tmp_path):  # AC-238.6
    project = make_project(tmp_path, files=2, per_file=4)
    ids = all_ids(project)
    durations = dict(zip(ids, [10.0, 8.0, 7.0, 5.5, 4.0, 3.0, 2.5, 1.0]))
    victim = ids[7]
    plan = plan_file(tmp_path, durations=durations, quarantine={sig(victim): 5})
    rest = [x for x in ids if x != victim]
    want, estimates = lpt({k: v for k, v in durations.items() if k != victim}, rest, 4)
    r, rep = shard(project, 3, plan, "-n", "2")
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert sorted(data["ran"]) == sorted(want[2]) and data["split"] == "duration"
    assert data["estimate_s"] == pytest.approx(estimates[2]) and data["quarantined"] == [victim]


def test_the_quarantined_option_needs_a_plan_and_a_report_ac_238_4(tmp_path):  # AC-238.4
    project = make_project(tmp_path, files=1, per_file=2)
    for args in (["--quarantined"], ["--quarantined", "--shard-plan", str(plan_file(tmp_path, quarantine={}))]):
        r = run_pytest(project, "-q", *args)
        assert r.returncode == 4, r.stdout + r.stderr
        assert "unrecognized arguments" not in r.stdout + r.stderr, "the option must exist and refuse the missing companion"
        assert "--shard-plan" in r.stdout + r.stderr or "--shard-report" in r.stdout + r.stderr


def test_the_four_shards_and_the_quarantined_job_cover_the_suite_once_ac_238_5(tmp_path):  # AC-238.5
    project = make_project(tmp_path, files=3, per_file=4)
    ids = all_ids(project)
    victim = ids[5]
    plan = plan_file(tmp_path, durations={i: 1.0 + k % 3 for k, i in enumerate(ids)}, quarantine={sig(victim): 1240})
    reports = []
    for i in range(1, 5):
        r, rep = shard(project, i, plan)
        assert r.returncode == 0, r.stdout + r.stderr
        reports.append(rep)
    qrep = project / "shard-q.json"
    r = run_pytest(project, "-q", "--quarantined", "--shard-plan", str(plan), "--shard-report", str(qrep))
    assert r.returncode == 0, r.stdout + r.stderr
    check = subprocess.run([sys.executable, str(SCRIPTS / "check-shards.py"), *map(str, [qrep, *reports])], capture_output=True, text=True,
                           timeout=60)
    assert check.returncode == 0, check.stdout
    assert check.stdout.splitlines()[0] == "OK: 12 tests ran in exactly one of 4 shards or the quarantined tests job"
    broken = json.loads(reports[2].read_text(encoding="utf-8"))
    broken["ran"] = broken["ran"][1:]                                          # a test that ran nowhere
    write_json(reports[2], broken)
    check = subprocess.run([sys.executable, str(SCRIPTS / "check-shards.py"), *map(str, [qrep, *reports])], capture_output=True, text=True,
                           timeout=60)
    assert check.returncode == 1 and "ran in no shard" in check.stdout


# ---------------------------------------------------------------- plugin: failed tests are recorded (AC-238.1)

FAILING = (
    "import pytest\n\n"
    "def test_plain():\n    assert True\n\n"
    "def test_boom():\n    raise AssertionError('\\n'.join(f'line {n}' for n in range(100)))\n\n"
    "@pytest.fixture()\ndef broken():\n    raise RuntimeError('setup went wrong')\n\n"
    "def test_setup_error(broken):\n    assert True\n\n"
    "@pytest.fixture()\ndef bad_teardown():\n    yield\n    raise RuntimeError('teardown went wrong')\n\n"
    "def test_teardown_error(bad_teardown):\n    assert True\n\n"
    "@pytest.mark.timeout(1)\ndef test_hangs():\n    while True:\n        pass\n"       # spec 185: a timeout is a failure
)


def test_the_report_names_each_failed_test_with_the_last_40_lines_of_its_first_failure_ac_238_1(tmp_path):  # AC-238.1
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "conftest.py").write_text('pytest_plugins = ["sharding"]\n')
    (tmp_path / "test_fail.py").write_text(FAILING)
    plan = plan_file(tmp_path, durations=None, quarantine={}, notes=[NO_DURATIONS])
    report = tmp_path / "shard-1.json"
    r = run_pytest(tmp_path, "-q", "--shard", "1/1", "--shard-plan", str(plan), "--shard-report", str(report))
    assert r.returncode == 1, r.stdout + r.stderr
    failed = json.loads(report.read_text(encoding="utf-8"))["failed"]
    assert sorted(failed) == ["test_fail.py::test_boom", "test_fail.py::test_hangs", "test_fail.py::test_setup_error",
                              "test_fail.py::test_teardown_error"]
    assert "Timeout" in failed["test_fail.py::test_hangs"]
    boom = failed["test_fail.py::test_boom"].splitlines()
    assert len(boom) <= 40 and boom[-1].endswith("line 99")
    assert "setup went wrong" in failed["test_fail.py::test_setup_error"]
    assert "teardown went wrong" in failed["test_fail.py::test_teardown_error"]


def test_a_green_shard_reports_no_failed_tests_ac_238_1(tmp_path):  # AC-238.1
    project = make_project(tmp_path, files=1, per_file=3)
    plan = plan_file(tmp_path, durations=None, quarantine={}, notes=[NO_DURATIONS])
    r, rep = shard(project, 1, plan)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(rep.read_text(encoding="utf-8"))["failed"] == {}

