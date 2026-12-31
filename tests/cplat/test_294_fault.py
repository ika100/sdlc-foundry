"""Spec 294 acceptance tests: the fault check of the one-session path tries every fault it can (AC-294.1 to AC-294.3, AC-294.5).

Seams as in spec 267 and design.md "Seams": a real git repo with `scripts/cplat/` changed on a feature branch, `spec.repo_shape`
set to platform, `mutation.run_suite` and `mutation.clock` replaced. The fake suite reads the mutated file from the tree, answers
by what it finds there and advances a fake clock; no real suite is ever run, `mutation.run_tests` (today's path) fails the test.
`AC-294.6` (the repeated comparison on "safe edits") is a done-condition made by a person after the build: it has no automated test.
"""
import json

import pytest

import cplat
import mutation
from test_267_mutation_platform import UNITS, BASE, CHANGED, git, repo  # noqa: F401  (fixtures, helpers)

TEST_FILE = "tests/cplat/test_units.py"
OTHER = "scripts/cplat/other.py"


def never_run_tests(*a, **kw):
    pytest.fail("today's run_tests was called: the one-session path calls only mutation.run_suite")


class Fake:
    """The replaced `run_suite` and `clock`: green on the unmutated tree, a verdict from `decide` on a mutated one."""

    def __init__(self, monkeypatch, repo, sources=(UNITS,), base_secs=10, run_secs=100, decide=None, by=TEST_FILE):
        self.repo, self.now, self.calls = repo, 0.0, []
        self.base_secs, self.run_secs, self.by = base_secs, run_secs, by
        self.decide = decide or (lambda call: False)
        self.good = {p: (repo / p).read_text() for p in sources}
        monkeypatch.setattr(mutation, "run_tests", never_run_tests)
        monkeypatch.setattr(mutation, "run_suite", self.run, raising=False)
        monkeypatch.setattr(mutation, "clock", lambda: self.now)

    def run(self, root, files, timeout):
        texts = {p: (root / p).read_text() for p in self.good}
        mutated = [p for p in self.good if texts[p] != self.good[p]]
        call = {"files": list(files), "timeout": timeout, "mutated": mutated, "texts": texts, "text": texts.get(UNITS, "")}
        self.calls.append(call)
        secs = self.run_secs if mutated else self.base_secs
        if secs > timeout:                                           # the run is cut off by its timeout
            self.now += timeout
            call["result"] = None
            return None
        value = True if not mutated else self.decide(call)
        if value is None:                                            # a hang runs into its timeout
            self.now += timeout
            call["result"] = None
            return None
        self.now += secs
        call["result"] = value
        return mutation.SuiteRun(value, self.by if value is False else None)

    def runs(self):
        """The calls with a mutated tree, in order."""
        return [c for c in self.calls if c["mutated"]]

    def tried_texts(self):
        """The distinct mutated texts of the file, in the order they were first run."""
        out: list[str] = []
        for c in self.runs():
            if c["text"] not in out:
                out.append(c["text"])
        return out


def one_session(repo, **kw):
    return mutation.mutate(repo, "007", base="main", limit=20, budget=1800, all_tests=True, **kw)


def line(result):
    fn = getattr(mutation, "one_session_line", None)
    assert fn is not None, "mutation.one_session_line does not exist"
    return fn(result)


def many(repo, n=10, name=UNITS):
    """A changed source file with 3 possible faults per function (a comparison, a constant, a return value)."""
    (repo / name).write_text("".join(f"def f{i}(x):\n    return x > {i}\n" for i in range(1, n + 1)))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", f"many faults in {name}")


def weak_but_for(what):
    """A suite that is green (misses the fault) only for the fault whose mutated text has `what` in it."""
    return lambda call: what in call["text"]


# ---------------- AC-294.1: no maximum, the new lines ----------------

def test_no_maximum_applies_and_the_line_counts_every_fault_ac_294_1(repo, monkeypatch):  # AC-294.1
    many(repo, 10)                                                   # 30 possible faults
    fake = Fake(monkeypatch, repo, run_secs=1)
    r = one_session(repo)
    assert (r["selected"], r["tried"], r["caught"], r["survivors"]) == (30, 30, 30, [])
    assert len(fake.tried_texts()) == 30
    assert line(r) == "fault check: 30 of 30 faults tried, 30 caught"
    assert (repo / UNITS).read_text() == fake.good[UNITS]            # the working tree is as it was


def test_the_check_needs_no_test_that_names_a_criterion_ac_294_1(repo, monkeypatch):  # AC-294.1
    git(repo, "rm", "-q", TEST_FILE)
    git(repo, "commit", "-qm", "no test names a criterion")
    Fake(monkeypatch, repo)
    r = one_session(repo)
    assert r["status"] == "done" and r["tried"] == 3


