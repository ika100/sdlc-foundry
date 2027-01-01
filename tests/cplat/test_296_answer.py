"""Spec 296 acceptance tests: the person answers the question of a person-only refusal with
`cplat dispatch answer <item> --question <file> --answer approve|reject: <reason>` (AC-296.3, AC-296.5), and an unattended session
never does (AC-296.6).

Seam: the dispatcher world of spec 167 (dispatch_world.py, support_266.stopped_spec): spec 7 ended escalated with cause `decision`;
the test seeds the run record of the stop with a refusal item of spec 296 (`person_only`, `lines`, `question`, `proposal`).
Contract: design.md, section `cplat dispatch answer <item> --question <file>`.
"""
import re

import pytest

import answer_records
import runs
from dispatch_world import SLUG, git, world  # noqa: F401  (fixture)
from support_266 import stopped_spec
from support_296 import SKIP_LINES, SKIPPED, encoded, question, read, sha, soft

A = "tests/test_alerts.py"
BEFORE = "def test_alert():  # AC-007.1\n    assert send() == 1\n"
WHY = "adds a skip"
REASON = "the fixture needs the skip"
DIFF = "+1/-0 lines; tests changed: test_alert; assertion lines changed: 0"
ONLY_PERSON = "only the person approves a frozen-test change"


@pytest.fixture(autouse=True)
def person(monkeypatch):
    for var in ("CPLAT_HEADLESS", "CPLAT_UNIT", "CPLAT_SYSTEM_DIR"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture()
def followups(monkeypatch):
    seen = []
    monkeypatch.setattr(runs, "_buffer_followups", lambda items: seen.extend(items))
    return seen


def refusal(sid, content=SKIPPED, *, lines=SKIP_LINES, keep=True, file=A):
    digest = sha(content)
    return {"file": file, "task": "t2", "reason": WHY, "at": "2026-11-10T11:00:00Z", "sha256": digest, "proposed": REASON, "diff": DIFF,
            "spec": sid, "person_only": True, "lines": lines, "question": question(file, WHY, REASON, DIFF, digest, lines),
            "blob": None, "proposal": encoded(content) if keep and content is not None else None}


def stopped(world, **kw):
    sid = stopped_spec(world, reason=f"{A}: frozen acceptance test change refused ({WHY})")
    rid = runs.start("ship", repo=SLUG, spec=sid)
    runs.phase(rid, "build")
    runs.finish(rid, "escalated", escalation={"reason": f"{A}: frozen acceptance test change refused ({WHY})", "cause": "decision"},
                fields={"deferred_test_refusals": [refusal(sid, **kw)]})
    wt = world.worktree("spec-007")
    return sid, wt, wt / "docs" / "specs" / sid / "spec.md"


def answer(world, text, file=A):
    return world.run("answer", "spec-7", "--question", file, "--answer", text)


def changelog(path):
    return re.findall(r'^- \d{4}-\d\d-\d\d answer to the stop of spec-007\.1 approved by the user: "(.*)"$', path.read_text(), re.M)


def closed(sid):
    """`cplat needs` holds the question of the file as answered."""
    import frozen_need
    import runlist
    asked = [soft(q) for q in frozen_need.spec_questions(runlist.collect(30, repo=SLUG, spec=sid)["runs"], SLUG, sid)]
    return [q["key"] for q in asked] == [A] and all(q["answered"] is True for q in asked)


def resume_answer(wt):
    """What the next start of the unit hands its session: the answers of the stop, `<text> (<file>)`."""
    import dispatch_state
    import dispatch_units
    unit = dispatch_state.read_unit(wt) or {}
    return dispatch_units.stop_answer({"kind": "ship", "status": "escalated", "answers": unit.get("answers")})


def nothing_recorded(sid, wt, spec_md, followups, file=A):
    assert changelog(spec_md) == []
    assert not (wt / file).exists() or (wt / file).read_text() == BEFORE
    assert answer_records.entries(SLUG, sid) == [] and followups == []


# ---------------- AC-296.3: approve ----------------

def test_an_approve_writes_the_proposed_content_and_a_bound_line_in_one_commit_ac_296_3(world, followups):  # AC-296.3
    sid, wt, spec_md = stopped(world)
    r = answer(world, "approve")
    assert r.rc == 0, r
    assert f"answered {A}: spec 007; it goes on from build" in r.lines
    assert read(wt / A) == SKIPPED
    assert changelog(spec_md) == [f"approve ({A}, lines {SKIP_LINES}, sha256 {sha(SKIPPED)})"]
    changed = git(wt, "show", "--name-only", "--format=", "HEAD").split()
    assert A in changed and f"docs/specs/{sid}/spec.md" in changed
    assert any("Undo: git -C" in ln for ln in r.lines)
    assert closed(sid)


def test_an_approve_is_recorded_in_the_ledger_and_trusted_ac_296_3(world, followups):  # AC-296.3
    sid, wt, spec_md = stopped(world)
    assert answer(world, "approve").rc == 0
    entries = [soft(e) for e in answer_records.entries(SLUG, sid)]
    assert len(entries) == 1
    entry = entries[0]
    assert (entry["file"], entry["sha256"], entry["lines"], entry["verdict"]) == (A, sha(SKIPPED), SKIP_LINES, "approve")
    assert entry["commit"] == git(wt, "rev-parse", "HEAD")
    assert any(sha(SKIPPED) in text for text in answer_records.trusted_answers(wt, sid))


def test_an_approve_buffers_the_followup_line_ac_296_3(world, followups):  # AC-296.3
    sid, _, _ = stopped(world)
    assert answer(world, "approve").rc == 0
    assert len(followups) == 1
    line = soft(followups[0])
    assert (line["followup"], line["file"], line["sha256"], line["verdict"], line["spec"]) == ("frozen-test-answer", A, sha(SKIPPED), "approve", sid)


def test_an_approved_deletion_removes_the_file_ac_296_3(world, followups):  # AC-296.3
    sid, wt, _ = stopped(world, content=None, lines="deleted")
    (wt / "tests").mkdir(exist_ok=True)
    (wt / A).write_text(BEFORE)
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "test(007): acceptance tests for AC-007.1")
    r = answer(world, "approve")
    assert r.rc == 0, r
    assert not (wt / A).exists()


