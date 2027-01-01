"""Spec 286 acceptance tests: the eval gate counts graded runs only and judges pass^K (AC-286.7 to AC-286.9).

Seams: a real git repo with a `v1.0.0` tag (spec 151's fixture), benchmark records passed in as lists (`records=`), `evalgate.gate`
wrapped inside `evalgate.main` so that it reads the list. A record carries a `benchmark.grade` object when it was graded."""
import json
import subprocess

import pytest

import core
import evalgate
from support281 import NEW, OLD, base_bench, ids, new_bench, real_run
from test_151_eval_gate import change, repo  # noqa: F401  (fixture, helper)

GRADE = {"passed": 3, "total": 3, "failing": [], "commit": "a" * 40, "error": None}
RUN = "cplat platform runs benchmark {w} --plugins plugins --reset-first"
T3 = {"quick-task": 3, "build": 3}


def graded(workflow, commit, rid, outcome="done", tokens=1_200_000, day=2, model_ids=None, grade=GRADE, version="1.0.1"):
    """A benchmark record of this checkout's plugins tree, with a grade (a missing or None grade: not graded)."""
    r = new_bench(workflow, commit, model_ids, outcome=outcome, tokens=tokens, version=version, ended=f"2026-12-{day:02d}T10:00:00Z")
    r["run_id"] = rid
    if grade is not False:
        r["benchmark"] = {**r["benchmark"], "grade": grade}
    return r


def three(workflow, commit, tokens=(1_200_000, 1_200_000, 1_200_000), outcomes=("done", "done", "done"), **kw):
    """Three graded runs r1 (oldest) to r3 (newest)."""
    return [graded(workflow, commit, f"{workflow[:2]}{i + 1}", outcome=o, tokens=t, day=i + 1, **kw)
            for i, (t, o) in enumerate(zip(tokens, outcomes))]


def fails_of(repo, recs, workflows=("quick-task",), trials=None):
    return evalgate.gate(repo, workflows=workflows, records=lambda d: recs, trials=trials).failures


REAL_GATE = evalgate.gate


def inject(monkeypatch, recs):
    """`evalgate.main` reads its records through `evalgate.gate`: run the real gate on `recs`, passing every other argument on."""
    monkeypatch.setattr(evalgate, "gate", lambda repo, base=None, workflows=None, **kw:
                        REAL_GATE(repo, base, workflows, records=lambda d: recs, **kw))


@pytest.fixture()
def c(repo):  # noqa: F811
    return change(repo, "plugins/svc/agents/coder.md", "You are the coder. Decide by default.\n")


def test_the_constants_name_the_graded_workflows_and_the_release_trials_ac_286_8():  # AC-286.8
    assert evalgate.GRADED == ("quick-task", "build", "ship")
    assert evalgate.RELEASE_TRIALS == {"quick-task": 3, "build": 3}


# ---------------- AC-286.7: graded records only ----------------

def test_a_record_without_a_grade_never_counts_ac_286_7(repo, c):  # AC-286.7
    old = graded("quick-task", c, "old", grade=False)                      # written before this spec: no grade at all
    nopr = graded("quick-task", c, "nopr", outcome="failed", grade=None)   # `grade: null`: the run had no PR
    for recs in ([old], [nopr], [old, nopr]):
        assert fails_of(repo, recs) == ["quick-task: 0 of 1 graded runs with these prompts; run " + RUN.format(w="quick-task")]
    assert fails_of(repo, [old, graded("quick-task", c, "g1")]) == []


def test_without_any_record_the_line_names_the_command_ac_286_7(repo, c):  # AC-286.7
    assert fails_of(repo, []) == ["quick-task: 0 of 1 graded runs with these prompts; run " + RUN.format(w="quick-task")]


def test_missing_runs_are_counted_and_the_repeat_count_is_the_rest_ac_286_7(repo, c):  # AC-286.7
    recs = three("quick-task", c)
    base = "quick-task: {k} of 3 graded runs with these prompts; run " + RUN.format(w="quick-task")
    assert fails_of(repo, [], trials=T3) == [base.format(k=0) + " --repeat 3"]
    assert fails_of(repo, recs[2:], trials=T3) == [base.format(k=1) + " --repeat 2"]
    assert fails_of(repo, recs[1:], trials=T3) == [base.format(k=2)]               # one missing: `--repeat` left out


