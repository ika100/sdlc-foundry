"""Spec 275 acceptance tests: `cplat spec test-diff --defer` applies a recorded one-to-one retag (AC-275.1), a retag the person's
answer settles (AC-275.2), finds the spec for recorded answers without ship state (AC-275.3), and keeps refusing every other id
change (AC-275.4), `--approve` and the corrections of spec 269 (AC-275.8).

Seams: `cplat spec test-diff <red> --defer <file> --task T --reason R` (`spec.main`) in the world of spec 239 / 269 (a repo on
its feature branch, a bare `origin`, specs committed to `main`), the ship state under the git dir, the run record, the ledger
`<runs state dir>/deferred-tests.json`. Contract: design.md, sections Contract and `cplat spec test-diff --defer`.
"""
import pytest

from support_239 import (ANSWER, CHANGED_VALUE, FILE, KEPT, OLD, SLUG, SPEC, git, world)  # noqa: F401  (fixture)
from support_269 import NEWER_SPEC, main_moves, other_spec_text
from test_1408_defer_answer import NO_ANSWER, spec_answers

RETAG = OLD.replace("AC-007.1", "AC-009.1")
RETAG_STRIKE = OLD.replace("AC-007.1", "AC-007.4")
PAIR = "AC-007.1 -> AC-009.1"
IDS = "['AC-007.1', 'AC-009.1']"
NO_RECORD = f"criterion ids changed: {IDS} (no spec or answer records {PAIR})"
BY_MARKER = f"{FILE}: deferred approval recorded (rule: assertions kept; retag {PAIR} recorded in {NEWER_SPEC})"
BY_ANSWER = f"{FILE}: deferred approval recorded (rule: answer; retag {PAIR} by the answer)"
NO_SPEC = f"{FILE}: no spec found for recorded answers"
SPEC_PATH = f"docs/specs/{SPEC}/spec.md"
FILE_ANSWER = f"yes, apply the retag as a deferred approval ({FILE})"


def refused_line(why):
    return f"{FILE}: refused — {why}"


def spec_009_on_main(world, status="approved", marker=True):
    text = other_spec_text(9, status)
    if marker:
        text = text.replace("then an email is sent.\n- **AC-009.2**", "then an email is sent. (replaces AC-007.1)\n- **AC-009.2**")
    main_moves(world, {f"docs/specs/{NEWER_SPEC}/spec.md": text}, "docs: spec 009 approved on main")


def strike_on_main(world):
    path = world.root / SPEC_PATH
    old = "- **AC-007.1** Given a rule, when the price crosses it, then an email is sent."
    new = ("- ~~**AC-007.1**~~ superseded by AC-007.4 on 2026-12-20: the mail text changed.\n"
           "- **AC-007.4** Given a rule, when the price crosses it, then an email is sent.")
    main_moves(world, {SPEC_PATH: path.read_text().replace(old, new)}, "docs: AC-007.1 superseded")


def answer_on_main(world, text):
    path = world.root / SPEC_PATH
    body = path.read_text().rstrip("\n") + f'\n- 2026-12-20 answer to the stop of spec-007.1 approved by the user: "{text}"\n'
    main_moves(world, {SPEC_PATH: body}, "docs: an answer of the person")


def nothing_recorded(world):
    assert world.ledger() == [] and world.approvals() == {}


# ---------------- AC-275.1: a retag an approved spec on the default branch records ----------------

def test_a_retag_the_marker_of_an_approved_spec_records_is_applied_ac_275_1(world):  # AC-275.1
    spec_009_on_main(world)
    world.unattended()
    world.with_run()
    world.write(RETAG)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [BY_MARKER], out + err
    (item,) = world.run_items("deferred_test_approvals")
    assert item["retag"] == [{"from": "AC-007.1", "to": "AC-009.1", "by": "spec", "spec": NEWER_SPEC}]
    assert world.entry()["retag"] == item["retag"]
    rc, out, _ = world.test_diff()                                       # the exact content is accepted afterwards
    assert rc == 0, out


def test_a_retag_the_struck_line_of_a_spec_records_is_applied_ac_275_1(world):  # AC-275.1
    strike_on_main(world)
    world.unattended()
    world.with_run()
    world.write(RETAG_STRIKE)
    rc, out, err = world.defer(FILE)
    line = f"{FILE}: deferred approval recorded (rule: assertions kept; retag AC-007.1 -> AC-007.4 recorded in {SPEC})"
    assert rc == 0 and out.splitlines() == [line], out + err
    (item,) = world.run_items("deferred_test_approvals")
    assert item["retag"] == [{"from": "AC-007.1", "to": "AC-007.4", "by": "spec", "spec": SPEC}]


def test_a_retag_with_a_helper_fix_is_judged_after_the_pairs_are_applied_ac_275_1(world):  # AC-275.1
    spec_009_on_main(world)
    world.unattended()
    world.write(KEPT.replace("AC-007.1", "AC-009.1"))
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [BY_MARKER], out + err


