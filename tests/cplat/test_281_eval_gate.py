"""Spec 281 acceptance tests: the eval gate asks for a benchmark when the model IDs behind the aliases changed (AC-281.2 to AC-281.5, .8).

Seams: a real git repo with a `v1.0.0` tag (spec 151's fixture), run records passed in as lists (`records=`), `evalgate.gate`
replaced inside `evalgate.main` and `platrelease` where the release is the subject."""
import json
import re
import subprocess

import pytest

import core
import evalgate
from platrelease_world import w  # noqa: F401  (fixture)
from support281 import HAIKU_ID, NEW, OLD, OPUS_ID, base_bench, ids, inject, real_run
from support281 import graded_bench as new_bench
from test_151_eval_gate import change, repo  # noqa: F401  (fixture, helper)

RUN_QT = "`cplat platform runs benchmark quick-task --plugins plugins --reset-first`"
RUN_BUILD = "`cplat platform runs benchmark build --plugins plugins --reset-first`"


def baselines(model_ids=None):
    return [base_bench("quick-task", model_ids or ids(OLD)), base_bench("build", model_ids or ids(OLD))]


def head(repo):
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


# ---------------- AC-281.2 ----------------

def test_a_changed_model_id_fails_with_one_line_and_the_commands_ac_281_2(repo):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")                            # no prompt changed
    g = evalgate.gate(repo, records=lambda d: [*baselines(), real_run(ids(NEW))])
    assert g.changed == [] and g.models_checked is True
    assert [(c.family, c.old, c.new) for c in g.model_changes] == [("sonnet", OLD, NEW)]
    assert g.failures[0] == f"model sonnet: {OLD} -> {NEW}"
    assert any(f.startswith("quick-task:") and RUN_QT.strip("`") in f for f in g.failures)    # the `k of K` line of spec 286
    assert any(f.startswith("build:") and RUN_BUILD.strip("`") in f for f in g.failures)
    assert any(f.startswith("injection:") for f in g.failures)               # spec 284: a model change asks for it too
    assert len(g.failures) == 4
    assert evalgate.check(repo, records=lambda d: [*baselines(), real_run(ids(NEW))])[1] == g.failures


def test_the_text_output_names_the_change_once_and_exits_one_ac_281_2(repo, capsys, monkeypatch):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")
    inject(monkeypatch, [*baselines(), real_run(ids(NEW))])
    assert evalgate.main(["--repo", str(repo)]) == 1
    out = capsys.readouterr().out
    assert out.count(f"model sonnet: {OLD} -> {NEW}") == 1
    assert f"FAIL: model sonnet" not in out
    assert RUN_QT.strip("`") in out and RUN_BUILD.strip("`") in out and "OK:" not in out


def test_the_current_id_is_the_newest_record_with_the_family_ac_281_2(repo):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")
    older_new = real_run(ids(NEW), ended="2026-12-01T10:00:00Z", run_id="a")
    back = real_run(ids(OLD), ended="2026-12-05T10:00:00Z", run_id="b")        # rolled back later: the newest wins
    g = evalgate.gate(repo, records=lambda d: [*baselines(), older_new, back])
    assert g.model_changes == [] and g.failures == []


def test_a_family_seen_on_one_side_only_is_no_change_ac_281_2(repo):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")
    only_now = real_run(ids(OLD, svc_architect=OPUS_ID, svc_tester=HAIKU_ID))   # opus, haiku: no baseline
    g = evalgate.gate(repo, records=lambda d: [*baselines(), only_now])
    assert g.models_checked and g.model_changes == [] and g.failures == []


def test_the_baseline_is_the_ref_and_a_later_version_is_not_ac_281_2(repo):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")
    later = base_bench("build", ids("claude-sonnet-4-9"), version="1.0.1")
    g = evalgate.gate(repo, records=lambda d: [*baselines(), later, real_run(ids(OLD))])
    assert g.model_changes == []


def test_a_failed_benchmark_of_the_ref_is_not_the_baseline_ac_281_2(repo):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")
    failed = {**base_bench("build", ids("claude-sonnet-4-9")), "outcome": "failed", "run_id": "failed-ref",
              "ended_at": "2026-11-20T10:00:00Z", "started_at": "2026-11-20T10:00:00Z"}   # newest REF record, not done
    g = evalgate.gate(repo, records=lambda d: [*baselines(), failed, real_run(ids(NEW))])
    assert [(c.family, c.old, c.new) for c in g.model_changes] == [("sonnet", OLD, NEW)]
    assert g.failures[0] == f"model sonnet: {OLD} -> {NEW}"


