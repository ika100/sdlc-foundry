"""Spec 287 acceptance tests: failed benchmark, journey and escalated unattended runs get a transcript review (AC-287.1 to AC-287.5).

Seams (design.md): `runs_review_select.select` / `rule_text`, the `cplat platform runs review` command, the closing line of
`runs benchmark`, `runs journey end` and `cplat headless`, and a fake `claude` for the reviewer session (`review_world.Reviewer`).
Run records are written into the in-memory run store of spec 087. The retro side is in test_287_retro_causes.py."""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import feedback
import runs
import ship
from retro_world import rid
from review_world import (CLASSES, ENDED, NOW, OTHER, SID, STARTED, bench_rec, claude, cli, finish_run, ledger, put, review_files,  # noqa: F401
                          review_mod, run_files, seed_transcripts, select_mod, text)
from test_286_bench_run import FAIL, PASS, grader  # noqa: F401  (fixture)
from test_headless import fake_claude, repo as hl_repo, set_state  # noqa: F401  (fixtures)
from test_runs import BEARER, SECRET, buffered_lines, clock, mem, store  # noqa: F401  (fixtures)
from test_runs_report import rec
from test_runs_usage_bench import world  # noqa: F401  (fixture)
from usage_support import projects  # noqa: F401  (fixture)


@pytest.fixture()
def w(store, clock, projects, claude, monkeypatch):  # noqa: F811
    """2026-10-24T12:00Z, the run's and another session's transcripts on disk, a reviewer that answers `wrong-result`."""
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    clock.set(NOW)
    seed_transcripts(projects)
    return SimpleNamespace(store=store, clock=clock, projects=projects, claude=claude)


def journey_rec(name="j1", outcome="done", wall=60.0, cost=5.0, platform_rounds=0, **extra):
    rounds = [{"kind": "fix-round", "cause": "platform", "note": "x"}] * platform_rounds + [{"kind": "ci-rerun", "cause": "code", "note": "y"}]
    return rec(rid(name, ENDED), ENDED, kind="journey", outcome=outcome, mode="interactive",
               journey={"total": {"wall_minutes": wall}, "stages": [{"id": "1.build", "extra_rounds": rounds}]},
               usage={"totals": {"cost_usd": cost}, "sessions": []}, **extra)


def headless_rec(name="h1", outcome="escalated", ships=(), kind="headless", mode="headless"):
    return rec(rid(name, ENDED), ENDED, kind=kind, outcome=outcome, mode=mode, ships=list(ships))


def pick(record, selected=()):
    return select_mod.select(record, lambda run_id: run_id in selected)


# ---------------- AC-287.1: which runs are selected ----------------

@pytest.mark.parametrize("record, want", [
    (bench_rec(outcome="failed"), "benchmark"),
    (bench_rec(outcome="escalated"), "benchmark"),
    (bench_rec(outcome="done", benchmark={"grade": {"passed": 2, "total": 3, "failing": ["t1"], "commit": "a" * 40, "error": None}}), "benchmark"),
    (bench_rec(outcome="done", benchmark={"grade": {"passed": None, "total": None, "failing": [], "commit": "a" * 40, "error": "timed out"}}), "benchmark"),
    (bench_rec(outcome="done", benchmark={"grade": {"passed": 3, "total": 3, "failing": [], "commit": "a" * 40, "error": None}}), None),
    (bench_rec(outcome="done", benchmark={"grade": None}), None),
    (bench_rec(outcome="done"), None),
    (journey_rec(outcome="abandoned"), "journey"),
    (journey_rec(outcome="escalated"), "journey"),
    (journey_rec(wall=90.1), "journey"),
    (journey_rec(wall=90.0), None),
    (journey_rec(cost=14.01), "journey"),
    (journey_rec(cost=14.0), None),
    (journey_rec(cost="unknown"), None),
    (journey_rec(platform_rounds=1), "journey"),
    (journey_rec(platform_rounds=0), None),
    (headless_rec(outcome="escalated"), "headless-escalated"),
    (headless_rec(outcome="done"), None),
    (headless_rec(outcome="failed"), None),
    (headless_rec(outcome="escalated", kind="ship"), "headless-escalated"),
    (headless_rec(outcome="escalated", mode="interactive", kind="ship"), None),
    (rec("s1", ENDED, kind="ship", outcome="failed"), None),
    (rec("s2", ENDED, kind="ship", outcome="escalated", escalation={"reason": "x", "cause": "code"}), None),
    (rec("s3", ENDED, kind="ship", outcome="done"), None),
])
def test_selection_follows_the_rules_of_the_spec_ac_287_1(record, want):  # AC-287.1
    assert pick(record) == want


