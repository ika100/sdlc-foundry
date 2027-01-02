"""Spec 296 acceptance tests: `cplat spec test-diff --defer` asks one question for a person-only refusal (AC-296.1), applies the
person's recorded `approve` of exactly that content (AC-296.3, AC-296.4), refuses a rejected content without a question
(AC-296.5), never takes an unattended answer (AC-296.6) and keeps `--approve` refused for an unattended session (AC-296.9).

Seams: `cplat spec test-diff <red> --defer <file> --task T --reason R` and `cplat spec test-diff <red>` (`spec.main`) in the world of
spec 239 (a repo on its feature branch, a bare `origin`, the run record, the approvals file under the git dir). A bound answer is
the Changelog line `answer to the stop of <unit> approved by the user: "<text> (<file>, lines <ranges>, sha256 <64 hex>)"` that a
recorded answer commit added (support_296.person_answer). Contract: design.md, section `cplat spec test-diff --defer`.
"""
import json

import pytest

import spec
import testdiff_defer
from support_239 import CHANGED_VALUE, FILE, OLD, SPEC, WHY, git, world  # noqa: F401  (fixture)
from support_296 import (FEWER, FEWER_LINES, NEW_FILE, NEW_TEXT, SKIP_LINES, SKIPPED, bound_text, decoded, person_answer, question,
                         refusals, sha, soft)

NO_ANSWER = "assertion lines changed (no answer names this file)"
NO_COMPARE = "no comparable content"
ASKED = f"Approve this change of {FILE}, lines "                         # the question of AC-296.1 is asked
FIX = ("  fix: an unattended run records a frozen-test fix with --defer (cplat spec test-diff --defer <file> --task <task> "
       "--reason '<the defect>'); --defer applies a retag an approved spec records, an answer the person recorded and the "
       "person's recorded approve of that exact content; a refused --defer escalates with cause decision and the question it prints")


def applied_line(lines):
    return f"{FILE}: approved by the user (recorded answer of {spec.today()}, lines {lines})"


def why_of(out, file=FILE):
    prefix = f"{file}: refused — "
    (line,) = [ln for ln in out.splitlines() if ln.startswith(prefix)]
    return line[len(prefix):]


def nothing_applied(world):
    assert world.approvals() == {} and world.run_items("approved_test_diffs") == [] and world.ledger() == []


# ---------------- AC-296.1: one question, with the file and the lines named ----------------

CASES = {
    "skip": (FILE, SKIPPED, SKIP_LINES),
    "fewer": (FILE, FEWER, FEWER_LINES),
    "new": (NEW_FILE, NEW_TEXT, "1-2"),
    "deleted": (FILE, None, "deleted"),
}


def make_change(world, file, content):
    if content is None:
        (world.root / file).unlink()
    else:
        world.write(content, file)


@pytest.mark.parametrize("case", list(CASES))
def test_a_person_only_refusal_asks_one_question_naming_file_lines_and_sha_ac_296_1(world, case):  # AC-296.1
    file, content, lines = CASES[case]
    world.unattended()
    world.with_run()
    make_change(world, file, content)
    rc, out, _ = world.defer(file)
    assert rc == 1
    why = why_of(out, file)
    summary = testdiff_defer.diff_summary(OLD, content) if case in ("skip", "fewer") else NO_COMPARE
    q = question(file, why, WHY, summary, sha(content), lines)
    escalate = f"  escalate: cplat component ship escalate '{file}: frozen acceptance test change refused ({why})' --cause decision --question '{q}'"
    assert any(ln.startswith(escalate) for ln in out.splitlines()), out
    assert out.count(" --question '") == 1                                # one question; the hint's `--question <file>` asks none


@pytest.mark.parametrize("case", list(CASES))
def test_the_refusal_record_keeps_the_proposed_content_ac_296_1(world, case):  # AC-296.1
    file, content, lines = CASES[case]
    world.unattended()
    world.with_run()
    make_change(world, file, content)
    assert world.defer(file)[0] == 1
    (item,) = refusals(world)
    assert item["person_only"] is True and item["lines"] == lines and item["sha256"] == sha(content)
    assert item["question"].startswith(f"Approve this change of {file}, lines {lines} (")
    assert item["question"].endswith(f"sha256 {sha(content)[:12]})? (suggested: approve)")
    if content is None:                                                  # a deleted file has no bytes to keep
        assert item["blob"] is None and item["proposal"] is None
    else:
        assert item["proposal"] and item["blob"]
        assert decoded(item["proposal"]) == content.encode()
        assert git(world.root, "cat-file", "blob", item["blob"]) + "\n" == content


@pytest.mark.parametrize("case", ["skip", "fewer"])
def test_the_proposal_is_kept_although_the_file_is_put_back_ac_296_1(world, case):  # AC-296.1
    file, content, _ = CASES[case]
    world.unattended()
    world.with_run()
    world.write(content)
    assert world.defer(FILE)[0] == 1
    assert (world.root / FILE).read_text() == OLD
    (item,) = refusals(world)
    assert item["proposal"] and decoded(item["proposal"]) == content.encode()


