"""Unit tests of `faultcheck.run`: the two stages, the hang limit, the time limit (spec 294, AC-294.1 to AC-294.3).

The suite is replaced through `mutation.run_suite` and `mutation.clock`; nothing real runs.
"""
import faultcheck
import mutation
from test_267_mutation_platform import UNITS, git, repo  # noqa: F401  (fixtures, helpers)

REACH = "tests/cplat/test_reach.py"


class Suite:
    """Replaced `run_suite` and `clock`: `stage1` and `stage2` give the outcome of a mutated run (True green, False red, None hang)."""

    def __init__(self, monkeypatch, repo, stage1=False, stage2=False, base_secs=10, run_secs=10, reach=True):
        self.repo, self.now, self.calls = repo, 0.0, []
        self.stage1, self.stage2, self.base_secs, self.run_secs = stage1, stage2, base_secs, run_secs
        self.good = (repo / UNITS).read_text()
        if reach:
            (repo / REACH).write_text("import units\n\n\ndef test_it():\n    assert units\n")
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "a test that reaches the module")
        monkeypatch.setattr(mutation, "run_suite", self.run)
        monkeypatch.setattr(mutation, "clock", lambda: self.now)

    def run(self, root, files, timeout):
        mutated = (root / UNITS).read_text() != self.good
        secs = self.run_secs if mutated else self.base_secs
        outcome = (self.stage1 if files else self.stage2) if mutated else True
        self.calls.append({"files": list(files), "timeout": timeout, "mutated": mutated})
        if secs > timeout or outcome is None:
            self.now += timeout
            return None
        self.now += secs
        return mutation.SuiteRun(outcome, "tests/cplat/test_x.py" if outcome is False else None)

    def mutated(self):
        return [c for c in self.calls if c["mutated"]]


def go(repo, budget=1800, prior=None):
    return mutation.mutate(repo, "007", base="main", all_tests=True, budget=budget, prior=prior)


def test_stage_one_caught_needs_no_whole_suite(repo, monkeypatch):  # AC-294.2
    suite = Suite(monkeypatch, repo, stage1=False)
    r = go(repo)
    assert (r["tried"], r["caught"], r["survivors"]) == (3, 3, [])
    assert all(c["files"] == [REACH] for c in suite.mutated())
    assert {f["by"] for f in r["faults"]} == {"tests/cplat/test_x.py"}


def test_stage_one_green_stage_two_red_is_caught_with_its_test(repo, monkeypatch):  # AC-294.2
    suite = Suite(monkeypatch, repo, stage1=True, stage2=False)
    r = go(repo)
    assert (r["tried"], r["caught"]) == (3, 3)
    assert [c["files"] for c in suite.mutated()] == [[REACH], []] * 3
    assert all(f["by"] == "tests/cplat/test_x.py" for f in r["faults"])


def test_both_stages_green_is_a_survivor(repo, monkeypatch):  # AC-294.2
    Suite(monkeypatch, repo, stage1=True, stage2=True)
    r = go(repo)
    assert (r["tried"], r["caught"]) == (3, 0) and len(r["survivors"]) == 3
    assert {f["result"] for f in r["faults"]} == {"survivor"}


def test_a_hang_at_the_hang_limit_is_caught_without_a_test(repo, monkeypatch):  # AC-294.2
    Suite(monkeypatch, repo, stage1=None)
    r = go(repo)
    assert (r["tried"], r["caught"]) == (3, 3)
    assert [f["by"] for f in r["faults"]] == [None] * 3


def test_a_cut_off_at_the_time_limit_is_not_tried(repo, monkeypatch):  # AC-294.2
    suite = Suite(monkeypatch, repo, base_secs=1700, run_secs=1000)
    r = go(repo)
    assert (r["selected"], r["tried"], r["caught"]) == (3, 0, 0)
    assert [f["result"] for f in r["faults"]] == ["untried"] * 3
    assert len(suite.mutated()) == 1                       # the first cut-off ends the round
    assert (repo / UNITS).read_text() == suite.good


def test_after_a_hung_fault_the_remaining_time_is_still_used(repo, monkeypatch):  # AC-294.1
    suite = Suite(monkeypatch, repo, stage1=True, stage2=True, run_secs=1)
    plain = suite.run

    def run(root, files, timeout):
        if (root / UNITS).read_text() != suite.good and not suite.mutated():
            suite.calls.append({"files": list(files), "timeout": timeout, "mutated": True})
            suite.now += timeout                           # the first fault hangs for the whole hang limit
            return None
        return plain(root, files, timeout)

    monkeypatch.setattr(mutation, "run_suite", run)
    r = go(repo, budget=200)                               # 10 s baseline + 120 s hang leave 70 s: less than the hang limit
    assert (r["selected"], r["tried"], r["caught"]) == (3, 3, 1)
    assert [f["result"] for f in r["faults"]].count("untried") == 0


def test_a_200_second_baseline_gives_a_400_second_hang_limit(repo, monkeypatch):  # AC-294.2
    suite = Suite(monkeypatch, repo, base_secs=200, run_secs=300)
    r = go(repo)
    assert r["hang"] == 400 and r["baseline_seconds"] == 200
    assert {c["timeout"] for c in suite.mutated()} == {400}


def test_more_than_20_faults_are_all_tried(repo, monkeypatch):  # AC-294.1
    (repo / UNITS).write_text("".join(f"def f{i}(x):\n    return x > {i}\n" for i in range(1, 12)))
    git(repo, "commit", "-qam", "many")
    suite = Suite(monkeypatch, repo, run_secs=1)
    r = go(repo)
    assert (r["selected"], r["tried"], r["caught"]) == (33, 33, 33)
    assert len(suite.mutated()) == 33
    assert faultcheck.line(r) == "fault check: 33 of 33 faults tried, 33 caught"


def test_an_earlier_survivor_not_reached_is_marked_not_tried_again(repo, monkeypatch):  # AC-294.3
    Suite(monkeypatch, repo, stage1=True, stage2=True)
    prior = {"commit": git(repo, "rev-parse", "HEAD"), "faults": go(repo)["faults"]}
    suite = Suite(monkeypatch, repo, base_secs=1750, run_secs=1000, reach=False)
    r = go(repo, prior=prior)
    assert suite.mutated() and all(f["result"] == "survivor" and f["not_tried_again"] for f in r["faults"])
    assert (r["tried"], r["caught"]) == (0, 0) and len(r["survivors"]) == 3