def test_a_headless_record_whose_driven_ship_run_is_selected_is_not_selected_again_ac_287_1():  # AC-287.1
    h = headless_rec(ships=["ship-1", "ship-2"])
    assert pick(h, selected={"ship-2"}) is None
    assert pick(h, selected={"other"}) == "headless-escalated"
    assert pick(h) == "headless-escalated"


def test_every_finished_run_that_is_selected_is_queued_and_no_other_is_read_ac_287_1(w, capsys):  # AC-287.1
    grade_bad = {"grade": {"passed": 1, "total": 2, "failing": ["t"], "commit": "a" * 40, "error": None}}
    grade_ok = {"grade": {"passed": 2, "total": 2, "failing": [], "commit": "a" * 40, "error": None}}
    journey = lambda wall: {"journey": {"total": {"wall_minutes": wall}, "stages": []}}   # noqa: E731
    selected = [finish_run("benchmark", "failed"),
                finish_run("benchmark", "done", fields={"benchmark": grade_bad}),
                finish_run("journey", "abandoned", fields=journey(10.0)),
                finish_run("journey", "done", fields=journey(95.0)),
                finish_run("headless", "escalated", mode="headless", escalation={"reason": "stuck", "cause": "decision"})]
    others = [finish_run("benchmark", "done", fields={"benchmark": grade_ok}),
              finish_run("benchmark", "done"),
              finish_run("journey", "done", fields=journey(90.0)),
              finish_run("headless", "done", mode="headless"),
              finish_run("ship", "escalated", escalation={"reason": "stuck", "cause": "decision"}),
              finish_run("ship", "failed")]
    capsys.readouterr()
    assert cli("review", "--pending") == 0
    out = text(capsys)
    for run_id in selected:
        assert f"review {run_id}: unreviewable (no session recorded)" in out, run_id
    for run_id in others:
        assert run_id not in out, run_id
    assert w.claude.calls == []                     # no session recorded: no reviewer session, and no done run is read


def test_a_headless_run_whose_ship_run_is_selected_is_reviewed_once_ac_287_1(w, capsys, monkeypatch):  # AC-287.1
    h = runs.start("headless", repo="acme/shop-api", mode="headless")
    monkeypatch.setenv("CPLAT_RUN_PARENT", h)
    monkeypatch.setenv("CPLAT_HEADLESS", "1")
    child = runs.start("ship", repo="acme/shop-api")
    monkeypatch.delenv("CPLAT_RUN_PARENT")
    monkeypatch.delenv("CPLAT_HEADLESS")
    runs.finish(child, "escalated", escalation={"reason": "tests red", "cause": "code"})
    runs.finish(h, "escalated", escalation={"reason": "tests red", "cause": "code"})
    capsys.readouterr()
    assert cli("review", "--pending") == 0
    out = text(capsys)
    assert f"review {child}:" in out and h not in out


def test_at_most_20_runs_a_week_are_reviewed_and_the_rest_stay_pending_ac_287_1(w, capsys):  # AC-287.1
    ledger([(f"seed-{i}", "2026-10-22T10:00:00Z") for i in range(20)])
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 1
    assert "weekly limit" in text(capsys)
    assert w.claude.calls == []
    (stored,) = review_files(w.store).values()
    assert stored["run_id"] == run_id and stored["status"] == "pending" and stored["reason"] == "weekly limit"
    assert stored["class"] is None and stored["finding"] is None and stored["evidence"] is None


def test_the_nineteenth_review_of_a_week_and_any_of_the_week_before_are_allowed_ac_287_1(w, capsys):  # AC-287.1
    ledger([(f"seed-{i}", "2026-10-22T10:00:00Z") for i in range(19)] + [(f"old-{i}", "2026-10-18T23:59:59Z") for i in range(5)])
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0
    assert len(w.claude.calls) == 1
    ledger([(f"old-{i}", "2026-10-18T23:59:59Z") for i in range(30)])
    other = put(w.store, bench_rec("b2"))
    assert cli("review", other) == 0
    assert len(w.claude.calls) == 2


