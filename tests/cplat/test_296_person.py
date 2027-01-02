"""Spec 296 acceptance tests, unit level: the module `testdiff_person` (names and signatures of design.md, section `testdiff_person.py`)
and the changes of `answer_records` and `runs` it builds on. The module is imported inside each test, so that its absence fails
the test that asks for it.
"""
import importlib
import os

import pytest

import answer_records
import runs
import spec
from support_239 import FILE, OLD, SPEC, world  # noqa: F401  (fixture)
from support_296 import SKIP_LINES, SKIPPED, bound_text, decoded, encoded, person_answer, question, sha

DIGEST = "a" * 64


def tp():
    return importlib.import_module("testdiff_person")


# ---------------- the person-only rule ----------------

@pytest.mark.parametrize("why", [
    "new or deleted file",
    "test removed or renamed: test_hook",
    "adds a skip",
    "fewer assertions (3 before, 2 now)",
    "criterion ids changed: ['AC-007.1', 'AC-007.2']",
])
def test_these_refusals_are_person_only_ac_296_1(why):  # AC-296.1
    assert tp().person_only(why) is True


@pytest.mark.parametrize("why", [
    "assertion lines changed (no answer names this file)",
    "assertion lines changed (the newest answer naming this file does not approve it)",
    "criterion ids changed: ['AC-007.1', 'AC-009.1'] (no spec or answer records AC-007.1 -> AC-009.1)",
    "unchanged",
])
def test_these_refusals_an_answer_settles_are_not_person_only_ac_296_1(why):  # AC-296.1
    assert tp().person_only(why) is False


# ---------------- sha256 and ranges ----------------