def test_a_proposal_that_is_no_longer_kept_is_refused_ac_296_3(world, followups):  # AC-296.3
    sid, wt, spec_md = stopped(world, keep=False)
    r = answer(world, "approve")
    assert r.rc == 1
    assert (f"the proposed content of {A} (sha256 {sha(SKIPPED)[:12]}) is no longer kept: approve it with "
            f"cplat spec test-diff --approve {A} in the run's checkout") in r.out + r.err
    nothing_recorded(sid, wt, spec_md, followups)


# ---------------- AC-296.5: reject, and an answer that is neither ----------------

def test_a_reject_puts_the_file_back_and_records_the_reason_ac_296_5(world, followups):  # AC-296.5
    sid, wt, spec_md = stopped(world)
    (wt / "tests").mkdir(exist_ok=True)
    (wt / A).write_text(BEFORE)
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "test(007): acceptance tests for AC-007.1")
    (wt / A).write_text(SKIPPED)                                         # the run committed the refused content (#1566)
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "test(007): skip the hook test")
    r = answer(world, "reject: the skip hides a defect")
    assert r.rc == 0, r
    assert (wt / A).read_text() == BEFORE
    assert changelog(spec_md) == [f"reject: the skip hides a defect ({A}, lines {SKIP_LINES}, sha256 {sha(SKIPPED)})"]
    entries = [soft(e) for e in answer_records.entries(SLUG, sid)]
    assert len(entries) == 1
    assert (entries[0]["file"], entries[0]["verdict"], entries[0]["sha256"]) == (A, "reject", sha(SKIPPED))
    assert len(followups) == 1
    line = soft(followups[0])
    assert (line["followup"], line["verdict"], line["file"], line["sha256"]) == ("frozen-test-answer", "reject", A, sha(SKIPPED))
    assert f"answered {A}: spec 007; it goes on from build" in r.lines
    assert closed(sid)
    assert resume_answer(wt) == f"reject: the skip hides a defect ({A})"     # the reason reaches the next coder


@pytest.mark.parametrize("text", ["maybe", "yes", "no", "rejected", "reject:", "reject"])
def test_an_answer_that_is_neither_approve_nor_reject_leaves_the_question_open_ac_296_5(world, followups, text):  # AC-296.5
    sid, wt, spec_md = stopped(world)
    r = answer(world, text)
    assert r.rc == 1 and "answer 'approve' or 'reject: <reason>'" in r.out + r.err
    nothing_recorded(sid, wt, spec_md, followups)


# ---------------- AC-296.6: an unattended session never answers ----------------

@pytest.mark.parametrize("var, value", [("CPLAT_HEADLESS", "1"), ("CPLAT_UNIT", "verification")])
@pytest.mark.parametrize("text", ["approve", "reject: no", "maybe"])
def test_an_unattended_answer_is_refused_and_records_nothing_ac_296_6(world, followups, monkeypatch, var, value, text):  # AC-296.6
    sid, wt, spec_md = stopped(world)
    monkeypatch.setenv(var, value)
    r = answer(world, text)
    assert r.rc == 1 and ONLY_PERSON in r.out + r.err, r
    nothing_recorded(sid, wt, spec_md, followups)


def test_a_system_ship_coordinators_answer_is_refused_and_records_nothing_ac_296_6(world, followups, monkeypatch, tmp_path):  # AC-296.6
    sid, wt, spec_md = stopped(world)
    monkeypatch.setenv("CPLAT_SYSTEM_DIR", str(tmp_path))
    r = answer(world, "approve")
    assert r.rc == 1 and ONLY_PERSON in r.out + r.err, r
    nothing_recorded(sid, wt, spec_md, followups)


# ---------------- AC-296.9 (guard): the other questions keep their free-text answers ----------------

def test_a_question_an_answer_settles_keeps_its_free_text_answer_ac_296_9(world, followups):  # AC-296.9
    sid = stopped_spec(world, reason=f"{A}: frozen acceptance test change refused (assertion lines changed)")
    rid = runs.start("ship", repo=SLUG, spec=sid)
    runs.phase(rid, "build")
    old = {"file": A, "task": "t2", "reason": "assertion lines changed (no answer names this file)", "at": "2026-11-10T11:00:00Z",
           "sha256": "a" * 64, "proposed": "the fixture", "diff": "+1/-1 lines", "spec": sid}
    runs.finish(rid, "escalated", escalation={"reason": f"{A}: frozen acceptance test change refused (assertion lines changed)",
                                              "cause": "decision"}, fields={"deferred_test_refusals": [old]})
    r = answer(world, "yes, apply it")
    assert r.rc == 0, r
    spec_md = world.worktree("spec-007") / "docs" / "specs" / sid / "spec.md"
    assert changelog(spec_md) == [f"yes, apply it ({A})"]