def test_pending_reviews_stop_at_the_weekly_limit_and_say_so_ac_287_1(w, capsys):  # AC-287.1
    ledger([(f"seed-{i}", "2026-10-22T10:00:00Z") for i in range(20)])
    run_id = finish_run("benchmark", "failed")
    capsys.readouterr()
    assert cli("review", "--pending") == 0
    out = text(capsys)
    assert f"review {run_id}: pending (weekly limit)" in out and "pending 1" in out
    assert w.claude.calls == []


# ---------------- AC-287.2: the reviewer session and the closing line ----------------

def test_a_failed_benchmark_is_reviewed_at_its_end_by_a_read_only_haiku_session_ac_287_2(world, store, grader, claude, projects, capsys):  # AC-287.2
    grader.answers = [FAIL]
    claude.answer(session="bench-session")
    assert runs.main(["benchmark", "build"]) == 1                      # the exit code of the run is the run's own
    lines = capsys.readouterr().out.rstrip("\n").splitlines()
    (record,) = [r for r in run_files(store).values() if r["kind"] == "benchmark"]
    assert lines[-1] == f"review: {record['run_id']} wrong-result"
    assert any(ln.startswith("benchmark build ") and "failing: " in ln for ln in lines[:-1])      # the run's own output stays
    (seen,) = claude.calls
    argv = seen["argv"]
    assert argv[argv.index("--model") + 1] == "haiku"
    assert argv[argv.index("--tools") + 1] == "Read,Grep,Glob"
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert claude.timeouts == [600]


def test_a_passing_benchmark_is_not_read_and_prints_no_review_line_ac_287_2(world, store, grader, claude, capsys):  # AC-287.2
    grader.answers = [PASS]
    assert runs.main(["benchmark", "build"]) == 0
    assert "review:" not in capsys.readouterr().out
    assert claude.calls == []
    assert cli("review", "--pending") == 0                                # a done run within its grade is never queued
    assert "no pending reviews" in text(capsys) and claude.calls == []


def test_the_reviewer_sees_only_a_temporary_copy_of_the_runs_transcripts_ac_287_2(w, monkeypatch, capsys):  # AC-287.2
    monkeypatch.setenv("GH_TOKEN", "ghp_abc123abc123abc123abc123abc123")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_abc123abc123abc123abc123abc123")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "some-session")
    monkeypatch.setenv("CPLAT_RUN_PARENT", "20261024T000000Z-deadbeef")
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0
    (seen,) = w.claude.calls
    assert f"{SID}.jsonl" in [Path(f).name for f in seen["files"]]
    assert any(f.endswith(".jsonl") and "agent-x1" in f for f in seen["files"])          # the subagent transcripts come along
    assert not any(OTHER in f for f in seen["files"])                                   # no other session
    assert all(f.endswith((".jsonl", ".meta.json")) for f in seen["files"])
    assert not Path(seen["cwd"]).resolve().is_relative_to(w.projects.resolve())         # not the real projects folder
    assert not Path(seen["cwd"]).exists()                                               # the copy is gone afterwards
    names = set(seen["env"])
    assert not names & {"GH_TOKEN", "GITHUB_TOKEN", "CLAUDE_CODE_SESSION_ID"} and not {n for n in names if n.startswith("CPLAT_")}
    argv = seen["argv"]
    assert argv[argv.index("--setting-sources") + 1] == "project" and "--max-turns" in argv
    assert os.environ["GH_TOKEN"]                                                       # the caller's own environment is untouched


def test_the_model_option_names_another_reviewer_model_ac_287_2(w, capsys):  # AC-287.2
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id, "--model", "sonnet") == 0
    (seen,) = w.claude.calls
    assert seen["argv"][seen["argv"].index("--model") + 1] == "sonnet"
    (stored,) = review_files(w.store).values()
    assert stored["model"] == "sonnet"


def test_an_abandoned_journey_ends_as_before_plus_one_closing_line_ac_287_2(w, capsys):  # AC-287.2
    assert runs.main(["journey", "begin", "--at", STARTED]) == 0
    capsys.readouterr()
    assert runs.main(["journey", "end", "--outcome", "abandoned", "--at", "2026-10-24T10:05:00Z"]) == 0
    lines = capsys.readouterr().out.rstrip("\n").splitlines()
    (record,) = [r for r in run_files(w.store).values() if r["kind"] == "journey"]
    assert lines[0] == f"journey {record['run_id']}: abandoned"
    assert lines[-1] == f"review: {record['run_id']} unreviewable (no session recorded)"
    assert w.claude.calls == []


