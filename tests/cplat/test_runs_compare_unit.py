"""Unit tests of `cplat platform runs compare` (spec 291, t13) with every seam faked: `compare_session.run` (git, gh), `compare_grade.
check_reference`, `compare_session.start_rev`, `runs_compare.run_one` (one run), `runs_compare.interactive`, the store and the clock.
No session starts and nothing touches the network. The acceptance tests (test_291_compare_command_acceptance.py) cover the run itself."""
import dataclasses
import datetime as dt
import hashlib
import json

import pytest

import compare_grade
import compare_session
import compare_tasks
import core
import runs
import runs_compare
from test_runs import clock, mem, store  # noqa: F401  (fixtures)

MODEL = "claude-opus-5-5"
TASKS = ("build", "due-dates", "existing-change")
SETUPS = ("plain", "light", "full")
TREE = compare_tasks.load("build")[0].sample["tree"]
TRIAL = ["--trial", "build", "--model", MODEL]


class World:
    """Answers of git and gh, and of the reference check."""

    def __init__(self):
        self.log: list[list[str]] = []
        self.private = True
        self.dirty = ""
        self.tree = TREE
        self.reference = (True, "ok")

    def run(self, cmd, cwd=None, timeout=None):
        cmd = [str(c) for c in cmd]
        self.log.append(cmd)
        if cmd[:3] == ["gh", "repo", "view"]:
            return 0, json.dumps({"visibility": "PRIVATE" if self.private else "PUBLIC", "description": "A small todo service"}), ""
        if cmd[0] == "gh" and "api" in cmd and "tree" in " ".join(cmd):
            return 0, self.tree + "\n", ""
        if cmd[0] == "gh":
            return 0, "[]", ""
        if cmd[:2] == ["git", "status"]:
            return 0, self.dirty, ""
        if cmd[:2] == ["git", "show"]:
            return 0, json.dumps({"permissions": {"allow": ["Bash(git *)"]}}), ""
        return 0, "", ""

    def started(self):
        return [c for c in self.log if c[:2] in (["git", "clone"], ["git", "push"])]


@pytest.fixture()
def world(monkeypatch, store, clock):  # noqa: F811
    w = World()
    monkeypatch.setattr(compare_session, "run", w.run)
    monkeypatch.setattr(compare_session, "start_rev", lambda task, setup="plain": hashlib.sha1(f"rev-{task.name}".encode()).hexdigest())
    monkeypatch.setattr(compare_grade, "check_reference", lambda *a, **k: w.reference)
    monkeypatch.setattr(runs_compare, "interactive", lambda: False)
    return w


class Calls(list):
    """The runs `run_one` was asked for; the fake writes a comparison record per call, shaped by these attributes."""
    valid = True
    passed = True
    cost = 1.0


@pytest.fixture()
def calls(monkeypatch):
    c = Calls()

    def fake(ctx, task, setup, rnd):
        c.append((ctx.cid, task.name, setup, rnd, ctx.trial))
        return write(ctx.cid, task.name, setup, rnd, trial=ctx.trial, valid=c.valid, passed=c.passed, cost=c.cost)
    monkeypatch.setattr(runs_compare, "run_one", fake)
    return c


def advance(clock):
    clock.now += dt.timedelta(minutes=1)


def write(cid, name, setup, rnd, *, trial=False, valid=True, passed=True, cost=1.0, model=MODEL):
    task = compare_tasks.load(name)[0]
    grade = {"passed": 4 if passed else 3, "total": 4, "failing": [] if passed else ["test_x"],
             "failures": [] if passed else [{"name": "test_x", "output": "boom"}], "commit": "c" * 40, "error": None}
    bench = {"comparison": cid, "trial": trial, "task": name, "setup": setup, "round": rnd, "model": model,
             "sample": {"repo": task.sample["repo"], "start_rev": compare_session.start_rev(task, setup), "files_of": None, "adoption_rev": None},
             "statement_sha": compare_tasks.statement_sha(task), "hidden_tests_sha": compare_tasks.hidden_tests_sha(task),
             "valid": valid, "invalid": None if valid else "network", "pr": {"number": 7, "head": "b" * 40}, "grade": grade,
             "loaded": {"model_ids": {"main": model, "subagents": {}}}, "person_needed": "no", "person_reason": None,
             "minutes": 5.0, "cost_usd": cost, "tokens": 1000, "prices_taken": "2026-11-21", "platform": {"commit": "abc1234"}}
    rid = runs.start("comparison", repo="ika100-demo/todo-service", mode="headless")
    runs.finish(rid, "done" if valid and passed else "failed", fields={"benchmark": bench})
    return bench