def test_the_content_sha_is_the_sha256_of_the_bytes_and_a_deleted_file_has_the_empty_one_ac_296_1():  # AC-296.1
    assert tp().content_sha(b"abc") == sha("abc")
    assert tp().content_sha(None) == sha(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


@pytest.mark.parametrize("old, new, expected", [
    ("a\nb\nc\nd\ne\n", "a\nB\nd\ne\n", "2"),
    ("a\nb\nc\nd\ne\n", "a\nB\nC\nd\ne\n", "2-3"),
    ("a\nb\nc\nd\ne\n", "a\nb\nc\nd\ne\nf\n", "6"),
    ("a\nb\nc\nd\ne\n", "a\nb\nd\ne\n", "after 2"),
    ("a\nb\nc\nd\ne\n", "a\nB\nC\nd\ne\nf\n", "2-3, 6"),
    ("a\nb\nc\nd\ne\n", "b\nc\nd\ne\n", "after 0"),
    ("a\nb\nc\n", "A\nb\nc\n", "1"),
], ids=["replace", "replace-range", "insert", "delete", "two-parts", "delete-first", "first-line"])
def test_the_changed_ranges_are_those_of_the_proposed_content_ac_296_1(old, new, expected):  # AC-296.1
    assert tp().line_ranges(old, new) == expected


def test_a_new_file_is_its_whole_range_and_a_deleted_file_is_deleted_ac_296_1():  # AC-296.1
    assert tp().line_ranges(None, "a\nb\nc\n") == "1-3"
    assert tp().line_ranges("a\nb\n", None) == "deleted"


def test_the_ranges_of_the_skip_and_of_the_missing_assertion_ac_296_1():  # AC-296.1
    from support_296 import FEWER, FEWER_LINES
    assert tp().line_ranges(OLD, SKIPPED) == SKIP_LINES
    assert tp().line_ranges(OLD, FEWER) == FEWER_LINES


def test_the_question_has_the_exact_form_ac_296_1():  # AC-296.1
    text = tp().question(FILE, "adds a skip", "the fixture", "+1/-0 lines", DIGEST, "15")
    assert text == (f"Approve this change of {FILE}, lines 15 (adds a skip; the fixture; +1/-0 lines; sha256 {'a' * 12})? "
                    "(suggested: approve)")
    assert text == question(FILE, "adds a skip", "the fixture", "+1/-0 lines", DIGEST, "15")


# ---------------- the kept proposal ----------------

def test_the_proposal_is_kept_as_base64_of_zlib_ac_296_1():  # AC-296.1
    assert tp().encode(SKIPPED.encode()) == encoded(SKIPPED)
    assert tp().decode(tp().encode(SKIPPED.encode())) == SKIPPED.encode()
    assert decoded(tp().encode(b"")) == b""


def test_nothing_is_kept_for_a_deleted_file_or_a_proposal_that_is_too_large_ac_296_1():  # AC-296.1
    assert tp().encode(None) is None
    assert tp().encode(os.urandom(300_000)) is None                      # more than 262144 characters once encoded


# ---------------- the bound answer ----------------

def test_the_suffix_and_the_bound_pattern_round_trip_ac_296_3():  # AC-296.3
    for lines in ("15", "12-14, 40", "after 52", "deleted", "1-9"):
        suffix = tp().suffix("tests/test_x.py", lines, DIGEST)
        assert suffix == f" (tests/test_x.py, lines {lines}, sha256 {DIGEST})"
        m = tp().BOUND.match("approve, it is the design" + suffix)
        assert m and m.group("text") == "approve, it is the design"
        assert (m.group("file"), m.group("lines"), m.group("sha")) == ("tests/test_x.py", lines, DIGEST)
    assert tp().BOUND.match("approve (tests/test_x.py)") is None


# ---------------- the decisions of the person ----------------

def test_a_bound_line_a_recorded_commit_added_is_a_decision_ac_296_3(world):  # AC-296.3
    commit, _ = person_answer(world, "approve", SKIPPED, SKIP_LINES)
    (d,) = tp().decisions(world.root, world.red, FILE)
    assert (d.verdict, d.text, d.reason, d.date) == ("approve", "approve", "", spec.today())
    assert (d.file, d.lines, d.sha256, d.commit) == (FILE, SKIP_LINES, sha(SKIPPED), commit)


def test_a_reject_decision_carries_its_reason_ac_296_5(world):  # AC-296.5
    person_answer(world, "reject: the test is right", SKIPPED, SKIP_LINES, write_file=False)
    (d,) = tp().decisions(world.root, world.red, FILE)
    assert (d.verdict, d.text, d.reason) == ("reject", "reject: the test is right", "the test is right")


def test_a_line_no_recorded_commit_added_is_no_decision_ac_296_6(world):  # AC-296.6
    person_answer(world, "approve", SKIPPED, SKIP_LINES, record=False)
    assert tp().decisions(world.root, world.red, FILE) == []


def test_a_line_of_the_default_branch_is_a_decision_without_a_commit_ac_296_3(world):  # AC-296.3
    """The default branch holds the line, as for spec 275."""
    from support_269 import main_moves
    path = f"docs/specs/{SPEC}/spec.md"
    text = (world.root / path).read_text().rstrip("\n")
    line = bound_text("approve", FILE, SKIP_LINES, sha(SKIPPED))
    main_moves(world, {path: text + f'\n- 2026-12-31 answer to the stop of spec-007.1 approved by the user: "{line}"\n'},
               "docs: an answer of the person")
    (d,) = tp().decisions(world.root, world.red, FILE)
    assert (d.verdict, d.commit, d.sha256) == ("approve", None, sha(SKIPPED))


def test_other_files_and_other_answers_are_no_decision_ac_296_3(world):  # AC-296.3
    person_answer(world, "approve", SKIPPED, SKIP_LINES, file=FILE)
    person_answer(world, "maybe", SKIPPED, SKIP_LINES, file=FILE)
    person_answer(world, "approve", "x = 1\n", "1", file="tests/test_other.py")
    assert [d.text for d in tp().decisions(world.root, world.red, FILE)] == ["approve"]


def test_decisions_come_newest_first_ac_296_3(world):  # AC-296.3
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    person_answer(world, "reject: no", SKIPPED, SKIP_LINES, write_file=False)
    assert [d.verdict for d in tp().decisions(world.root, world.red, FILE)] == ["reject", "approve"]


def test_passes_names_an_approved_content_only_ac_296_3(world):  # AC-296.3
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    assert tp().passes(world.root, world.red, FILE) == f"approved by the user (recorded answer of {spec.today()}, lines {SKIP_LINES})"
    world.write(SKIPPED + "\n# more\n")
    assert tp().passes(world.root, world.red, FILE) is None


def test_passes_returns_nothing_for_a_rejected_content_ac_296_5(world):  # AC-296.5
    person_answer(world, "reject: no", SKIPPED, SKIP_LINES, write_file=False)
    world.write(SKIPPED)
    assert tp().passes(world.root, world.red, FILE) is None


def test_the_proposal_is_found_in_the_answer_commit_and_checked_by_its_sha_ac_296_3(world):  # AC-296.3
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    world.write(OLD)
    world.commit_push("test: back to the red content")
    (d,) = tp().decisions(world.root, world.red, FILE)
    assert tp().proposal(world.root, d) == SKIPPED.encode()                # no blob given: the answer commit is the source


def test_a_kept_blob_is_a_proposal_source_without_an_answer_commit_copy_ac_296_3(world):  # AC-296.3
    import testdiff_defer
    person_answer(world, "approve", SKIPPED, SKIP_LINES, write_file=False)
    (d,) = tp().decisions(world.root, world.red, FILE)
    assert tp().proposal(world.root, d) is None                          # no blob, no copy in the commit or on the default branch
    blob = testdiff_defer.store_blob(world.root, SKIPPED.encode())
    assert tp().proposal(world.root, d, blob) == SKIPPED.encode()


def test_a_blob_with_another_content_is_no_proposal_ac_296_4(world):  # AC-296.4
    person_answer(world, "approve", SKIPPED, SKIP_LINES, write_file=False)
    world.write(OLD)
    (d,) = tp().decisions(world.root, world.red, FILE)
    import testdiff_defer
    wrong = testdiff_defer.store_blob(world.root, b"not the content\n")
    assert tp().proposal(world.root, d, wrong) is None


def test_a_deleted_decision_needs_no_lookup_ac_296_3(world):  # AC-296.3
    person_answer(world, "approve", None, "deleted")
    (d,) = tp().decisions(world.root, world.red, FILE)
    assert tp().proposal(world.root, d) == b""


def test_an_applied_approval_is_recorded_as_approved_by_the_user_ac_296_3(world):  # AC-296.3
    world.with_run()
    person_answer(world, "approve", SKIPPED, SKIP_LINES)
    (d,) = tp().decisions(world.root, world.red, FILE)
    tp().record_applied(world.root, world.red, FILE, SKIPPED.encode(), d, "t2")
    record = world.approvals()[world.red][FILE]
    assert (record["kind"], record["by"], record["sha256"], record["lines"]) == ("approved", "answer", sha(SKIPPED), SKIP_LINES)
    assert record["reason"] == f"answer of {spec.today()}: approve"
    (item,) = world.run_items("approved_test_diffs")
    assert (item["file"], item["task"], item["kind"], item["sha256"], item["lines"]) == (FILE, "t2", "answer", sha(SKIPPED), SKIP_LINES)
    assert item["reason"] == f"answer of {spec.today()}: approve" and item["at"]


# ---------------- answer_records ----------------

def test_a_ledger_entry_keeps_lines_verdict_and_blob_ac_296_3(monkeypatch, tmp_path):  # AC-296.3
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))
    try:
        entry = answer_records.record("acme/app", SPEC, "abc1234", "spec-007.1", "approve", file=FILE, sha256=DIGEST, lines="15",
                                      verdict="approve", blob="b" * 40)
    except TypeError as e:
        raise AssertionError(f"answer_records.record takes no lines, verdict and blob yet: {e}") from e
    assert (entry["lines"], entry["verdict"], entry["blob"]) == ("15", "approve", "b" * 40)
    old = answer_records.record("acme/app", SPEC, "abc1235", "spec-007.1", "yes")
    assert (old["lines"], old["verdict"], old["blob"]) == (None, None, None)