def test_an_escalated_headless_run_ends_with_the_closing_line_ac_287_2(hl_repo, tmp_path, monkeypatch, store, clock, capsys):  # AC-287.2
    import headless
    monkeypatch.delenv("CPLAT_REVIEW", raising=False)
    ship.start(hl_repo, "7", True)
    set_state(hl_repo, phase="land", escalated="merge conflict in alerts.go")
    fake_claude(tmp_path, monkeypatch, "true")
    code = headless.main(["/svc:ship 7", "--repo", str(hl_repo)])
    (h,) = [r for r in run_files(store).values() if r["kind"] == "headless"]
    assert h["outcome"] == "escalated"
    last = capsys.readouterr().out.rstrip("\n").splitlines()[-1]
    assert last == f"review: {h['run_id']} unreviewable (no session recorded)"
    monkeypatch.setenv("CPLAT_REVIEW", "off")
    assert headless.main(["/svc:ship 7", "--repo", str(hl_repo)]) == code      # the review never changes the exit code


def test_no_closing_line_and_no_session_when_the_review_is_off_ac_287_2(world, store, grader, claude, monkeypatch, capsys):  # AC-287.2
    monkeypatch.setenv("CPLAT_REVIEW", "off")
    grader.answers = [FAIL]
    assert runs.main(["benchmark", "build"]) == 1
    assert "review:" not in capsys.readouterr().out
    assert claude.calls == []
    assert cli("review", "--pending") == 0                                 # the run is still queued for a later review
    assert len(claude.calls) == 1


# ---------------- AC-287.3: the accepted review ----------------

def test_an_accepted_answer_is_stored_with_every_field_ac_287_3(w, capsys):  # AC-287.3
    w.claude.answer(klass="agent-behaviour", step="build", finding="the coder stopped after the first red test")
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0
    assert f"review {run_id}: agent-behaviour" in text(capsys)
    files = review_files(w.store)
    (path, r), = files.items()
    assert path.startswith("runs/2026/10/24/") and Path(path).name.startswith(f"{run_id}.review.")
    assert r["followup"] == "review" and r["run_id"] == run_id and r["at"] == NOW and r["status"] == "reviewed"
    assert r["model"] == "haiku" and r["class"] == "agent-behaviour" and r["reason"] is None
    assert r["evidence"] == f"{SID} build" and r["finding"] == "the coder stopped after the first red test"


@pytest.mark.parametrize("klass", CLASSES)
def test_every_class_of_the_list_is_accepted_ac_287_3(w, klass):  # AC-287.3
    w.claude.answer(klass=klass)
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0
    assert [r["class"] for r in review_files(w.store).values()] == [klass]


def test_the_step_may_be_unphased_and_a_long_finding_is_cut_to_300_characters_ac_287_3(w):  # AC-287.3
    finding = " ".join(["finding"] * 70)                         # words: one run of 40 or more characters is redacted as a key
    w.claude.answer(step="unphased", finding=finding)
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0
    (r,) = review_files(w.store).values()
    assert r["evidence"] == f"{SID} unphased" and len(finding) > 300 and r["finding"] == finding[:300]


@pytest.mark.parametrize("answer, message", [
    ({"klass": "bad-luck"}, 'class "bad-luck" is not a cause class'),
    ({"session": OTHER}, f"session {OTHER} is not one of the run's sessions"),
    ({"session": None, "step": None}, "no evidence pointer"),
    ({"step": None}, "no evidence pointer"),
    ({"step": "deploy"}, 'step "deploy" is not a phase or stage of the run'),
    ({"finding": ""}, "no finding"),
])
def test_a_bad_answer_is_rejected_names_the_fault_and_leaves_the_run_pending_ac_287_3(w, capsys, answer, message):  # AC-287.3
    w.claude.answer(**answer)
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 1
    assert message in text(capsys)
    assert review_files(w.store) == {}
    w.claude.answer()                                             # a later run of the review finds the run still pending
    assert cli("review", "--pending") == 0
    assert len(w.claude.calls) == 2 and [r["status"] for r in review_files(w.store).values()] == ["reviewed"]


def test_an_answer_without_a_review_object_is_rejected_ac_287_3(w, capsys):  # AC-287.3
    w.claude.reply("I could not find anything wrong, the run looks fine.")
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 1
    assert "the answer holds no review object" in text(capsys)
    assert review_files(w.store) == {}