def test_a_retag_with_a_changed_assertion_value_is_refused_by_the_rules_of_ac_239_ac_275_1(world):  # AC-275.1
    spec_009_on_main(world)
    world.unattended()
    world.write(CHANGED_VALUE.replace("AC-007.1", "AC-009.1"))
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused_line(NO_ANSWER) in out.splitlines()
    nothing_recorded(world)


@pytest.mark.parametrize("how", ["draft", "branch-only"])
def test_a_spec_that_is_no_approved_spec_on_the_default_branch_records_nothing_ac_275_1(world, how):  # AC-275.1
    if how == "draft":
        spec_009_on_main(world, status="draft")
    else:                                                                # only the branch being built holds the record (A1)
        text = other_spec_text(9).replace("then an email is sent.\n- **AC-009.2**",
                                          "then an email is sent. (replaces AC-007.1)\n- **AC-009.2**")
        path = world.root / "docs" / "specs" / NEWER_SPEC / "spec.md"
        path.parent.mkdir(parents=True)
        path.write_text(text)
        world.commit_push("docs(spec): the branch records the retag itself")
    world.unattended()
    world.write(RETAG)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused_line(NO_RECORD) in out.splitlines()
    nothing_recorded(world)


def test_a_retag_with_a_removed_test_or_an_added_skip_is_refused_even_when_recorded_ac_275_1(world):  # AC-275.1
    spec_009_on_main(world)
    world.unattended()
    for text, why in ((RETAG.replace("def test_hook():", "def test_hooks():"), "test removed or renamed: test_hook"),
                      (RETAG.replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():"), "adds a skip"),
                      (RETAG.replace('    assert client.outbox == ["owner"]\n', ""), "fewer assertions (")):
        world.write(text)
        rc, out, _ = world.defer(FILE)
        assert rc == 1 and any(ln.startswith(refused_line(why)) for ln in out.splitlines()), (why, out)
        nothing_recorded(world)


# ---------------- AC-275.2: a retag no spec records and the person's answer settles ----------------

def test_an_unrecorded_retag_with_the_resumes_answer_is_accepted_under_rule_answer_ac_275_2(world):  # AC-275.2
    world.unattended()
    world.ship_state()
    world.write(RETAG)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [BY_ANSWER], out + err
    assert world.entry()["answer"] == ANSWER
    assert world.entry()["retag"] == [{"from": "AC-007.1", "to": "AC-009.1", "by": "answer", "spec": None}]


def test_an_unrecorded_retag_without_an_answer_is_refused_and_nothing_is_recorded_ac_275_2(world):  # AC-275.2
    world.unattended()
    world.with_run()
    world.write(RETAG)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused_line(NO_RECORD) in out.splitlines()
    nothing_recorded(world)
    assert (world.root / FILE).read_text() == OLD
    assert world.run_items("deferred_test_approvals") == []


def test_an_answer_that_rejects_the_retag_is_no_approval_ac_275_2(world):  # AC-275.2
    world.unattended()
    world.ship_state(answer=f"no, do not apply the retag of {FILE}")
    world.write(RETAG)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused_line(NO_RECORD) in out.splitlines()
    nothing_recorded(world)


def test_a_changelog_line_the_run_committed_itself_is_no_answer_ac_275_2(world):  # AC-275.2
    world.unattended()
    spec_answers(world, FILE_ANSWER)                                     # committed on the branch, never recorded by dispatch answer
    world.write(RETAG)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused_line(NO_RECORD) in out.splitlines()
    nothing_recorded(world)


def test_a_changelog_line_a_dispatch_answer_commit_added_is_an_answer_ac_275_2(world):  # AC-275.2
    import answer_records
    world.unattended()
    spec_answers(world, FILE_ANSWER)
    answer_records.record(SLUG, SPEC, git(world.root, "rev-parse", "HEAD"), "spec-007.1", FILE_ANSWER)
    world.write(RETAG)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [BY_ANSWER], out + err
    assert world.entry()["answer"] == FILE_ANSWER


def test_a_changelog_line_on_the_default_branch_is_an_answer_ac_275_2(world):  # AC-275.2
    answer_on_main(world, FILE_ANSWER)
    world.unattended()
    world.write(RETAG)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [BY_ANSWER], out + err


def test_an_answer_of_dispatch_answer_for_a_file_is_applied_again_by_a_later_unit_ac_275_6(world):  # AC-275.6
    """The line `cplat dispatch answer --question <file>` writes (the text followed by the file in parentheses) settles a
    changed assertion of that file for a unit that meets it later (AC-239.2) without a new question."""
    import answer_records
    world.unattended()
    spec_answers(world, f"yes, apply it ({FILE})")
    answer_records.record(SLUG, SPEC, git(world.root, "rev-parse", "HEAD"), "spec-007.1", f"yes, apply it ({FILE})",
                          file=FILE, sha256="b" * 64)
    world.write(CHANGED_VALUE)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [f"{FILE}: deferred approval recorded (rule: answer)"], out + err


# ---------------- AC-275.3: the spec for recorded answers without ship state ----------------

def test_the_red_commit_names_the_spec_when_there_is_no_ship_state_ac_275_3(world):  # AC-275.3
    answer_on_main(world, FILE_ANSWER)
    git(world.root, "commit", "-q", "--allow-empty", "-m", f"test(007): acceptance tests for {SPEC}")
    red = git(world.root, "rev-parse", "HEAD")
    git(world.root, "checkout", "-q", "-b", "scratch")                   # the branch does not name the spec
    world.unattended()
    world.write(RETAG)
    rc, out, err = world.defer(FILE, base=red)
    assert rc == 0 and out.splitlines() == [BY_ANSWER], out + err


def test_the_branch_names_the_spec_when_neither_ship_state_nor_red_commit_does_ac_275_3(world):  # AC-275.3
    answer_on_main(world, FILE_ANSWER)                                   # world.red says `acceptance tests for AC-007.1–AC-007.2`
    world.unattended()
    world.write(RETAG)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [BY_ANSWER], out + err


def test_without_any_spec_the_command_says_so_and_judges_by_ac_239_1_alone_ac_275_3(world):  # AC-275.3
    answer_on_main(world, f"yes, apply the change to {FILE}")
    git(world.root, "checkout", "-q", "-b", "scratch")
    world.unattended()
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and out.splitlines()[:2] == [NO_SPEC, refused_line(NO_ANSWER)], out
    world.write(KEPT)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [NO_SPEC, f"{FILE}: deferred approval recorded (rule: assertions kept)"], out + err


def test_a_recorded_retag_needs_no_spec_for_answers_ac_275_3(world):  # AC-275.3
    spec_009_on_main(world)
    git(world.root, "checkout", "-q", "-b", "scratch")
    world.unattended()
    world.write(RETAG)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [NO_SPEC, BY_MARKER], out + err


# ---------------- AC-275.4 (guard): any other id change is refused ----------------

MERGED = OLD.replace("AC-007.1", "AC-009.1").replace("AC-007.2", "AC-009.1")
DROPPED = OLD.replace("  # AC-007.2", "")
ADDED = OLD.replace("def test_hook():  # AC-007.2", "def test_hook():  # AC-007.2 AC-007.9")


@pytest.mark.parametrize("text, ids", [
    (MERGED, "['AC-007.1', 'AC-007.2', 'AC-009.1']"),
    (DROPPED, "['AC-007.2']"),
    (ADDED, "['AC-007.9']"),
], ids=["merged", "dropped", "added"])
def test_an_id_change_that_is_no_one_to_one_retag_is_refused_whatever_exists_ac_275_4(world, text, ids):  # AC-275.4
    spec_009_on_main(world)
    answer_on_main(world, FILE_ANSWER)
    world.unattended()
    world.ship_state()
    world.write(text)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and refused_line(f"criterion ids changed: {ids}") in out.splitlines(), out
    nothing_recorded(world)
    assert (world.root / FILE).read_text() == OLD


# ---------------- AC-275.8 (guard): what stays ----------------

@pytest.mark.parametrize("how", ["CPLAT_HEADLESS", "CPLAT_UNIT"])
def test_approve_is_still_refused_in_an_unattended_session_ac_275_8(world, how):  # AC-275.8
    spec_009_on_main(world)
    world.unattended(how)
    world.write(RETAG)
    rc, _, err = world.test_diff("--approve", FILE, "--reason", "the retag is recorded")
    assert rc == 1
    assert err.splitlines()[0] == "ERROR: an unattended session cannot approve a test change: only the user approves it"
    nothing_recorded(world)


@pytest.mark.parametrize("text, why", [
    (OLD.replace("def test_hook():", "def test_hooks():"), "test removed or renamed: test_hook"),
    (OLD.replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():"), "adds a skip"),
    (OLD.replace('    assert client.outbox == ["owner"]\n', ""), "fewer assertions ("),
], ids=["removed", "skip", "fewer"])
def test_a_removed_test_a_skip_or_fewer_assertions_stay_refused_with_an_answer_ac_275_8(world, text, why):  # AC-275.8
    world.unattended()
    world.ship_state()
    world.write(text)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and any(ln.startswith(refused_line(why)) for ln in out.splitlines()), out
    nothing_recorded(world)


def test_a_correction_of_spec_269_still_refuses_a_changed_id_even_when_a_spec_records_it_ac_275_8(world):  # AC-275.8
    from support_269 import correct, review
    spec_009_on_main(world)
    world.unattended()
    assert review(world, "wrong", "design")[0] == 0
    world.write(RETAG)
    rc, out, _ = correct(world)
    assert rc == 1
    assert any(ln.startswith(refused_line("criterion ids changed")) for ln in out.splitlines()), out
    assert world.ledger() == [] and world.approvals() == {}
