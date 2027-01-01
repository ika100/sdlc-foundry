"""Unit tests for the model check of the eval gate (spec 281): `model_diff`, the `need` verdicts and `release_models`."""
import subprocess

import evalgate
from support281 import HAIKU_ID, NEW, OLD, OPUS_ID, base_bench, ids, real_run
from support281 import graded_bench as new_bench
from test_151_eval_gate import change, repo  # noqa: F401  (fixture, helper)


def test_model_diff_ignores_a_family_seen_on_one_side():
    recs = [base_bench("build", ids(OLD)), real_run(ids(OLD, svc_architect=OPUS_ID))]
    assert evalgate.model_diff(recs, "1.0.0") == (True, [])


def test_model_diff_falls_back_to_real_runs_of_the_ref():
    recs = [base_bench("build"), real_run(ids(OLD), version="1.0.0", run_id="r0", ended="2026-11-08T10:00:00Z"), real_run(ids(NEW))]
    checked, changes = evalgate.model_diff(recs, "1.0.0")
    assert checked and [(c.family, c.old, c.new) for c in changes] == [("sonnet", OLD, NEW)]


def test_model_diff_without_any_ids_is_not_checked():
    assert evalgate.model_diff([base_bench("build"), real_run(ids(NEW))], "1.0.0") == (False, [])
    assert evalgate.model_diff([], "1.0.0") == (False, [])


def _verdict(recs, tree, need, **kw):
    return evalgate.verdict_runs(recs, head_tree=tree, tree_of=lambda c: "T", baseline_version="1.0.0",
                                 workflows=("build",), need=need, **kw)


def test_need_passes_when_the_candidate_ran_on_the_new_id():
    fails, passed = _verdict([base_bench("build", ids(OLD)), new_bench("build", "abcd", ids(NEW))], "T", {"sonnet": NEW})
    assert fails == [] and passed == {"build": "new-build-abcd"}


def test_need_fails_when_the_candidate_ran_on_the_old_id():
    fails, passed = _verdict([new_bench("build", "abcd", ids(OLD))], "T", {"haiku": HAIKU_ID, "sonnet": NEW})
    (line,) = fails
    assert line.startswith("build: 0 of 1 graded runs with these prompts") and passed == {}     # the run on the old IDs does not count


def test_need_without_a_candidate_names_the_command():
    (line,) = _verdict([], "T", {"sonnet": NEW})[0]
    assert line.startswith("build: 0 of 1 graded runs with these prompts")


def test_need_keeps_the_ref_median_when_no_prompt_changed():
    # the REF benchmark shares the tree: it is a candidate, yet still the baseline unless a prompt changed
    ref = new_bench("build", "abcd", ids(OLD), tokens=1_000_000, version="1.0.0", ended="2026-11-01T10:00:00Z")
    heavy = {**new_bench("build", "abcd", ids(NEW), tokens=2_000_000), "run_id": "heavy"}
    fails, _ = _verdict([ref, heavy], "T", {"sonnet": NEW}, prompts_changed=False)
    assert fails and "2,000,000" in fails[0]
    assert _verdict([ref, heavy], "T", {"sonnet": NEW}, prompts_changed=True)[0] == []   # no baseline left: nothing to compare


def test_release_models_with_and_without_skipped(repo):  # noqa: F811
    c = change(repo, "scripts/x.py", "x = 2\n")
    subprocess.run(["git", "update-ref", "refs/remotes/origin/main", c], cwd=repo, check=True)
    recs = [base_bench("quick-task", ids(OLD)), base_bench("build", ids(OLD)), real_run(ids(NEW)),
            new_bench("quick-task", c, ids(NEW)), new_bench("build", c, ids(NEW))]
    (line,) = evalgate.release_models(repo, records=lambda d: recs)
    assert line == f"Models: sonnet {OLD} -> {NEW}; benchmark runs: new-quick-task-{c[:4]}, new-build-{c[:4]}"
    (line,) = evalgate.release_models(repo, records=lambda d: recs, skipped=True)
    assert line == f"Models: sonnet {OLD} -> {NEW}; benchmark runs: none"