def test_a_rejected_answer_is_named_in_the_closing_line_and_does_not_change_the_exit_ac_287_3(world, store, grader, claude, capsys):  # AC-287.3
    grader.answers = [FAIL]
    claude.answer(klass="bad-luck", session="bench-session")
    assert runs.main(["benchmark", "build"]) == 1
    last = capsys.readouterr().out.rstrip("\n").splitlines()[-1]
    assert last.startswith("review: ") and 'pending (answer rejected: class "bad-luck" is not a cause class)' in last
    assert review_files(store) == {}


# ---------------- AC-287.4: redaction, the private store, the buffer ----------------

def test_a_secret_in_the_finding_is_stored_redacted_as_cplat_feedback_does_ac_287_4(w, capsys):  # AC-287.4
    finding = f"the session printed {SECRET} and later sent {BEARER} to the server"
    w.claude.answer(finding=finding)
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0
    (r,) = review_files(w.store).values()
    assert "<redacted>" in r["finding"] and r["finding"] == feedback.redact(finding)[:300]
    blob = "".join(w.store.files.values()) + text(capsys)
    assert "ghp_abc123" not in blob and "abcdefghijklmnop1234567890" not in blob


def test_the_review_sits_next_to_the_run_record_and_the_record_gains_no_text_ac_287_4(w):  # AC-287.4
    record = bench_rec()
    run_id = put(w.store, record)
    before = dict(w.store.files)
    assert cli("review", run_id) == 0
    new = {p: t for p, t in w.store.files.items() if p not in before}
    assert len(new) == 1
    (path,) = new
    assert path.rsplit("/", 1)[0] == "runs/2026/10/24" and Path(path).name.startswith(f"{run_id}.review.")
    assert all(w.store.files[p] == t for p, t in before.items())        # the run record is unchanged


@pytest.mark.parametrize("why", ["unset", "public", "unreachable"])
def test_a_review_is_buffered_when_the_store_is_not_usable_ac_287_4(world, store, grader, claude, monkeypatch, why):  # AC-287.4
    monkeypatch.setenv("CPLAT_REVIEW", "off")
    grader.answers = [FAIL]
    assert runs.main(["benchmark", "build"]) == 1
    (record,) = [r for r in run_files(store).values() if r["kind"] == "benchmark"]
    if why == "unset":
        monkeypatch.delenv("CPLAT_RUNS_REPO")
    elif why == "public":
        store.vis = "public"
    else:
        store.reachable = False
    monkeypatch.delenv("CPLAT_REVIEW")
    claude.answer(session="bench-session")
    before = set(store.files)
    assert cli("review", record["run_id"]) == 0
    assert set(store.files) == before                                    # nothing reached a store that is not private and reachable
    (line,) = [ln for ln in buffered_lines() if ln.get("followup") == "review"]
    assert line["run_id"] == record["run_id"] and line["class"] == "wrong-result" and line["status"] == "reviewed"


def test_a_second_review_needs_again_and_replaces_the_first_ac_287_4(w, capsys):  # AC-287.4
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0
    (first,) = review_files(w.store).items()
    w.claude.answer(klass="spec-gap", finding="the task text was ambiguous")
    assert cli("review", run_id) == 1
    out = text(capsys)
    assert f"run {run_id} already has a review (wrong-result)" in out and f"cplat platform runs review {run_id} --again" in out
    assert len(w.claude.calls) == 1
    assert cli("review", run_id, "--again") == 0
    files = review_files(w.store)
    assert list(files) == [first[0]]                                     # the same path: the earlier review is replaced
    assert files[first[0]]["class"] == "spec-gap" and files[first[0]]["finding"] == "the task text was ambiguous"


def test_again_inside_the_same_week_does_not_count_twice_against_the_limit_ac_287_4(w):  # AC-287.4
    ledger([(f"seed-{i}", "2026-10-22T10:00:00Z") for i in range(19)])
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0                                    # the 20th session of the week
    assert cli("review", run_id, "--again") == 0                         # the run has a session this week already
    assert len(w.claude.calls) == 2


# ---------------- AC-287.5: unreviewable runs, failed sessions, the command ----------------

def test_a_run_without_readable_transcripts_is_stored_unreviewable_and_starts_no_session_ac_287_5(w, capsys):  # AC-287.5
    run_id = put(w.store, bench_rec(sessions=("cccccccc-1111-2222-3333-444444444444",)))
    assert cli("review", run_id) == 0
    assert f"review {run_id}: unreviewable (transcript not found)" in text(capsys)
    assert w.claude.calls == []
    (r,) = review_files(w.store).values()
    assert r["status"] == "unreviewable" and r["reason"] == "transcript not found"
    assert r["class"] is None and r["evidence"] is None and r["finding"] is None and r["model"] is None


