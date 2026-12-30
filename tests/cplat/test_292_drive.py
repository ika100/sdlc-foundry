"""Spec 292 acceptance tests: checks, fault check, review, rounds and resume of one commit (AC-292.4 to AC-292.8, AC-292.10).

`drive` is the detached process `submit` starts; here it runs in this process for one commit, then `wait` reports it (support_292).
`devbox` and `claude` are scripts on PATH, `mutation.mutate_copy` is a recorder: no check, fault run or reviewer is ever real.
"""
import re

import pytest

import pr_summary
import ship_report
from support_292 import SID, World, build_commit, commit, git, make_repo, mark, verification

BRANCH = f"feature/{SID}"
SECRET = "SECRET-BUILDER-SUMMARY: all done and tested"


def ready(tmp_path, monkeypatch, *, shape="library-python", n=2, tests_for=None, msg=None):
    repo = make_repo(tmp_path, monkeypatch, shape=shape, n=n)
    w = World(tmp_path, monkeypatch, repo)
    mark(repo)
    w.reply(w.good_reply(n=n))
    build_commit(repo, tests_for=tests_for, msg=msg)
    return repo, w


def recipes(w):
    return [m.group(1) for ln in w.devbox_runs() if (m := re.match(r"run (\S+)", ln))]


def first(out):
    return out.splitlines()[0]


def spec_text(repo):
    return (repo / "docs" / "specs" / SID / "spec.md").read_text()


# ---------------- AC-292.4: cplat runs the checks on the commit and records each result ----------------

def test_the_checks_of_a_library_run_in_order_and_each_result_is_recorded_ac_292_4(tmp_path, monkeypatch, capsys):  # AC-292.4
    repo, w = ready(tmp_path, monkeypatch)
    sha = git(repo, "rev-parse", "HEAD")
    rc, out, err = w.drive(capsys, sha)
    assert rc == 0, out + err
    assert recipes(w) == ["lint", "typecheck", "test", "security"]
    last = w.status(capsys)["last"]
    assert last["commit"] == sha
    assert [(c["name"], c["result"]) for c in last["checks"]] == [(n, "green") for n in
                                                                  ("lint", "typecheck", "test", "security", "trace")]
    assert all(c["summary"] is not None and c["log"] for c in last["checks"])