def test_a_survivor_is_listed_and_the_score_does_not_stop_the_build_ac_294_1(repo, monkeypatch):  # AC-294.1
    Fake(monkeypatch, repo, decide=weak_but_for(">= 19"))
    r = one_session(repo)
    assert r["tried"] == r["selected"] == 3 and r["caught"] == 2
    assert r["survivors"] == [f"{UNITS}:2 18 → 19"]
    assert line(r) == "fault check: 3 of 3 faults tried, 2 caught"


def test_an_incomplete_check_counts_all_possible_faults_as_m_ac_294_1(repo, monkeypatch):  # AC-294.1
    many(repo, 10)
    fake = Fake(monkeypatch, repo, run_secs=100)                     # the time limit of 1,800 s ends it after about 17 faults
    r = one_session(repo)
    assert r["selected"] == 30 and 10 <= r["tried"] < 30
    assert r["caught"] == r["tried"] and len(fake.tried_texts()) == r["tried"]
    assert line(r) == f"fault check incomplete: {r['tried']} of 30 faults tried, {r['caught']} caught"
    assert fake.now <= 1800 + 1


def test_an_incomplete_check_tries_a_fault_in_every_changed_file_ac_294_1(repo, monkeypatch):  # AC-294.1
    many(repo, 5, UNITS)
    many(repo, 1, OTHER)
    # the baseline takes 400 s, so the limit of 1,800 s leaves room for two faults of 600 s (100 s of slack), never three
    fake = Fake(monkeypatch, repo, sources=(UNITS, OTHER), base_secs=400, run_secs=600)
    r = one_session(repo)
    assert r["tried"] == 2 and r["selected"] == 18
    assert {c["mutated"][0] for c in fake.runs()} == {UNITS, OTHER}
    assert line(r) == "fault check incomplete: 2 of 18 faults tried, 2 caught"


def test_red_tests_before_the_first_fault_make_n_zero_ac_294_1(repo, monkeypatch):  # AC-294.1
    fake = Fake(monkeypatch, repo)
    monkeypatch.setattr(mutation, "run_suite", lambda root, files, timeout: False, raising=False)
    r = one_session(repo)
    assert r["status"] == "error" and r["tried"] == 0 and r["caught"] == 0 and r["selected"] == 3
    assert line(r) == "fault check incomplete: 0 of 3 faults tried, 0 caught"
    assert fake.calls == [] and (repo / UNITS).read_text() == CHANGED


def test_without_a_changed_source_line_the_check_is_skipped_with_its_line_ac_294_1(repo, monkeypatch):  # AC-294.1
    (repo / UNITS).write_text(BASE)                                  # the feature changes only a prompt
    (repo / "plugins/component/prompt.md").write_text("two\n")
    git(repo, "commit", "-qam", "prompt only")
    fake = Fake(monkeypatch, repo)
    r = one_session(repo)
    assert fake.calls == []                                          # no suite is run for a check that has no fault
    assert r["status"] == "skipped" and r["reason"] == "no changed source line to mutate"
    assert hasattr(mutation, "run_suite") and hasattr(mutation, "SuiteRun")      # the seam of the one-session path (design.md)
    assert line(r) == "fault check skipped: no changed source line"


def test_the_flag_sets_1800_seconds_and_no_maximum_ac_294_1(repo, monkeypatch, capsys):  # AC-294.1
    many(repo, 10)
    Fake(monkeypatch, repo, run_secs=1)
    rc = cplat.main(["spec", "--repo", str(repo), "mutate", "007", "--base", "main", "--one-session", "--json"])
    out = capsys.readouterr().out
    assert rc == 0, out
    r = json.loads(out)
    assert r["budget"] == 1800 and r["selected"] == 30 and r["tried"] == 30