def test_an_unreadable_transcript_is_stored_unreviewable_and_starts_no_session_ac_287_5(w, capsys):  # AC-287.5
    (transcript,) = w.projects.rglob(f"{SID}.jsonl")
    transcript.unlink()
    transcript.mkdir()                                  # a directory in place of the file: it cannot be read
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 0
    assert f"review {run_id}: unreviewable (transcript unreadable)" in text(capsys)
    assert w.claude.calls == []
    (r,) = review_files(w.store).values()
    assert r["status"] == "unreviewable" and r["reason"] == "transcript unreadable"


def test_a_run_with_no_recorded_session_is_unreviewable_ac_287_5(w, capsys):  # AC-287.5
    run_id = put(w.store, bench_rec(sessions=()))
    assert cli("review", run_id) == 0
    assert "unreviewable (no session recorded)" in text(capsys)
    assert w.claude.calls == []


def test_when_only_some_transcripts_are_readable_the_reviewer_gets_those_ac_287_5(w):  # AC-287.5
    run_id = put(w.store, bench_rec(sessions=(SID, "cccccccc-1111-2222-3333-444444444444")))
    assert cli("review", run_id) == 0
    (seen,) = w.claude.calls
    assert f"{SID}.jsonl" in [Path(f).name for f in seen["files"]]


@pytest.mark.parametrize("mode, hang, message", [("login", False, "no Claude credential"), ("crash", False, "reviewer failed"),
                                                 ("ok", True, "reviewer timed out after 10 min")])
def test_a_failed_session_stores_nothing_and_a_later_pending_review_finishes_it_ac_287_5(w, capsys, mode, hang, message):  # AC-287.5
    w.claude.fail_with(mode)
    w.claude.hang = hang
    run_id = put(w.store, bench_rec())
    assert cli("review", run_id) == 1
    assert message in text(capsys)
    assert review_files(w.store) == {}
    w.claude.mode, w.claude.hang = "ok", False
    w.claude.answer()
    assert cli("review", "--pending") == 0
    out = text(capsys)
    assert f"review {run_id}: wrong-result" in out and "reviewed 1, unreviewable 0, pending 0" in out
    assert [r["status"] for r in review_files(w.store).values()] == ["reviewed"]
    assert cli("review", "--pending") == 0
    assert "no pending reviews" in text(capsys)


def test_pending_reviews_go_oldest_first_ac_287_5(w, capsys):  # AC-287.5
    first = runs.start("benchmark", repo="acme/shop-api")
    second = runs.start("benchmark", repo="acme/shop-api")
    w.clock.tick(60)
    runs.finish(second, "failed")                       # `second` ends first
    w.clock.tick(60)
    runs.finish(first, "failed")
    capsys.readouterr()
    assert cli("review", "--pending") == 0
    out = text(capsys)
    assert out.index(second) < out.index(first) and "unreviewable 2" in out


def test_nothing_pending_says_so_ac_287_5(w, capsys):  # AC-287.5
    assert cli("review", "--pending") == 0
    assert "no pending reviews" in text(capsys)


def test_a_run_that_was_not_selected_is_refused_naming_the_rule_and_is_not_read_ac_287_5(w, capsys):  # AC-287.5
    run_id = put(w.store, bench_rec(outcome="done"))
    assert cli("review", run_id) == 1
    out = text(capsys)
    assert f"run {run_id} was not selected for review (AC-287.1)" in out and "only failed or wrongly graded benchmark runs" in out
    assert w.claude.calls == [] and review_files(w.store) == {}


def test_a_run_that_is_nowhere_is_an_error_ac_287_5(w, capsys):  # AC-287.5
    assert cli("review", "20261024T000000Z-00000000") == 1
    assert "run 20261024T000000Z-00000000 not found on this machine or in the run store" in text(capsys)


def test_a_run_of_an_earlier_day_is_found_in_the_store_ac_287_5(w, capsys):  # AC-287.5
    old = bench_rec("b9", ended="2026-10-20T11:00:00Z")
    run_id = put(w.store, old)
    assert cli("review", run_id) == 0
    (path,) = review_files(w.store)
    assert path.startswith("runs/2026/10/20/")                          # the review sits on the day the run ended