def test_the_trusted_lines_carry_date_and_commit_and_the_texts_stay_the_same_ac_296_3(world):  # AC-296.3
    commit, full = person_answer(world, "approve", SKIPPED, SKIP_LINES)
    assert hasattr(answer_records, "trusted_answer_lines"), "answer_records.trusted_answer_lines is missing"
    lines = answer_records.trusted_answer_lines(world.root, SPEC)
    assert [(ln["date"], ln["text"], ln["commit"]) for ln in lines] == [(spec.today(), full, commit)]
    assert answer_records.trusted_answers(world.root, SPEC) == [ln["text"] for ln in lines]


# ---------------- the follow-up line of an answer ----------------

def test_the_answer_followup_line_has_the_contract_fields_ac_296_5(monkeypatch):  # AC-296.5
    seen = []
    monkeypatch.setattr(runs, "_buffer_followups", lambda items: seen.extend(items))
    runs.frozen_answer_followup("r1", "acme/app", SPEC, FILE, DIGEST, "reject")
    (line,) = seen
    assert line["followup"] == "frozen-test-answer" and line["signature"] == f"frozen-answer:{FILE}:{DIGEST}"
    assert (line["run_id"], line["repo"], line["spec"], line["file"], line["sha256"], line["verdict"]) == (
        "r1", "acme/app", SPEC, FILE, DIGEST, "reject")
    assert line["at"] and line["schema"]


def test_an_answer_followup_without_a_run_writes_nothing_ac_296_5(monkeypatch):  # AC-296.5
    monkeypatch.setattr(runs, "_buffer_followups", lambda items: pytest.fail("written"))
    assert runs.frozen_answer_followup(None, "acme/app", SPEC, FILE, DIGEST, "approve") is None
