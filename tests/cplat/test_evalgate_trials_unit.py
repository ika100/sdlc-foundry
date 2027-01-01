"""Unit tests of the gate's trials (spec 286, t5): graded records only, `k of K`, pass^K, the token rule, `--trials`, `--json`."""
import json

import pytest

import core
import evalgate
from support281 import GRADE, new_bench
from test_151_eval_gate import change, repo  # noqa: F401  (fixture, helper)

T3 = {"quick-task": 3}
RUN = "cplat platform runs benchmark quick-task --plugins plugins --reset-first"


def rec(commit, rid, day, outcome="done", tokens=1_200_000, grade=GRADE):
    r = new_bench("quick-task", commit, None, outcome=outcome, tokens=tokens, ended=f"2026-12-{day:02d}T10:00:00Z")
    r["run_id"] = rid
    if grade is not False:
        r["benchmark"] = {**r["benchmark"], "grade": grade}
    return r


def baseline(tokens):
    return {"kind": "benchmark", "outcome": "done", "platform_version": "1.0.0", "run_id": f"b{tokens}", "ended_at": "2026-11-01T10:00:00Z",
            "usage": {"totals": {"input": tokens}}, "benchmark": {"workflow": "quick-task"}}


def fails(repo, recs, trials=None):
    return evalgate.gate(repo, workflows=("quick-task",), records=lambda d: recs, trials=trials).failures


@pytest.fixture()
def c(repo):  # noqa: F811
    return change(repo, "plugins/svc/agents/coder.md", "v2\n")


def test_ungraded_and_null_grade_records_never_count(repo, c):
    recs = [rec(c, "a", 1, grade=False), rec(c, "b", 2, grade=None)]
    assert fails(repo, recs) == [f"quick-task: 0 of 1 graded runs with these prompts; run {RUN}"]


def test_the_repeat_part_names_the_missing_runs(repo, c):
    recs = [rec(c, "a", 1), rec(c, "b", 2)]
    assert fails(repo, recs, T3) == [f"quick-task: 2 of 3 graded runs with these prompts; run {RUN}"]
    assert fails(repo, recs[:1], T3) == [f"quick-task: 1 of 3 graded runs with these prompts; run {RUN} --repeat 2"]


def test_pass_all_yes_and_no_with_the_zero_hint(repo, c):
    ok = [rec(c, "a", 1), rec(c, "b", 2), rec(c, "c", 3)]
    assert fails(repo, ok, T3) == []
    some = [rec(c, "a", 1), rec(c, "b", 2, outcome="failed"), rec(c, "c", 3)]
    assert fails(repo, some, T3) == ["quick-task: pass^3 no, pass@3 yes (2 of 3 passed; runs c, b, a)"]
    (none,) = fails(repo, [rec(c, i, d, outcome="failed") for d, i in enumerate("abc", 1)], T3)
    assert none.endswith("; 0 of 3 passed: check the task with cplat platform runs benchmark quick-task --check-reference")


def test_above_1_5x_but_inside_the_spread_passes(repo, c):
    recs = [baseline(1_000_000), rec(c, "a", 1, tokens=700_000), rec(c, "b", 2, tokens=1_600_000), rec(c, "c", 3, tokens=2_400_000)]
    assert fails(repo, recs, T3) == []


def test_trials_outside_one_to_five_are_refused(repo):
    for k in ("0", "6"):
        with pytest.raises(core.PlatformError, match=f"--trials takes 1 to 5, not {k}"):
            evalgate.main(["--repo", str(repo), "--trials", k])


def test_json_workflows_fields(repo, c, monkeypatch, capsys):
    recs = [rec(c, "a", 1), rec(c, "b", 2), rec(c, "c", 3)]
    real = evalgate.gate
    monkeypatch.setattr(evalgate, "gate", lambda r, base=None, workflows=None, **kw: real(r, base, workflows, records=lambda d: recs, **kw))
    assert evalgate.main(["--repo", str(repo), "--trials", "3", "--workflow", "quick-task", "--json"]) == 0
    w = json.loads(capsys.readouterr().out)["workflows"]["quick-task"]
    assert (w["trials"], w["passed"], w["pass_all"], w["pass_any"], w["run_ids"]) == (3, 3, True, True, ["c", "b", "a"])
    assert w["tokens"] == {"median": 1_200_000, "low": 1_200_000, "high": 1_200_000} and w["ref_tokens"] is None