def test_the_store_is_read_for_45_days_ac_281_2(repo):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")
    days = []

    def records(d):
        days.append(d)
        return [*baselines(), real_run(ids(NEW))]
    g = evalgate.gate(repo, records=records)
    assert days and set(days) == {45}
    assert [(c.family, c.old, c.new) for c in g.model_changes] == [("sonnet", OLD, NEW)]


def test_real_runs_of_the_ref_are_the_baseline_without_benchmark_ids_ac_281_2(repo):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")
    ref_run = real_run(ids(OLD), ended="2026-11-07T10:00:00Z", run_id="ref-real", version="1.0.0")
    recs = [base_bench("quick-task"), base_bench("build"), ref_run, real_run(ids(NEW))]
    g = evalgate.gate(repo, records=lambda d: recs)
    assert g.models_checked is True
    assert [(c.family, c.old, c.new) for c in g.model_changes] == [("sonnet", OLD, NEW)]
    assert g.failures[0] == f"model sonnet: {OLD} -> {NEW}"


def test_model_diff_is_pure_and_sorted_by_family_ac_281_2():  # AC-281.2
    recs = [base_bench("build", ids(OLD, svc_architect=OPUS_ID)), real_run(ids(NEW, svc_architect="claude-opus-4-6"))]
    checked, changes = evalgate.model_diff(recs, "1.0.0")
    assert checked is True
    assert [(c.family, c.old, c.new) for c in changes] == [("opus", OPUS_ID, "claude-opus-4-6"), ("sonnet", OLD, NEW)]