def test_a_record_of_another_tree_or_a_dirty_one_does_not_count_ac_286_7(repo, c):  # AC-286.7
    later = change(repo, "plugins/svc/agents/coder.md", "v3\n")
    recs = [graded("quick-task", c, "other"), {**graded("quick-task", later, "dirty"),
            "benchmark": {"workflow": "quick-task", "plugins": {"commit": later, "dirty": True}, "grade": GRADE}}]
    assert fails_of(repo, recs) == ["quick-task: 0 of 1 graded runs with these prompts; run " + RUN.format(w="quick-task")]


def test_the_gate_asks_the_graded_workflows_through_the_trials_option_only_ac_286_7(repo, c):  # AC-286.7
    """`ship` is graded too: asked by name it needs a graded record; `ux-plan` keeps its one ungraded record."""
    assert fails_of(repo, [], workflows=("ship",)) == ["ship: 0 of 1 graded runs with these prompts; run " + RUN.format(w="ship")]
    ux = graded("ux-plan", c, "ux1", grade=False)
    assert fails_of(repo, [ux], workflows=("ux-plan",), trials={"ux-plan": 3, **T3}) == []


def test_a_model_change_counts_only_runs_on_the_new_id_ac_286_7(repo):  # AC-286.7
    c = change(repo, "scripts/x.py", "x = 2\n")
    base = [base_bench("quick-task", ids(OLD)), real_run(ids(NEW), ended="2026-12-10T10:00:00Z")]
    on_old = graded("quick-task", c, "old-id", model_ids=ids(OLD))
    on_new = graded("quick-task", c, "new-id", model_ids=ids(NEW), day=3)
    want = "quick-task: 0 of 1 graded runs with these prompts; run " + RUN.format(w="quick-task")
    assert want in fails_of(repo, [*base, on_old])
    assert fails_of(repo, [*base, on_old, on_new]) == []
    two = "quick-task: 1 of 2 graded runs with these prompts; run " + RUN.format(w="quick-task")
    assert two in fails_of(repo, [*base, on_old, on_new], trials={"quick-task": 2})


def test_the_trials_option_is_checked_before_records_are_read_ac_286_7(repo, monkeypatch):  # AC-286.7
    monkeypatch.setattr(evalgate, "gate", lambda *a, **k: pytest.fail("the gate must not start"))
    for k in ("0", "6", "-2"):
        with pytest.raises(core.PlatformError, match=f"--trials takes 1 to 5, not {k}"):
            evalgate.main(["--repo", str(repo), "--trials", k])


# ---------------- AC-286.8: pass^K ----------------

def test_three_graded_runs_all_done_pass_and_the_ids_are_listed_newest_first_ac_286_8(repo, c):  # AC-286.8
    g = evalgate.gate(repo, workflows=("quick-task",), records=lambda d: three("quick-task", c), trials=T3)
    assert g.failures == [] and g.passed == {"quick-task": "qu3, qu2, qu1"}
    j = g.judged["quick-task"]
    assert (j.k, j.passed, j.pass_all, j.pass_any, j.run_ids) == (3, 3, True, True, ["qu3", "qu2", "qu1"])


def test_only_the_newest_three_are_judged_ac_286_8(repo, c):  # AC-286.8
    recs = [graded("quick-task", c, "worst", outcome="failed", day=1), graded("quick-task", c, "a", day=2),
            graded("quick-task", c, "b", day=3), graded("quick-task", c, "c", day=4)]
    g = evalgate.gate(repo, workflows=("quick-task",), records=lambda d: recs, trials=T3)
    assert g.failures == [] and g.passed == {"quick-task": "c, b, a"}


def test_one_failed_run_fails_pass_all_and_names_the_runs_ac_286_8(repo, c):  # AC-286.8
    recs = three("quick-task", c, outcomes=("done", "failed", "done"))
    assert fails_of(repo, recs, trials=T3) == ["quick-task: pass^3 no, pass@3 yes (2 of 3 passed; runs qu3, qu2, qu1)"]