def qualify(clock, cid="c1", names=TASKS, cost=1.0):
    """Three trial runs per task (the first one fails a test) and a confirmation."""
    for name in names:
        for i in (1, 2, 3):
            advance(clock)
            write(cid, name, "plain", i, trial=True, passed=i != 1, cost=cost)
        task = compare_tasks.load(name)[0]
        runs.followup(cid, "comparison-confirm", {"task": name, "answer": "yes", "model": MODEL, "sample_rev": compare_session.start_rev(task),
                                                  "statement_sha": compare_tasks.statement_sha(task),
                                                  "hidden_tests_sha": compare_tasks.hidden_tests_sha(task), "failed_tests": ["test_x"],
                                                  "trial_runs": []})


def stored_files(mem):
    return [json.loads(t) for _, t in sorted(mem.files.items())]


def records(mem):
    return [r for r in stored_files(mem) if r.get("kind") == "comparison"]


def followups_of(mem, kind):
    return [r for r in stored_files(mem) if r.get("followup") == kind]


def cli(capsys, *argv):
    rc = runs_compare.main(list(argv))
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


# ---- refusals: each line, and their order ----------------------------------------------------------------------------------------

def unqualified(w, mem):
    pass


def dirty(w, mem):
    w.dirty = " M plugins/x\n"


def public_store(w, mem):
    mem.vis = "public"


def public_sample(w, mem):
    w.private = False


def wrong_tree(w, mem):
    w.tree = "0" * 40


def failing_reference(w, mem):
    w.reference = (False, "build: reference 0 of 1 passed")


# (id, argv, what to break, the line that must be printed)
LINES = [
    ("max-cost", ["--model", MODEL, "--max-cost", "120.5"], unqualified, "refused: --max-cost 120.5 is above the limit of USD 120"),
    ("price", ["--model", "claude-opus-5-6"], unqualified, "refused: no price for claude-opus-5-6 in prices.json (prices of "),
    ("plugins", TRIAL, dirty, "refused: plugins/ has uncommitted changes"),
    ("public store", TRIAL, public_store, "refused: run store acme/runs is not private"),
    ("public sample", TRIAL, public_sample, "refused: sample repo ika100-demo/todo-service of build is not private"),
    ("tree", TRIAL, wrong_tree, "refused: sample repo ika100-demo/todo-service: its root commit does not hold the files of 136a96f"),
    ("reference", TRIAL, failing_reference, "refused: reference check of build failed: build: reference 0 of 1 passed"),
    ("no qualified task", ["--model", MODEL], unqualified,
     "refused: exactly three qualified tasks are needed, 0 are\nbuild: not qualified: 0 of 3 valid trial runs\n"),
]


@pytest.mark.parametrize("argv,breaks,line", [c[1:] for c in LINES], ids=[c[0] for c in LINES])
def test_each_refusal_prints_its_line_exits_1_and_starts_nothing(world, mem, capsys, calls, argv, breaks, line):
    breaks(world, mem)
    rc, out = cli(capsys, *argv)
    assert rc == 1 and line in out
    assert list(calls) == [] and world.started() == []


def test_no_run_store_is_refused_with_its_line(world, capsys, calls, monkeypatch):
    monkeypatch.delenv("CPLAT_RUNS_REPO")
    rc, out = cli(capsys, *TRIAL)
    assert rc == 1 and "refused: no run store configured (CPLAT_RUNS_REPO is not set)" in out and list(calls) == []


