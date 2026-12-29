"""#1408: `cplat spec test-diff --defer` finds the person's answer that approves a frozen-test change when the answer itself names
the file (path, file name or `path:line`), also after a restart that left no `resumed_from`, from the answers the dispatcher
recorded in the spec's Changelog. An answer that names the file but rejects the change is no approval.

Seams: `cplat spec test-diff <red> --defer` (`spec.main`) in the spec 239 world; the ship state under the git dir; the committed
spec.md."""
import json

import pytest

import answer_records
import spec
import testdiff_defer
from support_239 import CHANGED_VALUE, FILE, OLD, OTHER, SPEC, git, world  # noqa: F401  (fixture)

ANSWER_LINE = f"{FILE}: deferred approval recorded (rule: answer)"
NO_ANSWER = "assertion lines changed (no answer names this file)"
REJECTED = "assertion lines changed (the newest answer naming this file does not approve it)"
NAME = FILE.rsplit("/", 1)[-1]

# The shape of spec 255: the first answer names only the test, the second names the file; neither the escalation reason of
# the run before (cause `platform`) nor any `resumed_from` is left when the unit restarts.
FIRST = ("Approved by the user on 2026-12-16: fix the frozen test test_alert so both values are evaluated with the same "
         "context, keeping its intent. Then mark t3 done and continue.")
SECOND = (f"Approved by the user on 2026-12-16: the frozen-test fix of {FILE} for task t3 (evaluate both with the same context). "
          f"Defer-approve {NAME} for t3 and continue with t3-t8.")


def state(world, resumed=None):
    st = {"spec": SPEC, "phase": "build", "merge": True, "branch": "feature/007-price-alerts"}
    if resumed is not None:
        st["resumed_from"] = resumed
    (world.root / ".git" / "cplat-ship.json").write_text(json.dumps(st))


def spec_answers(world, *texts, commit=True, record=False):
    """Record answers the way `cplat dispatch answer` does: a Changelog line per answer in spec.md, committed, and with
    `record` the commit in the ledger of answer commits. Without it the commit is one the run made itself."""
    path = world.root / "docs" / "specs" / SPEC / "spec.md"
    meta, body = spec.load(path)
    for n, text in enumerate(texts, 1):
        body = spec.add_changelog(body, f'answer to the stop of spec-007.{n} approved by the user: "{text}"')
    spec.save(path, meta, body)
    if commit:
        git(world.root, "add", "-A")
        git(world.root, "commit", "-qm", "docs(spec): answer to the stop of 007-price-alerts")
        if record:
            for n, text in enumerate(texts, 1):
                answer_records.record(testdiff_defer.repo_slug(world.root), SPEC, git(world.root, "rev-parse", "HEAD"),
                                      f"spec-007.{n}", text)


def refused(out, why):
    return f"{FILE}: refused — {why}" in out.splitlines()


def test_an_answer_naming_the_file_approves_after_a_stop_of_another_cause(world):
    """The #1408 shape: the reason and questions do not name the file (and the stop was not a decision); the answer does."""
    world.unattended()
    state(world, {"reason": "t3 is stuck", "cause": "platform", "questions": [], "answer": f"yes, apply the fix to {FILE}"})
    world.write(CHANGED_VALUE)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [ANSWER_LINE], out + err
    assert world.entry()["answer"] == f"yes, apply the fix to {FILE}"


@pytest.mark.parametrize("named", [FILE, NAME, f"{FILE}:12", f"{NAME}:12", f"`./{FILE}`"],
                         ids=["path", "file-name", "path-line", "name-line", "dotted"])
def test_the_answer_may_name_the_file_by_path_name_or_line(world, named):
    state(world, {"reason": "stuck", "cause": "platform", "questions": [], "answer": f"approved: apply the change to {named}"})
    assert testdiff_defer.answer_for(world.root, FILE) == f"approved: apply the change to {named}"


@pytest.mark.parametrize("named", [OTHER, f"{FILE}c", f"old_{NAME}", f"other_{FILE}"], ids=["other", "longer", "prefix", "folder"])
def test_an_answer_naming_another_file_approves_nothing(world, named):
    world.unattended()
    state(world, {"reason": "stuck", "cause": "platform", "questions": [], "answer": f"yes, apply the change to {named}"})
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused(out, NO_ANSWER)


def test_a_restarted_unit_finds_the_approval_the_spec_recorded(world):
    """Spec 255: two approved answers in the spec's Changelog, the second names the file; the restarted unit has no
    `resumed_from` and no CPLAT_SHIP_ANSWER."""
    world.unattended()
    spec_answers(world, FIRST, SECOND, record=True)
    state(world)
    world.write(CHANGED_VALUE)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [ANSWER_LINE], out + err
    assert world.entry()["answer"] == SECOND


def test_a_commit_the_run_made_itself_is_not_found(world):
    world.unattended()
    spec_answers(world, FIRST, SECOND)
    state(world)
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused(out, NO_ANSWER)


def test_an_answer_only_in_the_work_tree_of_the_spec_is_not_found(world):
    world.unattended()
    spec_answers(world, SECOND, commit=False)
    state(world)
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused(out, NO_ANSWER)


def test_an_answer_that_does_not_name_the_file_in_the_spec_is_not_found(world):
    world.unattended()
    spec_answers(world, FIRST)
    state(world)
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused(out, NO_ANSWER)


@pytest.mark.parametrize("answer", [
    f"no, do not apply the change to {FILE}",
    f"Do not apply {NAME}:12; the test is right",
    f"I reject the change of {FILE}",
    f"{FILE}: don't approve it, fix the code instead",
], ids=["no", "do-not", "reject", "dont-approve"])
def test_a_rejecting_answer_naming_the_file_is_no_approval(world, answer):
    world.unattended()
    state(world, {"reason": f"{FILE}: refused", "cause": "decision", "questions": [], "answer": answer})
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused(out, REJECTED)
    assert (world.root / FILE).read_text() == OLD and world.ledger() == []      # put back, nothing recorded


def test_a_newer_rejection_outweighs_an_older_approval_in_the_spec(world):
    world.unattended()
    spec_answers(world, SECOND)
    state(world, {"reason": "stuck", "cause": "decision", "questions": [], "answer": f"no, do not apply the change to {FILE}"})
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused(out, REJECTED)


def test_a_bare_no_to_a_decision_that_named_the_file_is_no_approval(world):
    world.unattended()
    state(world, {"reason": f"{FILE}: refused", "cause": "decision", "questions": [{"text": f"Apply the change to {FILE}?"}],
                  "answer": "no"})
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused(out, REJECTED)


def test_a_bare_yes_still_needs_a_decision_that_named_the_file(world):
    state(world, {"reason": f"{FILE}: refused", "cause": "platform", "questions": [], "answer": "yes"})
    assert testdiff_defer.answer_for(world.root, FILE) is None
    state(world, {"reason": f"{FILE}: refused", "cause": "decision", "questions": [], "answer": "yes"})
    assert testdiff_defer.answer_for(world.root, FILE) == "yes"


@pytest.mark.parametrize("answer, approves", [
    ("yes, apply it as a deferred approval", True),
    (SECOND, True),
    ("ok", True),
    ("no", False),
    ("No, keep the test as it is", False),
    ("do not apply it", False),
    ("never approve this", False),
    ("the test stays", False),                      # agrees with nothing
], ids=["yes", "spec-255", "ok", "no", "no-keep", "do-not", "never", "silent"])
def test_affirmative(answer, approves):
    assert testdiff_defer.affirmative(answer) is approves