def test_no_run_passed_adds_the_reference_check_hint_ac_286_8(repo, c):  # AC-286.8
    recs = three("quick-task", c, outcomes=("failed", "escalated", "failed"))
    assert fails_of(repo, recs, trials=T3) == [
        "quick-task: pass^3 no, pass@3 no (0 of 3 passed; runs qu3, qu2, qu1); "
        "0 of 3 passed: check the task with cplat platform runs benchmark quick-task --check-reference"]


def test_a_single_trial_keeps_the_old_wording_ac_286_8(repo, c):  # AC-286.8
    recs = [graded("quick-task", c, "q1", outcome="failed")]
    assert fails_of(repo, recs) == ["quick-task: the last benchmark with these prompts ended failed (run q1); "
                                    f"fix the prompts and run `{RUN.format(w='quick-task')}` again"]


def test_workflows_outside_the_release_trials_need_one_record_ac_286_8(repo, c):  # AC-286.8
    ship = graded("ship", c, "s1")
    assert fails_of(repo, [ship], workflows=("ship",), trials=evalgate.RELEASE_TRIALS) == []
    assert fails_of(repo, [], workflows=("ship",), trials=evalgate.RELEASE_TRIALS) == [
        "ship: 0 of 1 graded runs with these prompts; run " + RUN.format(w="ship")]