def test_the_hint_names_the_dispatch_answer_and_the_own_session_approval_ac_296_1(world):  # AC-296.1
    world.unattended()
    world.write(SKIPPED)
    _, out, _ = world.defer(FILE)
    tail = (f" [command: cplat spec test-diff --defer {FILE}, a frozen acceptance test without approval; escalate now, the person "
            f"answers it with cplat dispatch answer --question {FILE}, or with cplat spec test-diff --approve {FILE} --reason "
            "'<why>' in their own session]")
    assert tail in out


def test_a_refusal_an_answer_settles_keeps_its_question_and_is_no_person_only_item_ac_296_1(world):  # AC-296.1
    world.unattended()
    world.with_run()
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: refused — {NO_ANSWER}" in out.splitlines()
    assert "(suggested: yes, apply it as a deferred approval)'" in out
    assert "Approve this change of" not in out
    (item,) = refusals(world)
    assert item["person_only"] is False


# ---------------- AC-296.3: the recorded approval is applied ----------------

def test_an_approve_of_this_content_is_applied_as_approved_by_the_user_ac_296_3(world):  # AC-296.3
    world.unattended()
    world.with_run()
    person_answer(world, "approve", SKIPPED, SKIP_LINES)                 # the answer commit holds the proposed content
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [applied_line(SKIP_LINES)], out + err
    assert (world.root / FILE).read_text() == SKIPPED
    record = soft(world.approvals().get(world.red, {}).get(FILE, {}))
    assert record["kind"] == "approved" and record["by"] == "answer" and record["sha256"] == sha(SKIPPED)
    assert record["reason"] == f"answer of {spec.today()}: approve"
    items = soft(world.run_items("approved_test_diffs"))
    assert len(items) == 1
    item = items[0]
    assert (item["file"], item["kind"], item["sha256"], item["lines"]) == (FILE, "answer", sha(SKIPPED), SKIP_LINES)
    assert item["reason"] == f"answer of {spec.today()}: approve"
    assert refusals(world) == [] and world.ledger() == []


def test_the_pr_lists_the_applied_approval_with_the_approved_test_changes_ac_296_3(world):  # AC-296.3
    import runs_built
    world.unattended()
    world.with_run()
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    assert world.defer(FILE)[0] == 0
    section = runs_built.pr_section(world.root, SPEC)
    assert section and "test change approved" in section and FILE in section


def test_a_kept_blob_is_the_source_of_the_write_back_without_an_answer_commit_copy_ac_296_3(world):  # AC-296.3
    world.unattended()
    world.with_run()
    world.write(SKIPPED)
    assert world.defer(FILE)[0] == 1                                     # the refusal keeps the proposal as a git blob
    (item,) = refusals(world)
    assert item["blob"]
    assert (world.root / FILE).read_text() == OLD
    person_answer(world, "approve", SKIPPED, SKIP_LINES, write_file=False, blob=item["blob"])   # the answer commit holds no copy
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [applied_line(SKIP_LINES)], out + err
    assert (world.root / FILE).read_text() == SKIPPED


def test_a_later_test_diff_passes_the_file_while_it_keeps_the_content_ac_296_3(world):  # AC-296.3
    world.unattended()
    world.with_run()
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    assert world.defer(FILE)[0] == 0
    assert world.test_diff()[0] == 0
    world.write(SKIPPED.replace("assert call_hook() == 1", "assert call_hook() == 2"))
    assert world.test_diff()[0] == 1                                     # other content is no longer passed


def test_test_diff_passes_the_content_in_a_checkout_that_has_the_answer_commit_only_ac_296_3(world):  # AC-296.3
    """Another checkout has no approvals file (they are kept per checkout); the trusted bound answer passes the file."""
    world.unattended()
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    assert world.approvals() == {}
    rc, out, err = world.test_diff()
    assert rc == 0, out + err


def test_the_file_at_its_last_accepted_content_gets_the_kept_proposal_written_back_ac_296_3(world):  # AC-296.3
    world.unattended()
    world.with_run()
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    world.write(OLD)                                                     # a run that rebuilt the task starts from the red content
    world.commit_push("test: the run starts over")
    assert (world.root / FILE).read_text() == OLD
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [applied_line(SKIP_LINES)], out + err
    assert (world.root / FILE).read_text() == SKIPPED
    assert world.approvals()[world.red][FILE]["sha256"] == sha(SKIPPED)


def test_an_approved_deletion_is_applied_ac_296_3(world):  # AC-296.3
    world.unattended()
    world.with_run()
    person_answer(world, "approve", None, "deleted")
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [applied_line("deleted")], out + err
    assert not (world.root / FILE).exists()


def test_an_approved_new_file_is_applied_ac_296_3(world):  # AC-296.3
    world.unattended()
    world.with_run()
    person_answer(world, "approve", NEW_TEXT, "1-2", file=NEW_FILE)
    rc, out, err = world.defer(NEW_FILE)
    assert rc == 0 and out.splitlines() == [f"{NEW_FILE}: approved by the user (recorded answer of {spec.today()}, lines 1-2)"], out + err