def test_the_flag_text_is_the_line_and_one_row_per_survivor_ac_294_1(repo, monkeypatch, capsys):  # AC-294.1
    Fake(monkeypatch, repo, decide=weak_but_for(">= 19"))
    rc = cplat.main(["spec", "--repo", str(repo), "mutate", "007", "--base", "main", "--one-session"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert out.splitlines()[0] == "fault check: 3 of 3 faults tried, 2 caught"
    assert f"- {UNITS}:2 18 → 19" in out.splitlines()


# ---------------- AC-294.2: as strict as before ----------------

def test_a_fault_is_a_survivor_only_after_the_whole_suite_passed_ac_294_2(repo, monkeypatch):  # AC-294.2
    (repo / "tests/cplat/test_reach.py").write_text("import units\n\n\ndef test_it():\n    assert units\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a test that reaches the module")

    def decide(call):
        if call["files"]:                                            # the tests that reach the file: green for every fault
            return True
        return ">= 19" in call["text"]                               # the whole suite: green only for the boundary fault
    fake = Fake(monkeypatch, repo, decide=decide)
    r = one_session(repo)
    assert r["survivors"] == [f"{UNITS}:2 18 → 19"] and (r["tried"], r["caught"]) == (3, 2)
    survivor_text = next(t for t in fake.tried_texts() if ">= 19" in t)
    assert [c["result"] for c in fake.runs() if c["text"] == survivor_text and not c["files"]] == [True]


def test_a_green_run_of_the_reaching_tests_alone_never_makes_a_survivor_ac_294_2(repo, monkeypatch):  # AC-294.2
    (repo / "tests/cplat/test_reach.py").write_text("import units\n\n\ndef test_it():\n    assert units\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a test that reaches the module")
    fake = Fake(monkeypatch, repo, decide=lambda call: True if call["files"] else False)   # the whole suite always catches
    r = one_session(repo)
    assert r["survivors"] == [] and (r["tried"], r["caught"]) == (3, 3)
    assert all(not f["result"] == "survivor" for f in r["faults"])
    assert any(c["files"] == [] for c in fake.runs())                # the whole suite was run for each fault that stage 1 passed


def test_a_hung_run_counts_as_caught_ac_294_2(repo, monkeypatch):  # AC-294.2
    Fake(monkeypatch, repo, decide=lambda call: None)                # every fault hangs to the full hang limit (no clock pressure)
    r = one_session(repo)
    assert (r["tried"], r["caught"], r["survivors"]) == (3, 3, [])
    assert all(f["by"] is None for f in r["faults"])                 # nothing names a test: the next round tries them again


def test_a_run_cut_off_by_the_time_limit_counts_as_not_tried_ac_294_2(repo, monkeypatch):  # AC-294.2
    fake = Fake(monkeypatch, repo, base_secs=1700, run_secs=1000)    # 100 s are left after the baseline; a fault needs 1,000 s
    r = one_session(repo)
    assert (r["selected"], r["tried"], r["caught"], r["survivors"]) == (3, 0, 0, [])
    assert [f["result"] for f in r["faults"]] == ["untried"] * 3
    assert line(r) == "fault check incomplete: 0 of 3 faults tried, 0 caught"
    assert (repo / UNITS).read_text() == fake.good[UNITS]


def test_the_hang_limit_follows_the_baseline_of_the_suite_ac_294_2(repo, monkeypatch):  # AC-294.2
    fake = Fake(monkeypatch, repo, base_secs=200, run_secs=300)      # a suite slower than 120 s: its faults must not look hung
    r = one_session(repo)
    assert (r["tried"], r["caught"]) == (3, 3)
    assert {c["timeout"] for c in fake.runs()} == {400}              # max(120, 2 x 200)
    quick = Fake(monkeypatch, repo, base_secs=10, run_secs=10)
    one_session(repo)
    assert {c["timeout"] for c in quick.runs()} == {120}


# ---------------- AC-294.3: later rounds ----------------

def first_round(repo, monkeypatch, **kw):
    """Round 1 with a suite that misses the boundary fault; the record of its faults and the commit it ran at."""
    fake = Fake(monkeypatch, repo, decide=weak_but_for(">= 19"), **kw)
    r = one_session(repo)
    assert r["survivors"] == [f"{UNITS}:2 18 → 19"] and all(f["by"] == TEST_FILE for f in r["faults"] if f["result"] == "caught")
    return r, {"commit": git(repo, "rev-parse", "HEAD"), "faults": r["faults"]}, fake


def commit_file(repo, name, text, mode="w"):
    p = repo / name
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open(mode) as f:
        f.write(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", f"change {name}")


def test_the_survivors_of_the_earlier_round_are_tried_first_ac_294_3(repo, monkeypatch):  # AC-294.3
    r1, prior, _ = first_round(repo, monkeypatch)
    commit_file(repo, "docs/note.md", "unrelated\n")
    fake = Fake(monkeypatch, repo)                                   # the tests are better now: every fault is caught
    r = one_session(repo, prior=prior)
    assert ">= 19" in fake.tried_texts()[0]
    assert r["survivors"] == []


def test_a_catch_is_taken_over_when_nothing_it_depends_on_changed_ac_294_3(repo, monkeypatch):  # AC-294.3
    r1, prior, _ = first_round(repo, monkeypatch)
    commit_file(repo, "docs/note.md", "unrelated\n")
    fake = Fake(monkeypatch, repo)
    r = one_session(repo, prior=prior)
    assert len(fake.tried_texts()) == 1 and ">= 19" in fake.tried_texts()[0]      # only the earlier survivor is tried again
    assert (r["selected"], r["tried"], r["caught"], r["carried"]) == (3, 3, 3, 2)
    assert line(r) == "fault check: 3 of 3 faults tried, 3 caught (2 from an earlier round)"
    assert sorted(f["carried"] for f in r["faults"]) == [False, True, True]


@pytest.mark.parametrize("what", ["the fault's source file", "the test file that caught it", "a shared test setup file"])
def test_every_other_fault_is_tried_again_ac_294_3(repo, monkeypatch, what):  # AC-294.3
    r1, prior, _ = first_round(repo, monkeypatch)
    if what == "the fault's source file":
        commit_file(repo, UNITS, "# touched\n", mode="a")
    elif what == "the test file that caught it":
        commit_file(repo, TEST_FILE, "# touched\n", mode="a")
    else:
        commit_file(repo, "tests/cplat/conftest.py", "# shared setup\n")
    fake = Fake(monkeypatch, repo)
    r = one_session(repo, prior=prior)
    assert len(fake.tried_texts()) == 3, what
    assert (r["tried"], r["caught"], r["carried"]) == (3, 3, 0)
    assert line(r) == "fault check: 3 of 3 faults tried, 3 caught"


def test_a_moved_line_is_found_again_by_more_than_its_line_number_ac_294_3(repo, monkeypatch):  # AC-294.3
    r1, prior, _ = first_round(repo, monkeypatch)
    before = next(f for f in r1["faults"] if f["result"] == "survivor")
    commit_file(repo, UNITS, "# a new first line\n" + CHANGED)       # every line moves down by one
    fake = Fake(monkeypatch, repo)
    r = one_session(repo, prior=prior)
    assert ">= 19" in fake.tried_texts()[0]                          # still the first one tried
    after = next(f for f in r["faults"] if f["what"] == "18 → 19")
    assert after["key"] == before["key"] and after["line"] == before["line"] + 1


def test_an_earlier_survivor_not_reached_stays_marked_ac_294_3(repo, monkeypatch):  # AC-294.3
    r1, prior, _ = first_round(repo, monkeypatch)
    commit_file(repo, "docs/note.md", "unrelated\n")
    fake = Fake(monkeypatch, repo, base_secs=1750, run_secs=1000)    # the baseline leaves 50 s: no fault can be tried
    r = one_session(repo, prior=prior)
    assert [c for c in fake.runs() if c["result"] is not None] == []
    assert r["survivors"] == [f"{UNITS}:2 18 → 19"]
    survivor = next(f for f in r["faults"] if f["what"] == "18 → 19")
    assert survivor["result"] == "survivor" and survivor["not_tried_again"] is True
    assert (r["tried"], r["caught"], r["carried"]) == (2, 2, 2)      # n counts the two taken over, not the survivor
    assert line(r) == "fault check incomplete: 2 of 3 faults tried, 2 caught (2 from an earlier round)"


# ---------------- AC-294.5: today's path is as before (guard) ----------------

def today_suite(monkeypatch, repo):
    """Today's `run_tests`, replaced: green on the unmutated tree, red on a mutated one; the one-session seam must stay unused."""
    good, seen = (repo / UNITS).read_text(), []

    def run_tests(root, files, timeout=None):
        seen.append(list(files))
        return (root / UNITS).read_text() == good
    monkeypatch.setattr(mutation, "run_tests", run_tests)
    monkeypatch.setattr(mutation, "run_suite", lambda *a, **kw: pytest.fail("run_suite is the one-session seam"), raising=False)
    return seen


def test_today_s_path_keeps_its_maximum_of_20_faults_and_its_traced_tests_ac_294_5(repo, monkeypatch):  # AC-294.5
    many(repo, 10)
    seen = today_suite(monkeypatch, repo)
    r = mutation.mutate(repo, "007", base="main")
    assert r["mutants"] == 20 and r["tested"] == 20 and r["budget"] == 90
    assert seen and all(files == [TEST_FILE] for files in seen)


def test_spec_mutate_without_the_flag_has_its_defaults_ac_294_5(repo, monkeypatch, capsys):  # AC-294.5
    many(repo, 10)
    today_suite(monkeypatch, repo)
    rc = cplat.main(["spec", "--repo", str(repo), "mutate", "007", "--base", "main", "--json"])
    out = capsys.readouterr().out
    assert rc == 0, out
    r = json.loads(out)
    assert r["budget"] == 90 and r["mutants"] == 20 and "faults" not in r