def test_the_text_output_prints_the_pass_line_of_each_workflow_and_exits_zero_ac_286_8(repo, c, capsys, monkeypatch):  # AC-286.8
    recs = [base_bench("quick-task"), base_bench("build"), *three("quick-task", c), *three("build", c)]
    inject(monkeypatch, recs)
    assert evalgate.main(["--repo", str(repo), "--trials", "3"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "OK: quick-task: pass^3 yes, pass@3 yes (3 of 3 passed; runs qu3, qu2, qu1)" in out
    assert "OK: build: pass^3 yes, pass@3 yes (3 of 3 passed; runs bu3, bu2, bu1)" in out
    assert any(ln.startswith("quick-task tokens: median") for ln in out) and any(ln.startswith("build tokens: median") for ln in out)


def test_the_text_output_fails_with_the_summary_line_ac_286_8(repo, c, capsys, monkeypatch):  # AC-286.8
    recs = [base_bench("quick-task"), base_bench("build"), *three("quick-task", c, outcomes=("done", "failed", "done")), *three("build", c)]
    inject(monkeypatch, recs)
    assert evalgate.main(["--repo", str(repo), "--trials", "3"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert "FAIL: quick-task: pass^3 no, pass@3 yes (2 of 3 passed; runs qu3, qu2, qu1)" in out


# ---------------- AC-286.9: tokens and --json ----------------

def digits(text):
    return text.replace(",", "")


def test_a_median_above_1_5x_and_outside_the_spread_fails_the_gate_ac_286_9(repo, c):  # AC-286.9
    recs = [base_bench("quick-task", tokens=1_000_000), *three("quick-task", c, tokens=(1_800_000, 1_900_000, 2_000_000))]
    (line,) = [digits(f) for f in fails_of(repo, recs, trials=T3)]
    assert line.startswith("quick-task: tokens median 1900000 is more than 1.5× the ")
    assert line.endswith(" median 1000000 and outside the larger spread 200000; make the prompts leaner or explain it in the release")


def test_a_median_above_1_5x_inside_the_spread_is_noise_ac_286_9(repo, c):  # AC-286.9
    recs = [base_bench("quick-task", tokens=1_000_000), *three("quick-task", c, tokens=(700_000, 1_600_000, 2_400_000))]
    assert fails_of(repo, recs, trials=T3) == []


def test_a_median_within_1_5x_passes_ac_286_9(repo, c):  # AC-286.9
    recs = [base_bench("quick-task", tokens=1_000_000), *three("quick-task", c, tokens=(1_300_000, 1_400_000, 1_450_000))]
    assert fails_of(repo, recs, trials=T3) == []


def test_the_text_output_says_no_change_inside_the_spread_ac_286_9(repo, c, capsys, monkeypatch):  # AC-286.9
    recs = [base_bench("quick-task", tokens=900_000), base_bench("quick-task", tokens=1_000_000), base_bench("quick-task", tokens=1_250_000),
            *three("quick-task", c, tokens=(1_000_000, 1_100_000, 1_300_000))]
    inject(monkeypatch, recs)
    assert evalgate.main(["--repo", str(repo), "--trials", "3", "--workflow", "quick-task"]) == 0
    (line,) = [digits(ln) for ln in capsys.readouterr().out.splitlines() if ln.startswith("quick-task tokens: median")]
    assert "median 1100000 (1000000 to 1300000)" in line and "median 1000000 (900000 to 1250000)" in line and line.endswith("no change")


def test_json_carries_the_judged_runs_per_workflow_ac_286_9(repo, c, capsys, monkeypatch):  # AC-286.9
    base = [base_bench("quick-task", tokens=t) for t in (900_000, 1_000_000, 1_250_000)]
    inject(monkeypatch, [*base, *three("quick-task", c, tokens=(1_100_000, 1_200_000, 1_300_000))])
    assert evalgate.main(["--repo", str(repo), "--trials", "3", "--workflow", "quick-task", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["workflows"] == {"quick-task": {
        "trials": 3, "passed": 3, "pass_all": True, "pass_any": True, "run_ids": ["qu3", "qu2", "qu1"],
        "tokens": {"median": 1_200_000, "low": 1_100_000, "high": 1_300_000},
        "ref_tokens": {"median": 1_000_000, "low": 900_000, "high": 1_250_000}}}


def test_json_of_a_failed_trial_and_of_a_single_run_ac_286_9(repo, c, capsys, monkeypatch):  # AC-286.9
    inject(monkeypatch, three("quick-task", c, outcomes=("failed", "done", "failed")))
    assert evalgate.main(["--repo", str(repo), "--trials", "3", "--workflow", "quick-task", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    w = out["workflows"]["quick-task"]
    assert out["ok"] is False and (w["trials"], w["passed"], w["pass_all"], w["pass_any"]) == (3, 1, False, True)
    assert w["run_ids"] == ["qu3", "qu2", "qu1"] and w["ref_tokens"] is None
    inject(monkeypatch, [graded("quick-task", c, "only")])
    assert evalgate.main(["--repo", str(repo), "--workflow", "quick-task", "--json"]) == 0
    w = json.loads(capsys.readouterr().out)["workflows"]["quick-task"]
    assert (w["trials"], w["passed"], w["pass_all"], w["run_ids"]) == (1, 1, True, ["only"])


# ---------------- AC-286.9: the release PR body lines ----------------

def release_ref(repo):
    c = change(repo, "plugins/svc/agents/coder.md", "release candidate\n")
    subprocess.run(["git", "update-ref", "refs/remotes/origin/main", c], cwd=repo, check=True)
    return c


def test_a_passing_gate_writes_one_benchmark_line_per_workflow_ac_286_9(repo):  # AC-286.9
    c = release_ref(repo)
    recs = [*three("quick-task", c), *three("build", c)]
    assert evalgate.release_benchmarks(repo, rev="origin/main", records=lambda d: recs) == [
        "Benchmark: quick-task pass^3 yes, pass@3 yes (runs qu3, qu2, qu1)",
        "Benchmark: build pass^3 yes, pass@3 yes (runs bu3, bu2, bu1)"]


def test_a_failing_gate_writes_no_benchmark_line_and_never_raises_ac_286_9(repo):  # AC-286.9
    c = release_ref(repo)
    recs = [*three("quick-task", c, outcomes=("done", "failed", "done")), *three("build", c)]
    assert evalgate.release_benchmarks(repo, rev="origin/main", records=lambda d: recs) == []

    def unset(days):
        raise evalgate.StoreUnset("no run store configured")
    assert evalgate.release_benchmarks(repo, rev="origin/main", records=unset) == []