def deployable(tmp_path, monkeypatch):
    """A service-python repo (a deployable shape: it has an image build) on a marked one-session branch with the builder's work."""
    repo = make_repo(tmp_path, monkeypatch, shape="service-python")
    (repo / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/service-python\nproject_name: work\n")
    commit(repo, "chore: copier answers")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    w = World(tmp_path, monkeypatch, repo)
    mark(repo)
    build_commit(repo)
    return repo, w


def test_a_deployable_shape_checks_in_order_with_the_image_build_ac_292_4(tmp_path, monkeypatch, capsys):  # AC-292.4
    repo, w = deployable(tmp_path, monkeypatch)
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    assert recipes(w) == ["lint", "typecheck", "test", "security", "image-build"]
    names = [c["name"] for c in w.status(capsys)["last"]["checks"]]
    assert names == ["lint", "typecheck", "test", "security", "image-build", "trace"]


def test_a_red_image_build_holds_the_review_back_ac_292_4(tmp_path, monkeypatch, capsys):  # AC-292.4
    repo, w = deployable(tmp_path, monkeypatch)
    w.red("image-build")
    rc, out, err = w.drive(capsys)
    assert rc == 1, out + err
    assert first(out) == "FINDINGS: round 1 of 3"
    assert any(ln.startswith("- image-build: red — ") for ln in out.splitlines())
    assert w.reviews() == [] and w.fault_calls == []


def test_the_platform_checks_are_its_ci_recipe_and_the_trace_ac_292_4(tmp_path, monkeypatch, capsys):  # AC-292.4
    repo, w = ready(tmp_path, monkeypatch, shape="platform")
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    assert recipes(w) == ["ci"]
    assert [c["name"] for c in w.status(capsys)["last"]["checks"]] == ["ci", "trace"]


@pytest.mark.parametrize("recipe", ["lint", "typecheck", "test", "security"])
def test_a_red_check_goes_back_and_no_review_starts_ac_292_4(tmp_path, monkeypatch, capsys, recipe):  # AC-292.4
    repo, w = ready(tmp_path, monkeypatch)
    w.red(recipe)
    rc, out, err = w.drive(capsys)
    assert rc == 1, out + err
    assert first(out) == "FINDINGS: round 1 of 3"
    finding = next(ln for ln in out.splitlines() if ln.startswith(f"- {recipe}: red — "))
    assert "(log " in finding
    assert ("cplat deps patch" in finding) == (recipe == "security")
    assert out.rstrip().splitlines()[-1] == "fix them, commit, and submit again"
    assert w.reviews() == [] and w.fault_calls == []
    assert "status: building" in spec_text(repo)


def test_a_criterion_without_a_test_is_a_red_trace_and_no_review_starts_ac_292_4(tmp_path, monkeypatch, capsys):  # AC-292.4
    repo, w = ready(tmp_path, monkeypatch, tests_for=[1])
    rc, out, err = w.drive(capsys)
    assert rc == 1, out + err
    assert any(ln.startswith("- trace: red — ") and "AC-007.2" in ln for ln in out.splitlines())
    assert w.reviews() == []


def test_the_checks_do_not_run_in_the_session_that_wrote_the_code_ac_292_4(tmp_path, monkeypatch, capsys):  # AC-292.4
    repo, w = ready(tmp_path, monkeypatch)
    rc, out, err = w.run(capsys, "status", SID)
    assert rc == 0, out + err
    assert w.devbox_runs() == [] and w.reviews() == []                   # nothing runs before a submit and its driver


# ---------------- AC-292.5: the fault check of the path and its lines ----------------

def test_the_fault_check_gets_20_faults_30_minutes_and_the_whole_suite_ac_292_5(tmp_path, monkeypatch, capsys):  # AC-292.5
    repo, w = ready(tmp_path, monkeypatch)
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    (call,) = w.fault_calls
    assert call["limit"] == 20 and call["budget"] == 1800 and call["all_tests"] is True


def test_an_incomplete_fault_check_is_stated_in_the_report_and_does_not_stop_the_build_ac_292_5(tmp_path, monkeypatch, capsys):  # AC-292.5
    repo, w = ready(tmp_path, monkeypatch)
    w.fault_result = w.fault(selected=3, tried=1, caught=1)
    rc, out, err = w.drive(capsys)
    assert rc == 0 and first(out).startswith("PASSED: "), out + err
    assert "fault check incomplete: 1 of 3 faults tried" in out
    assert "fault check incomplete: 1 of 3 faults tried" in verification(repo)
    assert_line_in_pr_summary_and_report(repo, "fault check incomplete: 1 of 3 faults tried")


def assert_line_in_pr_summary_and_report(repo, line):
    """The top of the PR summary names the path and rounds and puts the line first among the risks; the ship report says it too."""
    block = pr_summary.render(repo, body="## Summary\n", title="feat(app): is_adult", spec=SID, base="main")
    review = next(ln for ln in block.splitlines() if ln.startswith("- **Review:**"))
    risks = next(ln for ln in block.splitlines() if ln.startswith("- **Risks and follow-ups:**"))
    assert "one-session build, rounds 0 of 3" in review
    assert risks.removeprefix("- **Risks and follow-ups:** ").startswith(line)
    st = {"spec": SID, "pr": "https://github.com/acme/work/pull/1", "merge": False, "build_path": "one-session", "fix_rounds": 0}
    report = "\n".join(ship_report.lines(ship_report.data(repo, st)))
    assert f"path: one-session, rounds 0 of 3, {line}" in report and "plan:" not in report


def test_a_skipped_fault_check_is_stated_the_same_way_ac_292_5(tmp_path, monkeypatch, capsys):  # AC-292.5
    repo, w = ready(tmp_path, monkeypatch)
    w.fault_result = {"spec": SID, "status": "skipped", "reason": "no changed source line to mutate"}
    rc, out, err = w.drive(capsys)
    assert rc == 0 and first(out).startswith("PASSED: "), out + err
    assert "fault check skipped: no changed source line" in out
    assert "fault check skipped: no changed source line" in verification(repo)
    assert_line_in_pr_summary_and_report(repo, "fault check skipped: no changed source line")


def test_a_complete_fault_check_reports_the_count_and_each_survivor_ac_292_5(tmp_path, monkeypatch, capsys):  # AC-292.5
    repo, w = ready(tmp_path, monkeypatch)
    w.fault_result = w.fault(selected=2, tried=2, caught=1, survivors=["src/app.py:2 18 → 19"])
    w.reply(w.good_reply(survivors=["F1"]))
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    text = verification(repo)
    assert "fault check: 1 of 2 faults caught" in text and "F1" in text and "not observable" in text
    assert "fault check: 1 of 2 faults caught" in out


# ---------------- AC-292.6: the review ----------------

def test_the_reviewer_is_a_new_read_only_agent_that_gets_only_records_ac_292_6(tmp_path, monkeypatch, capsys):  # AC-292.6
    repo, w = ready(tmp_path, monkeypatch, msg=f"feat(app): is_adult\n\n{SECRET}")
    w.fault_result = w.fault(selected=2, tried=2, caught=1, survivors=["src/app.py:2 18 → 19"])
    w.reply(w.good_reply(survivors=["F1"]))
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    (call,) = w.reviews()
    argv = call["argv"]
    assert argv[argv.index("--tools") + 1] == "Read,Glob,Grep"
    assert "CPLAT_UNIT" not in call["env"]
    prompt = call["prompt"]
    assert "Given a rule 2, when it crosses, then thing 2 happens" in prompt          # the spec
    assert "return age >= 18" in prompt                                            # the diff against main
    checks = prompt.split("CHECKS", 1)[1].split("SURVIVORS", 1)[0]
    for name in ("lint", "typecheck", "test", "security", "trace"):                # each check with its result
        assert re.search(rf"(?m)^.*\b{name}\b.*\bgreen\b", checks), (name, checks)
    assert "F1 src/app.py:2 18 → 19" in prompt                                    # the survivor
    assert SECRET not in prompt and "feat(app): is_adult" not in prompt            # nothing the builder said


def test_a_met_verdict_for_every_criterion_passes_and_marks_the_spec_done_ac_292_6(tmp_path, monkeypatch, capsys):  # AC-292.6
    repo, w = ready(tmp_path, monkeypatch)
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    assert re.match(r"PASSED: [0-9a-f]{7}: checks green, review passed \(2 of 2 criteria met\)$", first(out)), out
    assert "**Result:** pass" in verification(repo) and "status: done" in spec_text(repo)
    assert "Build path:** one-session" in verification(repo)
    subjects = git(repo, "log", "--format=%s").splitlines()
    assert any(s.startswith(f"docs(spec): verify {SID} (one-session round") for s in subjects)
    assert f"docs(spec): {SID} done" in subjects                                         # the status reaches main with the PR
    assert git(repo, "status", "--porcelain") == ""


def test_a_missing_or_not_met_verdict_is_a_refusal_ac_292_6(tmp_path, monkeypatch, capsys):  # AC-292.6
    repo, w = ready(tmp_path, monkeypatch)
    doc = w.good_reply()
    doc["criteria"] = [doc["criteria"][0]]
    w.reply(doc)
    rc, out, err = w.drive(capsys)
    assert rc == 1, out + err
    assert first(out) == "FINDINGS: round 1 of 3" and "- AC-007.2: no verdict" in out.splitlines()
    assert "**Result:** fail" in verification(repo) and "status: building" in spec_text(repo)


def test_a_not_met_verdict_names_its_reason_ac_292_6(tmp_path, monkeypatch, capsys):  # AC-292.6
    repo, w = ready(tmp_path, monkeypatch)
    doc = w.good_reply()
    doc["criteria"][1] = {"id": "AC-007.2", "verdict": "not met", "test": "tests/test_app.py::test_thing_2", "reason": "asserts nothing"}
    w.reply(doc)
    rc, out, err = w.drive(capsys)
    assert rc == 1 and "- AC-007.2: not met — asserts nothing" in out.splitlines(), out + err
    assert "status: building" in spec_text(repo)


def test_a_met_verdict_without_the_test_that_proves_it_is_a_refusal_ac_292_6(tmp_path, monkeypatch, capsys):  # AC-292.6
    repo, w = ready(tmp_path, monkeypatch)
    doc = w.good_reply()
    doc["criteria"][0] = {"id": "AC-007.1", "verdict": "met", "reason": "it is fine"}
    w.reply(doc)
    rc, out, err = w.drive(capsys)
    assert rc == 1 and first(out) == "FINDINGS: round 1 of 3", out + err


def test_a_gap_a_missing_and_an_unreasoned_survivor_verdict_are_refusals_ac_292_6(tmp_path, monkeypatch, capsys):  # AC-292.6
    repo, w = ready(tmp_path, monkeypatch)
    w.fault_result = w.fault(selected=3, tried=3, caught=0, survivors=["src/app.py:2 18 → 19", "src/app.py:2 return age >= 18 → age", "src/app.py:2 x"])
    doc = w.good_reply()
    doc["survivors"] = [{"id": "F1", "verdict": "gap", "reason": "no test pins 18"},
                        {"id": "F2", "verdict": "not observable", "reason": ""}]
    w.reply(doc)
    rc, out, err = w.drive(capsys)
    assert rc == 1, out + err
    lines = out.splitlines()
    assert any(ln.startswith("- F1 src/app.py:2 18 → 19: gap — no test pins 18") for ln in lines)
    assert any(ln.startswith("- F2") for ln in lines)                                   # not observable, but no reason
    assert "- F3: no verdict" in lines


# ---------------- AC-292.7: changed tests and loosened checks need a judgement ----------------

def changed_test_world(tmp_path, monkeypatch):
    repo, w = ready(tmp_path, monkeypatch)
    build_commit(repo, 2)
    git(repo, "rm", "-q", "tests/test_base.py")                                         # a test that exists on main is gone
    git(repo, "commit", "-qm", "test: remove the base test")
    return repo, w


def test_a_removed_main_test_is_listed_for_the_reviewer_and_in_the_report_ac_292_7(tmp_path, monkeypatch, capsys):  # AC-292.7
    repo, w = changed_test_world(tmp_path, monkeypatch)
    w.reply(w.good_reply(changes=["C1"]))
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    (call,) = w.reviews()
    assert "C1" in call["prompt"] and "test removed" in call["prompt"] and "test_base" in call["prompt"]
    text = verification(repo)
    assert "Changed tests and checks" in text and "C1" in text and "test removed" in text and "allowed" in text
    assert "changed tests and checks: 1 listed, all allowed" in out


def test_an_item_without_a_judgement_counts_as_refused_ac_292_7(tmp_path, monkeypatch, capsys):  # AC-292.7
    repo, w = changed_test_world(tmp_path, monkeypatch)
    rc, out, err = w.drive(capsys)                                                       # the reply judges no change
    assert rc == 1, out + err
    assert "- C1: no judgement (counts as refused)" in out.splitlines()
    assert "status: building" in spec_text(repo)


def test_a_refused_item_names_its_reason_ac_292_7(tmp_path, monkeypatch, capsys):  # AC-292.7
    repo, w = changed_test_world(tmp_path, monkeypatch)
    doc = w.good_reply()
    doc["changes"] = [{"id": "C1", "verdict": "refused", "reason": "no criterion needs it"}]
    w.reply(doc)
    rc, out, err = w.drive(capsys)
    assert rc == 1, out + err
    assert any(ln.startswith("- C1 test removed tests/test_base.py:") and ln.endswith("refused — no criterion needs it")
               for ln in out.splitlines())


def test_an_allowed_item_needs_a_criterion_or_a_reason_ac_292_7(tmp_path, monkeypatch, capsys):  # AC-292.7
    repo, w = changed_test_world(tmp_path, monkeypatch)
    doc = w.good_reply()
    doc["changes"] = [{"id": "C1", "verdict": "allowed"}]
    w.reply(doc)
    rc, out, err = w.drive(capsys)
    assert rc == 1, out + err
    assert "status: building" in spec_text(repo)


def test_a_loosened_coverage_limit_is_listed_the_same_way_ac_292_7(tmp_path, monkeypatch, capsys):  # AC-292.7
    repo, w = ready(tmp_path, monkeypatch)
    (repo / "pyproject.toml").write_text("[tool.coverage.report]\nfail_under = 40\n")
    git(repo, "commit", "-qam", "chore: lower the coverage limit")
    doc = w.good_reply()
    doc["changes"] = [{"id": "C1", "verdict": "refused", "reason": "the limit is lower than before"}]
    w.reply(doc)
    rc, out, err = w.drive(capsys)
    assert rc == 1, out + err
    (call,) = w.reviews()
    assert "C1" in call["prompt"] and "coverage lowered" in call["prompt"] and "pyproject.toml" in call["prompt"]
    finding = next(ln for ln in out.splitlines() if ln.startswith("- C1 "))
    assert re.fullmatch(r"- C1 coverage lowered pyproject\.toml:\d+: refused — the limit is lower than before", finding), finding


# ---------------- AC-292.8: three rounds, one limit for every cause ----------------

def test_the_findings_go_back_and_then_all_checks_and_a_new_review_run_again_ac_292_8(tmp_path, monkeypatch, capsys):  # AC-292.8
    repo, w = ready(tmp_path, monkeypatch)
    w.red("lint")
    rc, out, err = w.drive(capsys)
    assert rc == 1 and first(out) == "FINDINGS: round 1 of 3"
    monkeypatch.delenv("FAKE_DEVBOX_RED")
    build_commit(repo, 2)
    rc, out, err = w.drive(capsys)
    assert rc == 0 and first(out).startswith("PASSED: "), out + err
    assert recipes(w) == ["lint", "lint", "typecheck", "test", "security"]             # all four run again on the new commit
    assert len(w.reviews()) == 1


def test_the_fourth_finding_stops_the_build_with_the_commits_kept_ac_292_8(tmp_path, monkeypatch, capsys):  # AC-292.8
    repo, w = ready(tmp_path, monkeypatch)
    w.red("lint")
    for r in (1, 2, 3):
        rc, out, err = w.drive(capsys)
        assert rc == 1 and first(out) == f"FINDINGS: round {r} of 3", out + err
        build_commit(repo, r + 1)
    head = git(repo, "rev-parse", "HEAD")
    rc, out, err = w.drive(capsys)
    assert rc == 4, out + err
    lines = out.splitlines()
    assert lines[0] == "STOPPED: after 3 rounds: 1 open findings"
    assert any(ln.startswith("- lint: red — ") for ln in lines)
    assert f"no PR is opened; the commits stay on {BRANCH}" in lines
    assert git(repo, "rev-parse", BRANCH) == head and "status: building" in spec_text(repo)
    st = w.status(capsys)
    assert st["rounds"] == 3 and st["cap"] == 3 and st["outcome"] == "stopped"
    assert w.reviews() == []


def test_red_checks_and_refusals_share_the_three_rounds_ac_292_8(tmp_path, monkeypatch, capsys):  # AC-292.8
    repo, w = ready(tmp_path, monkeypatch)
    doc = w.good_reply()
    doc["criteria"] = doc["criteria"][:1]
    w.reply(doc)
    rc, out, err = w.drive(capsys)                                                       # round 1: a refusal
    assert rc == 1 and first(out) == "FINDINGS: round 1 of 3"
    build_commit(repo, 2)
    w.red("test")
    rc, out, err = w.drive(capsys)                                                       # round 2: a red check
    assert rc == 1 and first(out) == "FINDINGS: round 2 of 3"
    build_commit(repo, 3)
    monkeypatch.delenv("FAKE_DEVBOX_RED")
    rc, out, err = w.drive(capsys)                                                       # round 3: a refusal
    assert rc == 1 and first(out) == "FINDINGS: round 3 of 3"
    build_commit(repo, 4)
    rc, out, err = w.drive(capsys)                                                       # the next refusal stops
    assert rc == 4 and first(out) == "STOPPED: after 3 rounds: 1 open findings", out + err
    assert "- AC-007.2: no verdict" in out.splitlines()
    assert len(w.reviews()) == 3


def test_a_submit_after_a_passed_review_on_another_tree_adds_a_round_ac_292_8(tmp_path, monkeypatch, capsys):  # AC-292.8
    import detached
    import onesession_state
    repo, w = ready(tmp_path, monkeypatch)
    assert w.drive(capsys)[0] == 0 and onesession_state.rounds(repo, SID) == 0
    monkeypatch.setattr(detached, "cplat_cmd", lambda: ["true"])                       # the detached driver does nothing here
    build_commit(repo, 2)                                                              # code changed after the review
    rc, out, err = w.run(capsys, "submit", SID)
    assert rc == 0, out + err
    assert re.match(r"started: checks and review of [0-9a-f]{7} \(rounds 1 of 3 used\)$", first(out)), out
    assert onesession_state.rounds(repo, SID) == 1


def test_a_changed_tree_passes_again_after_the_spec_is_done_ac_292_11(tmp_path, monkeypatch, capsys):  # AC-292.11
    repo, w = ready(tmp_path, monkeypatch)
    assert w.drive(capsys)[0] == 0 and "status: done" in spec_text(repo)
    build_commit(repo, 2)                                                              # for example the fix of a red CI
    sha = git(repo, "rev-parse", "HEAD")
    rc, out, err = w.drive(capsys)
    assert rc == 0 and first(out).startswith(f"PASSED: {sha[:7]}: "), out + err
    assert len(w.reviews()) == 2 and "status: done" in spec_text(repo) and "**Result:** pass" in verification(repo)
    assert git(repo, "log", "--format=%s").splitlines().count(f"docs(spec): {SID} done") == 1     # nothing to mark twice
    assert git(repo, "status", "--porcelain") == ""


def test_add_round_counts_three_rounds_then_says_stop_ac_292_8(tmp_path, monkeypatch):  # AC-292.8
    import onesession_state
    repo = make_repo(tmp_path, monkeypatch)
    mark(repo)
    assert onesession_state.ROUND_CAP == 3 and onesession_state.rounds(repo, SID) == 0
    assert [onesession_state.add_round(repo, SID, "red check") for _ in range(4)] == [True, True, True, False]
    assert onesession_state.rounds(repo, SID) == 3


# ---------------- AC-292.10: a repeated drive keeps its rounds and repeats nothing that passed ----------------

def test_a_check_and_a_review_that_passed_are_not_repeated_for_the_same_commit_ac_292_10(tmp_path, monkeypatch, capsys):  # AC-292.10
    repo, w = ready(tmp_path, monkeypatch)
    sha = git(repo, "rev-parse", "HEAD")
    assert w.drive(capsys, sha)[0] == 0
    runs, reviews = recipes(w), len(w.reviews())
    rc, out, err = w.drive(capsys, sha)
    assert rc == 0 and first(out).startswith("PASSED: "), out + err
    assert recipes(w) == runs and len(w.reviews()) == reviews and len(w.fault_calls) == 1
    rc, out, err = w.run(capsys, "submit", SID)
    assert rc == 0 and first(out).startswith("passed: "), out + err                  # nothing starts for a tree that passed


def test_an_interrupted_review_resumes_without_the_checks_and_keeps_the_rounds_ac_292_10(tmp_path, monkeypatch, capsys):  # AC-292.10
    repo, w = ready(tmp_path, monkeypatch)
    sha = git(repo, "rev-parse", "HEAD")
    w.reply("this is not json")                                                         # the review fails twice
    rc, out, err = w.drive(capsys, sha)
    assert rc == 4 and first(out).startswith("STOPPED: review failed: "), out + err
    assert len(w.reviews()) == 2 and w.status(capsys)["rounds"] == 0                  # a failed review is no round
    checks = recipes(w)
    w.reply(w.good_reply())
    rc, out, err = w.drive(capsys, sha)                                                 # the same command again
    assert rc == 0 and first(out).startswith("PASSED: "), out + err
    assert recipes(w) == checks and len(w.reviews()) == 3                             # only the review ran again
    assert w.status(capsys)["rounds"] == 0