def test_refusals_come_in_the_designs_order(world, mem, capsys, monkeypatch):
    """Every problem at once: each run names the first one in the table, then that one is mended."""
    monkeypatch.delenv("CPLAT_RUNS_REPO")
    dirty(world, mem)
    public_sample(world, mem)
    wrong_tree(world, mem)
    failing_reference(world, mem)
    argv = ["--trial", "build", "--model", "claude-opus-5-6", "--max-cost", "999"]
    seen = []
    for step in range(7):
        rc, out = cli(capsys, *argv)
        assert rc == 1
        seen.append(out.splitlines()[0])
        if step == 0:
            argv = argv[:-2]
        elif step == 1:
            argv[argv.index("claude-opus-5-6")] = MODEL
        elif step == 2:
            world.dirty = ""
        elif step == 3:
            monkeypatch.setenv("CPLAT_RUNS_REPO", mem.slug)
        elif step == 4:
            world.private = True
        elif step == 5:
            world.tree = TREE
    assert [s.split(" ")[1] for s in seen] == ["--max-cost", "no", "plugins/", "no", "sample", "sample", "reference"]
    assert seen[3].startswith("refused: no run store configured")
    assert "its root commit" in seen[5]


def test_a_second_command_is_refused_while_the_lock_is_held(world, capsys, calls):
    with runs_compare._lock(True):
        rc, out = cli(capsys, *TRIAL)
    assert rc == 1 and "another comparison command is running (pid " in out and list(calls) == []


def test_a_dry_run_takes_no_lock_and_makes_no_reference_check(world, capsys, calls):
    world.reference = (False, "x")
    with runs_compare._lock(True):
        rc, out = cli(capsys, *TRIAL, "--dry-run")
    assert rc == 0 and [ln for ln in out.splitlines() if ln.startswith("trial run ")] == [f"trial run {i} of 3: build plain" for i in (1, 2, 3)]
    assert list(calls) == []


def test_a_fourth_candidate_cannot_be_tried_once_three_tasks_are_qualified(world, capsys, clock, calls, monkeypatch):
    real = compare_tasks.load
    extra = dataclasses.replace(real("build")[0], name="extra-task")

    def load(name=None):
        everyone = [*real(), extra]
        return everyone if name is None else [t for t in everyone if t.name == name]
    monkeypatch.setattr(compare_tasks, "load", load)
    qualify(clock)
    rc, out = cli(capsys, "--trial", "extra-task", "--model", MODEL)
    assert rc == 1 and "refused: three tasks are already qualified" in out and list(calls) == []


# ---- the comparison: order, resume, stop, projection ---------------------------------------------------------------------------------

def expected_order():
    rotation = {1: SETUPS, 2: ("light", "full", "plain"), 3: ("full", "plain", "light")}
    return [(t, s, r) for r in (1, 2, 3) for t in TASKS for s in rotation[r]]


def shape(calls):
    return [(t, s, r) for _, t, s, r, _ in calls]


def test_the_comparison_runs_the_27_in_rounds_and_ends_with_the_report_line(world, capsys, clock, calls):
    qualify(clock)
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 0 and shape(calls) == expected_order()
    assert {c[0] for c in calls} == {"c1"} and not any(c[4] for c in calls)
    assert "comparison c1 complete; cplat platform runs compare --report c1" in out
    assert "run 1 of 27: build plain (round 1)" in out and "run 27 of 27: existing-change light (round 3)" in out


def test_a_second_start_runs_only_what_has_no_valid_record(world, capsys, clock, calls):
    qualify(clock)
    missing = {("build", "plain", 3), ("due-dates", "light", 2)}
    for t, s, r in expected_order():
        if (t, s, r) not in missing:
            advance(clock)
            write("c1", t, s, r)
    advance(clock)
    write("c1", "build", "plain", 3, valid=False)
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 0 and shape(calls) == [("due-dates", "light", 2), ("build", "plain", 3)]
    assert "comparison c1 complete" in out
    rc, out = cli(capsys, "--model", MODEL)       # c1 has its 27 valid runs: it is no longer the open comparison, a new one needs trials
    assert rc == 1 and len(calls) == 2 and "refused: exactly three qualified tasks are needed, 0 are" in out


def test_an_invalid_run_stops_the_command_and_the_next_start_repeats_it(world, capsys, clock, calls):
    qualify(clock)
    calls.valid = False
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 1 and len(calls) == 1 and "build plain ended invalid" in out
    calls.valid = True
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 0 and shape(calls)[1:] == expected_order()


def test_the_spending_limit_stops_before_the_next_run(world, capsys, clock, calls):
    qualify(clock, cost=1.0)               # USD 9 of trial runs
    calls.cost = 45.0
    rc, out = cli(capsys, "--model", MODEL, "--max-cost", "100")
    assert rc == 1 and len(calls) == 3     # 54 and 99 are below 100, so the third run starts; 144 is not
    assert "spending limit reached: USD 144.00 of 100.00; 3 of 27 runs done" in out


