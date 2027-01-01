"""Spec 286 acceptance tests: the pure trial maths shared by `--repeat` and the eval gate (`bench_trials`).

AC-286.6 (the `--repeat` summary line), AC-286.8 (pass^K / pass@K lines and the zero hint), AC-286.9 (median, spread and the
token verdict for K > 1). No seams: the module is pure."""
import re

import pytest


class Lazy:
    """The module, imported at the first attribute access, so that a missing module fails the test and not its setup."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, attr):
        import importlib
        return getattr(importlib.import_module(self._name), attr)


@pytest.fixture()
def bt():
    return Lazy("bench_trials")


def rec(rid, ended=None, started=None, outcome="done"):
    r = {"run_id": rid, "outcome": outcome}
    if ended:
        r["ended_at"] = ended
    if started:
        r["started_at"] = started
    return r


def plain(text):
    """Without the thousands separators; the commas between words stay."""
    return re.sub(r"(?<=\d),(?=\d{3})", "", text)


# ---------------- newest ----------------

def test_newest_takes_the_k_latest_by_ended_at_then_started_at_ac_286_8(bt):  # AC-286.8
    recs = [rec("a", ended="2026-12-01T10:00:00Z"), rec("b", ended="2026-12-03T10:00:00Z"),
            rec("c", started="2026-12-02T10:00:00Z"), rec("d", ended="2026-12-04T10:00:00Z")]
    assert [r["run_id"] for r in bt.newest(recs, 3)] == ["d", "b", "c"]
    assert [r["run_id"] for r in bt.newest(recs, 9)] == ["d", "b", "c", "a"]
    assert bt.newest([], 3) == []


# ---------------- spread ----------------

def test_spread_is_median_low_high_ac_286_9(bt):  # AC-286.9
    assert bt.spread([1_200_000, 1_000_000, 1_500_000]) == (1_200_000, 1_000_000, 1_500_000)
    assert bt.spread([700]) == (700, 700, 700)
    assert bt.spread([1000, 2000, 3000, 5000]) == (2500, 1000, 5000)
    assert bt.spread([]) is None


# ---------------- Judged ----------------

def test_judged_pass_all_needs_k_runs_all_done_ac_286_8(bt):  # AC-286.8
    j = bt.Judged("build", 3, ["r3", "r2", "r1"], ["done", "done", "done"], [1, 2, 3])
    assert (j.passed, j.pass_all, j.pass_any) == (3, True, True)
    j = bt.Judged("build", 3, ["r3", "r2", "r1"], ["done", "failed", "done"], [1, 2, 3])
    assert (j.passed, j.pass_all, j.pass_any) == (2, False, True)
    j = bt.Judged("build", 3, ["r3", "r2", "r1"], ["failed", "failed", "escalated"], [])
    assert (j.passed, j.pass_all, j.pass_any) == (0, False, False)


def test_judged_with_fewer_than_k_runs_never_passes_all_ac_286_8(bt):  # AC-286.8
    j = bt.Judged("build", 3, ["r2", "r1"], ["done", "done"], [1, 2])
    assert j.passed == 2 and j.pass_all is False and j.pass_any is True


# ---------------- lines ----------------

def test_summary_line_all_passed_ac_286_8(bt):  # AC-286.8
    j = bt.Judged("quick-task", 3, ["r3", "r2", "r1"], ["done"] * 3, [])
    assert bt.summary_line(j) == "quick-task: pass^3 yes, pass@3 yes (3 of 3 passed; runs r3, r2, r1)"


def test_summary_line_some_and_none_passed_ac_286_8(bt):  # AC-286.8
    j = bt.Judged("build", 3, ["r3", "r2", "r1"], ["done", "failed", "done"], [])
    assert bt.summary_line(j) == "build: pass^3 no, pass@3 yes (2 of 3 passed; runs r3, r2, r1)"
    j = bt.Judged("build", 3, ["r3", "r2", "r1"], ["failed"] * 3, [])
    assert bt.summary_line(j) == "build: pass^3 no, pass@3 no (0 of 3 passed; runs r3, r2, r1)"


def test_zero_hint_names_the_reference_check_ac_286_8(bt):  # AC-286.8
    assert bt.zero_hint("build", 3) == "0 of 3 passed: check the task with cplat platform runs benchmark build --check-reference"


def test_repeat_line_all_passed_ac_286_6(bt):  # AC-286.6
    line = plain(bt.repeat_line("quick-task", ["done", "done", "done"], [1000, 2000, 3000]))
    assert line == "benchmark quick-task x3: pass^3 yes, pass@3 yes, 3 of 3 runs passed; tokens median 2000 (spread 1000 to 3000)"


def test_repeat_line_one_failed_and_all_failed_ac_286_6(bt):  # AC-286.6
    line = plain(bt.repeat_line("build", ["done", "failed", "done"], [3000, 1000, 2000]))
    assert line.startswith("benchmark build x3: pass^3 no, pass@3 yes, 2 of 3 runs passed; tokens median 2000")
    line = plain(bt.repeat_line("ship", ["failed", "failed"], [10, 20]))
    assert line.startswith("benchmark ship x2: pass^2 no, pass@2 no, 0 of 2 runs passed; tokens median ")
    line = plain(bt.repeat_line("ship", ["done"], [500]))
    assert line.startswith("benchmark ship x1: pass^1 yes, pass@1 yes, 1 of 1 runs passed; tokens median 500 (spread 500 to 500)")


# ---------------- token_change ----------------

def test_a_median_above_1_5x_and_outside_the_spread_fails_ac_286_9(bt):  # AC-286.9
    change = bt.token_change([2_000_000, 2_100_000, 2_050_000], [1_000_000, 1_050_000, 1_020_000])
    assert change.fail is True
    assert change.mine == (2_050_000, 2_000_000, 2_100_000) and change.ref == (1_020_000, 1_000_000, 1_050_000)
    assert "+" in change.line and "%" in change.line


def test_a_median_above_1_5x_within_the_larger_spread_is_noise_ac_286_9(bt):  # AC-286.9
    # medians 1.6M vs 1.0M (1.6x) but the runs spread 0.7M to 2.4M: the 0.6M difference is inside the 1.7M spread
    change = bt.token_change([700_000, 1_600_000, 2_400_000], [900_000, 1_000_000, 1_100_000])
    assert change.fail is False
    assert plain(change.line).endswith("no change")


def test_a_median_within_1_5x_does_not_fail_even_with_tight_spread_ac_286_9(bt):  # AC-286.9
    change = bt.token_change([1_300_000, 1_310_000, 1_320_000], [1_000_000, 1_001_000, 1_002_000])
    assert change.fail is False
    assert "+" in plain(change.line) and "no change" not in change.line


def test_a_lower_median_prints_the_decrease_ac_286_9(bt):  # AC-286.9
    change = bt.token_change([500_000, 510_000, 520_000], [1_000_000, 1_001_000, 1_002_000])
    assert change.fail is False and "-" in change.line.split(":")[-1] and "%" in change.line


def test_the_limit_is_a_parameter_ac_286_9(bt):  # AC-286.9
    mine, ref = [1_300_000, 1_310_000, 1_320_000], [1_000_000, 1_001_000, 1_002_000]
    assert bt.token_change(mine, ref).fail is False
    assert bt.token_change(mine, ref, limit=1.2).fail is True


def test_no_ref_runs_means_no_baseline_and_no_failure_ac_286_9(bt):  # AC-286.9
    change = bt.token_change([1_000_000, 1_200_000, 1_100_000], [])
    assert change.fail is False and change.ref is None and change.mine == (1_100_000, 1_000_000, 1_200_000)
    assert plain(change.line) == "tokens: median 1100000 (1000000 to 1200000); no baseline runs"


def test_no_own_tokens_never_fails_ac_286_9(bt):  # AC-286.9
    change = bt.token_change([], [1_000_000])
    assert change.fail is False and change.mine is None


def test_a_median_exactly_1_5x_the_ref_does_not_fail_ac_286_9(bt):  # AC-286.9
    change = bt.token_change([1_450_000, 1_500_000, 1_550_000], [1_000_000, 1_000_000, 1_000_000])
    assert change.mine == (1_500_000, 1_450_000, 1_550_000) and change.fail is False


def test_a_difference_exactly_the_larger_spread_does_not_fail_ac_286_9(bt):  # AC-286.9
    # medians 1.6M vs 1.0M (above 1.5x); the difference 0.6M equals the larger spread (1.2M to 1.8M)
    change = bt.token_change([1_200_000, 1_600_000, 1_800_000], [1_000_000, 1_000_000, 1_000_000])
    assert change.mine == (1_600_000, 1_200_000, 1_800_000) and change.fail is False
