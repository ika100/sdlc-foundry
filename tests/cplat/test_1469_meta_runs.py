"""#1469: a title or label change runs only the checks that read them (a meta run); the build's results stay in the run of
the push. `cplat pr wait` takes a check the meta run skipped from that older run, and the meta run's ci-success script
waits for the full run and mirrors its heavy jobs.

Seams: `ship.gh` (the fake of test_tags_and_wait / test_pr_wait_superseded, every run in one workflow) and the pure
functions of scripts/ci-meta-success.py with fake runs and jobs.
"""
import importlib.util
from pathlib import Path

import pr as prmod
from test_pr_wait_superseded import wf  # noqa: F401  (fixture)
from test_tags_and_wait import PR, _run_check, fake  # noqa: F401  (fixture)

FULL, META = 41, 42   # opened (full) and labeled (meta) runs of one commit; the meta run is newer


def _full(smoke="pass", dco="pass"):
    """The opened run: built everything; its spec-required saw no label yet, so it and its ci-success are red."""
    return [_run_check("smoke (java)", smoke, FULL), _run_check("dco", dco, FULL),
            _run_check("spec-required", "fail", FULL), _run_check("ci-success", "fail", FULL)]


def _meta(ci="pass"):
    """The labeled run: re-checked spec-required, skipped the build, mirrored the full run in ci-success."""
    return [_run_check("smoke (java)", "skipping", META), _run_check("dco", "skipping", META),
            _run_check("spec-required", "pass", META), _run_check("ci-success", ci, META)]


def test_a_meta_run_beside_a_green_full_run_is_green_and_merges(wf, tmp_path):  # noqa: F811
    wf.checks = [_full() + _meta()]
    ok, lines = prmod.wait(tmp_path, PR, True, 600, 10, 300)
    assert ok and wf.merges == [PR] and lines[0].startswith("GREEN"), lines
    assert not any(c[:2] == ["run", "rerun"] for c in wf.calls)


def test_a_red_build_in_the_full_run_is_red_under_its_own_name(wf, tmp_path):  # noqa: F811
    wf.checks = [_full(smoke="fail") + _meta(ci="fail")]
    ok, lines = prmod.wait(tmp_path, PR, True, 600, 10, 300)
    assert not ok and wf.merges == [] and lines[0].startswith("RED")
    assert "smoke (java)" in "\n".join(lines)


def test_a_running_full_run_is_waited_for(wf, tmp_path):  # noqa: F811
    wf.checks = [_full(smoke="pending") + _meta(ci="pending")] * 3 + [_full() + _meta()]
    ok, lines = prmod.wait(tmp_path, PR, True, 900, 10, 300)
    assert ok and wf.merges == [PR], lines


def test_a_red_skipped_check_of_a_cancelled_run_is_not_taken(wf, tmp_path):  # noqa: F811
    """Only a run that was not cancelled lends its checks: a cancelled one says nothing about the commit."""
    cancelled = [_run_check("smoke (java)", "cancel", FULL), _run_check("ci-success", "cancel", FULL)]
    wf.checks = [cancelled + _meta()]
    ok, lines = prmod.wait(tmp_path, PR, True, 600, 10, 300)
    assert ok and wf.merges == [PR], lines


def test_a_transient_build_failure_reruns_the_full_run_then_the_meta_run_and_merges(wf, tmp_path):  # noqa: F811
    """The meta ci-success judged the full run before its rerun: once the rerun is green, the meta run is rerun too."""
    wf.logs[str(FULL)] = ["Could not transfer artifact org.x:y from central: status code: 429, invalid response status 429"]
    wf.checks = ([_full(smoke="fail") + _meta(ci="fail")]
                 + [_full(smoke="pending") + _meta(ci="fail")] * 3
                 + [_full() + _meta(ci="fail")]
                 + [_full() + _meta(ci="pending")] * 2
                 + [_full() + _meta()])
    ok, lines = prmod.wait(tmp_path, PR, True, 1800, 10, 300)
    assert ok and wf.merges == [PR], lines
    assert [c[2] for c in wf.calls if c[:2] == ["run", "rerun"]] == [str(FULL), str(META)]


# ---------------- the meta run's ci-success script ----------------

_SPEC = importlib.util.spec_from_file_location("ci_meta_success", Path(__file__).resolve().parents[2] / "scripts/ci-meta-success.py")
cms = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cms)

MARKER, OWN = "detect what changed", ["spec-required", "pr-title", "ci-success"]


def _jobs(changes="success", **more):
    return [{"name": MARKER, "conclusion": changes}, *({"name": n, "conclusion": c} for n, c in more.items())]


def _verdict(runs, jobs):
    return cms.verdict(runs, jobs.get, MARKER, OWN)[0]


def test_the_script_waits_for_a_running_full_run_and_ignores_other_meta_runs():
    runs = [{"id": 9, "status": "completed", "conclusion": "success"}, {"id": 8, "status": "in_progress", "conclusion": None}]
    assert _verdict(runs, {9: _jobs("skipped"), 8: _jobs(None)}) == "wait"


def test_the_script_waits_for_a_queued_run_without_jobs():
    assert _verdict([{"id": 8, "status": "queued", "conclusion": None}], {8: []}) == "wait"


def test_the_script_fails_on_a_red_build_job_and_passes_over_a_red_label_check():
    done = {"id": 8, "status": "completed", "conclusion": "failure"}
    assert _verdict([done], {8: _jobs(**{"smoke (java)": "failure", "ci-success": "failure"})}) == "fail"
    assert _verdict([done], {8: _jobs(**{"spec-required (platform)": "failure", "ci-success": "failure",
                                         "smoke (java)": "skipped", "dco": "success"})}) == "pass"


def test_the_script_skips_a_cancelled_full_run_and_finds_none_without_another():
    cancelled = {"id": 8, "status": "completed", "conclusion": "cancelled"}
    assert _verdict([cancelled], {8: _jobs()}) == "none"
    older = {"id": 7, "status": "completed", "conclusion": "success"}
    assert _verdict([cancelled, older], {8: _jobs(), 7: _jobs(dco="success")}) == "pass"


def test_the_script_never_waits_on_a_queued_meta_run_of_its_commit():
    """#1482: a second edit queued a meta run with no jobs; taken for the full run, the first meta run waited on it
    while it waited for the first. Its name marks it, so the finished full run is judged instead."""
    queued = {"id": 10, "status": "queued", "conclusion": None, "display_title": "meta (edited): fix: a title"}
    full = {"id": 8, "status": "completed", "conclusion": "success", "display_title": "fix: a title"}
    assert _verdict([queued, full], {10: [], 8: _jobs(dco="success")}) == "pass"
    assert _verdict([queued], {10: []}) == "none"


def test_a_red_shard_of_a_matrix_the_meta_run_skipped_is_red_and_never_merges(wf, tmp_path):  # noqa: F811
    """#1593: the meta run reports a skipped matrix once under its unexpanded name; the full run's expanded shard checks
    stand in for it, a red one included."""
    t = "tests (shard ${{ matrix.shard }}/4)"
    full = [_run_check("tests (shard 1/4)", "pass", FULL), _run_check("tests (shard 2/4)", "fail", FULL),
            _run_check("ci-success", "fail", FULL)]
    meta = [_run_check(t, "skipping", META), _run_check("ci-success", "fail", META)]
    wf.checks = [full + meta]
    ok, lines = prmod.wait(tmp_path, PR, True, 600, 10, 300)
    assert not ok and wf.merges == [] and lines[0].startswith("RED"), lines
    assert "tests (shard 2/4)" in "\n".join(lines)