def test_the_answer_may_carry_words_after_approve_ac_296_3(world):  # AC-296.3
    world.unattended()
    person_answer(world, "Approve, the skip is the design", SKIPPED, SKIP_LINES)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [applied_line(SKIP_LINES)], out + err


# ---------------- AC-296.4: another content is not approved ----------------

def test_another_content_than_the_approved_one_is_refused_with_a_new_question_ac_296_4(world):  # AC-296.4
    world.unattended()
    world.with_run()
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    other = SKIPPED.replace("def test_alert(client):", "@pytest.mark.skip\ndef test_alert(client):")
    world.write(other)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and "approved by the user" not in out  # interface: the line cplat prints for an applied approval
    assert f"sha256 {sha(other)[:12]})? (suggested: approve)'" in out
    assert world.approvals() == {}
    (item,) = refusals(world)
    assert item["person_only"] is True and item["sha256"] == sha(other)


def test_an_approve_does_not_let_a_changed_assertion_line_through_as_an_answer_ac_296_4(world):  # AC-296.4
    world.unattended()
    world.with_run()
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: refused — {NO_ANSWER}" in out.splitlines()
    assert world.ledger() == [] and world.approvals() == {}


def test_a_file_the_answer_does_not_name_is_not_approved_ac_296_4(world):  # AC-296.4
    world.unattended()
    person_answer(world, "approve", NEW_TEXT, "1-2", file=NEW_FILE)
    world.write(SKIPPED)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and "approved by the user" not in out and ASKED in out  # interface: the line cplat prints for an applied approval


# ---------------- AC-296.5: a rejection ----------------

def test_a_rejected_content_is_put_back_and_asks_nothing_ac_296_5(world):  # AC-296.5
    world.unattended()
    world.with_run()
    person_answer(world, "reject: the skip hides a real defect", SKIPPED, SKIP_LINES, write_file=False)
    world.write(SKIPPED)                                                 # the run makes the same change again
    rc, out, _ = world.defer(FILE)
    assert rc == 1
    assert out.splitlines()[0] == f"{FILE}: rejected by the person on {spec.today()}: the skip hides a real defect"
    assert "escalate:" not in out and "--question" not in out
    assert (world.root / FILE).read_text() == OLD
    assert refusals(world) == [] and world.approvals() == {}


def test_a_rejection_of_one_content_does_not_reject_another_ac_296_5(world):  # AC-296.5
    world.unattended()
    person_answer(world, "reject: no", SKIPPED, SKIP_LINES, write_file=False)
    world.write(FEWER)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and "rejected by the person" not in out and ASKED in out  # interface: the --defer line for a rejection


# ---------------- AC-296.6: an unattended answer never counts ----------------

def test_a_line_the_run_committed_itself_is_no_approval_ac_296_6(world):  # AC-296.6
    world.unattended()
    world.with_run()
    person_answer(world, "approve", SKIPPED, SKIP_LINES, record=False)   # no answer commit of the ledger
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and "approved by the user" not in out and ASKED in out  # interface: the line cplat prints for an applied approval
    nothing_applied(world)


def test_a_resume_answer_never_settles_a_person_only_refusal_ac_296_6(world):  # AC-296.6
    world.unattended()
    world.with_run()
    world.ship_state(reason=f"{FILE}: frozen acceptance test change refused (adds a skip)", answer=bound_text("approve", FILE, SKIP_LINES, sha(SKIPPED)),
                     question=f"Approve this change of {FILE}? (suggested: approve)")
    world.write(SKIPPED)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and "approved by the user" not in out and ASKED in out  # interface: the line cplat prints for an applied approval
    nothing_applied(world)


# ---------------- AC-296.9 (guard): what stays ----------------

@pytest.mark.parametrize("how", ["CPLAT_HEADLESS", "CPLAT_UNIT"])
def test_approve_is_still_refused_in_an_unattended_session_ac_296_9(world, how):  # AC-296.9
    world.unattended(how)
    world.write(SKIPPED)
    rc, _, err = world.test_diff("--approve", FILE, "--reason", "the person said so")
    assert rc == 1
    assert err.splitlines()[0] == "ERROR: an unattended session cannot approve a test change: only the user approves it"
    nothing_applied(world)


def test_the_refusal_of_approve_names_what_an_unattended_run_does_ac_296_3(world):  # AC-296.3
    world.unattended()
    world.write(SKIPPED)
    _, _, err = world.test_diff("--approve", FILE, "--reason", "the person said so")
    fix = err.splitlines()[1]
    assert fix.startswith("  fix:") and "--defer" in fix and "recorded approve" in fix


def test_the_deferred_approval_of_spec_239_is_unchanged_ac_296_9(world):  # AC-296.9
    from support_239 import KEPT
    world.unattended()
    world.with_run()
    world.write(KEPT)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [f"{FILE}: deferred approval recorded (rule: assertions kept)"], out + err
    assert json.loads(world.ledger_path().read_text())["entries"][0]["rule"] == "assertions kept"