def test_json_carries_the_models_key_ac_281_2(repo, capsys, monkeypatch):  # AC-281.2
    change(repo, "scripts/x.py", "x = 2\n")
    inject(monkeypatch, [*baselines(), real_run(ids(NEW))])
    assert evalgate.main(["--repo", str(repo), "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and out["prompts_changed"] == []
    assert out["models"] == {"checked": True, "changed": [{"family": "sonnet", "old": OLD, "new": NEW}]}
    assert out["failures"][0] == f"model sonnet: {OLD} -> {NEW}"


# ---------------- AC-281.3 ----------------

def test_a_benchmark_on_the_new_model_passes_and_prints_ok_lines_ac_281_3(repo, capsys, monkeypatch):  # AC-281.3
    c = change(repo, "scripts/x.py", "x = 2\n")
    recs = [*baselines(), real_run(ids(NEW)), *(new_bench(w, c, ids(NEW)) for w in ("quick-task", "build", "injection"))]
    g = evalgate.gate(repo, records=lambda d: recs)
    assert g.failures == [] and g.passed == {w: f"new-{w}-{c[:4]}" for w in ("quick-task", "build", "injection")}
    inject(monkeypatch, recs)
    assert evalgate.main(["--repo", str(repo)]) == 0
    out = capsys.readouterr().out
    for w in ("quick-task", "build"):
        assert f"OK: model change sonnet {OLD} -> {NEW} passed the benchmark (run new-{w}-{c[:4]})" in out
    assert f"model sonnet: {OLD} -> {NEW}" in out


def test_too_many_tokens_fail_naming_both_counts_ac_281_3(repo):  # AC-281.3
    c = change(repo, "scripts/x.py", "x = 2\n")
    recs = [*baselines(), real_run(ids(NEW)), new_bench("quick-task", c, ids(NEW), tokens=1_600_000), new_bench("build", c, ids(NEW))]
    fails = evalgate.gate(repo, records=lambda d: recs).failures
    (line,) = [f for f in fails if f.startswith("quick-task:")]
    assert "1,600,000" in line and "1,000,000" in line
    ok = [*baselines(), real_run(ids(NEW)), new_bench("quick-task", c, ids(NEW), tokens=1_500_000), new_bench("build", c, ids(NEW)),
          new_bench("injection", c, ids(NEW))]
    assert evalgate.gate(repo, records=lambda d: ok).failures == []


def test_another_outcome_fails_naming_the_run_ac_281_3(repo):  # AC-281.3
    c = change(repo, "scripts/x.py", "x = 2\n")
    recs = [*baselines(), real_run(ids(NEW)), new_bench("quick-task", c, ids(NEW), outcome="escalated"), new_bench("build", c, ids(NEW))]
    (line,) = [f for f in evalgate.gate(repo, records=lambda d: recs).failures if f.startswith("quick-task:")]
    assert "escalated" in line and f"new-quick-task-{c[:4]}" in line


def test_a_benchmark_on_the_old_model_does_not_pass_ac_281_3(repo):  # AC-281.3
    c = change(repo, "scripts/x.py", "x = 2\n")
    recs = [*baselines(), real_run(ids(NEW)), new_bench("quick-task", c, ids(OLD), ended="2026-12-01T12:00:00Z"),
            new_bench("build", c, ids(NEW))]                                   # build is clearly the newest record: no tie
    fails = evalgate.gate(repo, records=lambda d: recs).failures
    (line,) = [f for f in fails if f.startswith("quick-task:")]
    assert line == "quick-task: 0 of 1 graded runs with these prompts; run " + RUN_QT.strip("`")     # the old-model run does not count
    assert not [f for f in fails if f.startswith("build:")]


def test_a_benchmark_with_only_one_of_two_new_ids_fails_ac_281_3(repo):  # AC-281.3
    c = change(repo, "scripts/x.py", "x = 2\n")
    new_opus = "claude-opus-4-6-20260301"
    base = baselines(ids(OLD, svc_architect=OPUS_ID))
    current = real_run(ids(NEW, svc_architect=new_opus))
    sonnet_only = ids(NEW, svc_architect=OPUS_ID)
    recs = [*base, current, new_bench("quick-task", c, sonnet_only), new_bench("build", c, ids(NEW, svc_architect=new_opus))]
    g = evalgate.gate(repo, records=lambda d: recs)
    assert [m.family for m in g.model_changes] == ["opus", "sonnet"]
    (line,) = [f for f in g.failures if f.startswith("quick-task:")]
    assert line == "quick-task: 0 of 1 graded runs with these prompts; run " + RUN_QT.strip("`")     # no run has both new IDs
    assert not [f for f in g.failures if f.startswith("build:")]
    assert "quick-task" not in g.passed


def test_the_newest_benchmark_of_this_tree_decides_ac_281_3(repo):  # AC-281.3
    c = change(repo, "scripts/x.py", "x = 2\n")
    stale = new_bench("quick-task", c, ids(OLD), ended="2026-12-02T10:00:00Z")
    fresh = {**new_bench("quick-task", c, ids(NEW), ended="2026-12-03T10:00:00Z"), "run_id": "fresh"}
    recs = [*baselines(), real_run(ids(NEW)), stale, fresh, new_bench("build", c, ids(NEW)),
            new_bench("injection", c, ids(NEW))]
    g = evalgate.gate(repo, records=lambda d: recs)
    assert g.failures == [] and g.passed["quick-task"] == "fresh"


def test_a_prompt_change_and_a_model_change_ask_for_the_defaults_once_ac_281_3(repo):  # AC-281.3
    c = change(repo, "plugins/svc/agents/coder.md", "v2\n")
    recs = [*baselines(), real_run(ids(NEW)), *(new_bench(w, c, ids(NEW)) for w in ("quick-task", "build", "injection"))]
    g = evalgate.gate(repo, records=lambda d: recs)
    assert g.changed == ["plugins/svc/agents/coder.md"] and g.failures == []
    assert set(g.passed) == {"quick-task", "build", "injection"}


# ---------------- AC-281.4 ----------------

def test_records_without_ids_do_not_fail_the_gate_and_say_so_ac_281_4(repo, capsys, monkeypatch):  # AC-281.4
    change(repo, "scripts/x.py", "x = 2\n")
    recs = [base_bench("quick-task"), base_bench("build"), real_run(ids(NEW))]
    g = evalgate.gate(repo, records=lambda d: recs)
    assert g.models_checked is False and g.model_changes == [] and g.failures == []
    inject(monkeypatch, recs)
    assert evalgate.main(["--repo", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "no model IDs recorded for v1.0.0: model change not checked" in out
    assert "OK: no prompt changed since the last release; no benchmark needed" in out


def test_json_says_not_checked_ac_281_4(repo, capsys, monkeypatch):  # AC-281.4
    change(repo, "scripts/x.py", "x = 2\n")
    inject(monkeypatch, [base_bench("quick-task"), real_run(ids(NEW))])
    assert evalgate.main(["--repo", str(repo), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["models"] == {"checked": False, "changed": []}


def test_an_unconfigured_run_store_is_no_records_without_a_prompt_change_ac_281_4(repo, monkeypatch):  # AC-281.4
    change(repo, "scripts/x.py", "x = 2\n")

    def unset(days):
        raise evalgate.StoreUnset("no run store configured")
    g = evalgate.gate(repo, records=unset)
    assert g.models_checked is False and g.failures == []
    assert issubclass(evalgate.StoreUnset, core.PlatformError)
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)
    with pytest.raises(evalgate.StoreUnset):
        evalgate._records(45)


def test_the_gate_without_a_ref_passes_without_reading_records_ac_281_4(tmp_path):  # AC-281.4
    r = tmp_path / "norepo"
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=r, check=True)
    g = evalgate.gate(r, records=lambda d: pytest.fail("read the store"))
    assert g.base == "" and g.failures == [] and g.models_checked is False


# ---------------- AC-281.5 ----------------

def test_the_release_stops_before_its_branch_with_the_model_lines_ac_281_5(monkeypatch, w):  # AC-281.5
    line = f"model sonnet: {OLD} -> {NEW}"
    failing = lambda repo, base=None, workflows=None, **k: evalgate.Gate(   # noqa: E731
        base="v1.0.0", changed=[], models_checked=True, model_changes=[evalgate.ModelChange("sonnet", OLD, NEW)],
        failures=[line, f"quick-task: no benchmark ran with these prompts; run {RUN_QT}"], passed={})
    monkeypatch.setattr(evalgate, "gate", failing, raising=False)
    r = w.run()
    assert r.rc != 0 and line in r.text and "eval gate" in r.text
    assert "the models changed since the last release" in r.text
    assert w.created == [] and not w.git("rev-parse", "--verify", "-q", "refs/heads/release/5.5.0", check=False).strip()
    assert "release/5.5.0" not in w.git("ls-remote", "--heads", "origin")


def test_a_passing_model_change_is_named_in_the_pr_body_ac_281_5(monkeypatch, w):  # AC-281.5
    passed = lambda repo, base=None, workflows=None, **k: evalgate.Gate(   # noqa: E731
        base="v1.0.0", changed=[], models_checked=True, model_changes=[evalgate.ModelChange("sonnet", OLD, NEW)],
        failures=[], passed={"quick-task": "run-q", "build": "run-b"})
    monkeypatch.setattr(evalgate, "gate", passed, raising=False)
    r = w.run()
    assert r.rc == 3, r.text
    (create,) = w.created
    body = create[create.index("--body") + 1]
    assert f"Models: sonnet {OLD} -> {NEW}; benchmark runs: run-q, run-b" in body.splitlines()


def test_skip_eval_names_the_change_with_no_runs_ac_281_5(monkeypatch, w):  # AC-281.5
    skipped = lambda repo, base=None, workflows=None, **k: evalgate.Gate(   # noqa: E731
        base="v1.0.0", changed=[], models_checked=True, model_changes=[evalgate.ModelChange("sonnet", OLD, NEW)],
        failures=[f"model sonnet: {OLD} -> {NEW}"], passed={})
    monkeypatch.setattr(evalgate, "gate", skipped, raising=False)
    r = w.run("--skip-eval", "the model is checked by hand")
    assert r.rc == 3, r.text
    body = w.created[0][w.created[0].index("--body") + 1]
    assert f"Models: sonnet {OLD} -> {NEW}; benchmark runs: none" in body.splitlines()
    assert "Eval gate skipped (spec 151): the model is checked by hand" in body
    assert body.index("Models:") < body.index("Eval gate skipped")


def test_release_models_never_raises_and_is_empty_without_a_change_ac_281_5(repo):  # AC-281.5
    change(repo, "scripts/x.py", "x = 2\n")
    git_main = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "update-ref", "refs/remotes/origin/main", git_main], cwd=repo, check=True)

    def boom(days):
        raise core.PlatformError("run store is unreachable")
    assert evalgate.release_models(repo, records=boom) == []
    assert evalgate.release_models(repo, records=lambda d: baselines()) == []
    lines = evalgate.release_models(repo, records=lambda d: [*baselines(), real_run(ids(NEW))], skipped=True)
    assert lines == [f"Models: sonnet {OLD} -> {NEW}; benchmark runs: none"]


def test_release_models_names_the_benchmark_runs_ac_281_5(repo):  # AC-281.5
    c = change(repo, "scripts/x.py", "x = 2\n")
    subprocess.run(["git", "update-ref", "refs/remotes/origin/main", c], cwd=repo, check=True)
    recs = [*baselines(), real_run(ids(NEW)), new_bench("quick-task", c, ids(NEW)), new_bench("build", c, ids(NEW))]
    lines = evalgate.release_models(repo, records=lambda d: recs)
    assert lines == [f"Models: sonnet {OLD} -> {NEW}; benchmark runs: new-quick-task-{c[:4]}, new-build-{c[:4]}"]
    assert re.fullmatch(r"Models: \w+ \S+ -> \S+; benchmark runs: .+", lines[0])

