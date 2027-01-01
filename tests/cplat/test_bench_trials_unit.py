"""Unit tests of the pure trial maths in bench_trials (spec 286 t3)."""
import bench_trials as bt


def judged(outcomes, k=3):
    return bt.Judged("build", k, [f"r{i}" for i in range(len(outcomes), 0, -1)], outcomes, [])


def test_pass_all_and_any_for_all_some_none_and_too_few_records():
    assert (judged(["done"] * 3).pass_all, judged(["done"] * 3).pass_any) == (True, True)
    assert (judged(["done", "failed", "done"]).pass_all, judged(["done", "failed", "done"]).pass_any) == (False, True)
    assert (judged(["failed"] * 3).pass_all, judged(["failed"] * 3).pass_any) == (False, False)
    few = judged(["done", "done"])
    assert (few.passed, few.pass_all, few.pass_any) == (2, False, True)


def test_newest_prefers_ended_at_and_falls_back_to_started_at():
    recs = [{"run_id": "a", "started_at": "2026-01-01"}, {"run_id": "b", "ended_at": "2026-01-02"}]
    assert [r["run_id"] for r in bt.newest(recs, 1)] == ["b"]
    assert [r["run_id"] for r in bt.newest(recs, 5)] == ["b", "a"]


def test_spread_for_one_several_and_no_values():
    assert bt.spread([5]) == (5, 5, 5)
    assert bt.spread([3, 1, 2]) == (2, 1, 3)
    assert bt.spread([1, 2]) == (2, 1, 2)  # median 1.5 rounds to int
    assert bt.spread([]) is None


def test_lines():
    assert bt.summary_line(judged(["done", "failed", "failed"])) == "build: pass^3 no, pass@3 yes (1 of 3 passed; runs r3, r2, r1)"
    assert bt.zero_hint("ship", 2).startswith("0 of 2 passed: check the task")
    assert bt.repeat_line("build", ["done", "failed"], []) == (
        "benchmark build x2: pass^2 no, pass@2 yes, 1 of 2 runs passed; tokens none")


def test_token_change_branches():
    big = bt.token_change([200, 210, 205], [100, 105, 102])
    assert big.fail and "+" in big.line
    noisy = bt.token_change([70, 160, 240], [90, 100, 110])
    assert not noisy.fail and noisy.line.endswith("no change")
    lower = bt.token_change([50, 51, 52], [100, 101, 102])
    assert not lower.fail and "-" in lower.line.split(": ")[-1]
    none = bt.token_change([100], [])
    assert not none.fail and none.ref is None and none.line.endswith("no baseline runs")
    assert not bt.token_change([], [100]).fail