def test_the_spending_limit_counts_every_record_of_the_comparison(world, capsys, clock, calls):
    qualify(clock, cost=10.0)              # USD 90
    calls.cost = 15.0
    rc, out = cli(capsys, "--model", MODEL, "--max-cost", "100")
    assert rc == 1 and len(calls) == 1
    assert "spending limit reached: USD 105.00 of 100.00; 1 of 27 runs done" in out


def test_the_projected_cost_is_printed_once_after_round_one(world, capsys, clock, calls):
    qualify(clock, cost=1.0)               # USD 9
    calls.cost = 2.0                       # round 1 is nine runs, USD 18
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 0 and out.count("projected cost: ") == 1
    assert "projected cost: USD 63.00 for the trial runs and all 27 runs" in out      # 27 spent, plus twice the 18 of round 1
    assert out.index("run 9 of 27") < out.index("projected cost: ") < out.index("run 10 of 27")


# ---- the trial -----------------------------------------------------------------------------------------------------------------------

def test_a_trial_opens_a_comparison_runs_plain_three_times_and_counts_the_passes(world, capsys, calls):
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 0 and [(t, s, r, tr) for _, t, s, r, tr in calls] == [("due-dates", "plain", i, True) for i in (1, 2, 3)]
    assert len({c[0] for c in calls}) == 1 and "due-dates: 3 of 3 trial runs passed" in out


def test_a_trial_continues_the_open_comparison_and_skips_valid_runs(world, capsys, clock, calls):
    write("c9", "build", "plain", 1, trial=True, valid=False)
    advance(clock)
    write("c9", "due-dates", "plain", 2, trial=True, passed=False)
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 0 and [(c[0], c[3]) for c in calls] == [("c9", 1), ("c9", 3)]
    assert "due-dates: 2 of 3 trial runs passed" in out


def test_a_trial_stops_at_the_spending_limit_and_names_the_qualified_tasks(world, capsys, calls):
    write("c1", "build", "plain", 1, trial=True, valid=False, cost=120.0)
    rc, out = cli(capsys, *TRIAL)
    assert rc == 1 and list(calls) == []
    assert "spending limit reached: USD 120.00 of 120.00; 0 of 3 trial runs of build done; 0 of 3 tasks qualified" in out


# ---- confirm, report, stale runs -----------------------------------------------------------------------------------------------------

def test_confirm_without_a_terminal_stores_nothing(world, capsys, clock, mem):
    for i in (1, 2, 3):
        advance(clock)
        write("c1", "build", "plain", i, trial=True, passed=i != 1)
    rc, out = cli(capsys, "--confirm", "build")
    assert rc == 1 and "--confirm needs an interactive terminal" in out
    assert followups_of(mem, "comparison-confirm") == []


def test_the_confirmations_of_three_tasks_are_three_lines_of_the_store(world, clock, mem):
    qualify(clock)
    assert sorted(f["task"] for f in followups_of(mem, "comparison-confirm")) == sorted(TASKS)


def test_a_report_without_any_record_says_so(world, capsys):
    rc, out = cli(capsys, "--report")
    assert rc == 1 and "no comparison records" in out


def test_a_run_a_stopped_command_left_is_finished_as_interrupted(world, capsys, clock, mem, calls):
    qualify(clock)
    rid = runs.start("comparison", repo="ika100-demo/todo-service", mode="headless")
    runs_compare._pending_write(rid, {"comparison": "c1", "trial": False, "task": "build", "setup": "plain", "round": 1, "model": MODEL})
    cli(capsys, "--model", MODEL, "--dry-run")
    assert runs.active(rid) is not None                      # a dry run changes nothing
    cli(capsys, "--model", MODEL)
    (rec,) = [r for r in records(mem) if r["run_id"] == rid]
    assert rec["benchmark"]["valid"] is False and rec["benchmark"]["invalid"] == "interrupted" and rec["outcome"] == "failed"
    assert runs.active(rid) is None


def test_the_help_line_of_platform_runs_names_compare():
    text = (core.PLATFORM_ROOT / "scripts" / "cplat" / "cplat.py").read_text()
    assert "usage|benchmark|compare" in text
