"""Spec 239 acceptance tests: an unattended run records a deferred approval for a defective frozen acceptance test
(AC-239.1 to AC-239.4 record part, AC-239.10).

Seams: `cplat spec test-diff <red> --defer <file>... --task T --reason R` (`spec.main`) on a git repo with a frozen acceptance
test file; the approvals file and the ship state under the git dir; the ledger `<runs state dir>/deferred-tests.json`; the active
run record. Contract: design.md, section Contract. The world is in support_239.py.
"""
import hashlib
import re

import pytest

import ship
import spec
from test_200_helper_fix import HELPER, HELPER_TEXT, fix_round  # noqa: F401  (fixture)
from test_200_helper_fix import REASON as HELPER_REASON
from test_200_helper_fix import commit as helper_commit
from test_200_helper_fix import main as helper_main
from support_239 import (ANSWER, CHANGED_VALUE, FILE, KEPT, KEPT_SWAPPED, KEPT_THEN_VALUE, OLD, OTHER, SLUG, SPEC, WHY,
                         diff_counts, git, world)  # noqa: F401  (fixture)
from test_ship import repo  # noqa: F401  (fixture of the resume test)

KEPT_LINE = f"{FILE}: deferred approval recorded (rule: assertions kept)"
ANSWER_LINE = f"{FILE}: deferred approval recorded (rule: answer)"
NO_ANSWER = "assertion lines changed (no answer names this file)"


# ---------------- AC-239.1: the rule "assertions kept" ----------------

@pytest.mark.parametrize("how", ["CPLAT_HEADLESS", "CPLAT_UNIT"])
def test_a_fix_that_keeps_every_assertion_is_recorded_and_then_accepted_ac_239_1(world, how):  # AC-239.1
    world.unattended(how)
    world.write(KEPT)
    assert world.test_diff()[0] == 1                                     # the frozen test changed: the check names it
    rc, out, err = world.defer(FILE)
    assert rc == 0, out + err
    assert out.splitlines() == [KEPT_LINE]
    rc, out, _ = world.test_diff()
    assert rc == 0 and f"{FILE}: deferred approval (rule: assertions kept): {WHY}" in out.splitlines()


def test_the_approvals_file_holds_the_deferred_record_for_the_exact_content_ac_239_1(world):  # AC-239.1
    world.unattended()
    world.write(KEPT)
    assert world.defer(FILE)[0] == 0
    rec = world.approvals()[world.red][FILE]
    assert rec["kind"] == "deferred" and rec["rule"] == "assertions kept" and rec["reason"] == WHY
    assert rec["sha256"] == hashlib.sha256(KEPT.encode()).hexdigest() and rec["at"]


def test_a_further_change_after_a_deferral_is_judged_again_ac_239_1(world):  # AC-239.1
    world.unattended()
    world.write(KEPT)
    assert world.defer(FILE)[0] == 0
    world.write(KEPT_THEN_VALUE)                                         # the deferred approval covers the exact content only
    rc, out, _ = world.test_diff()
    assert rc == 1 and f"{FILE}: changed" in out
    rc, out, _ = world.defer(FILE)                                       # and an assertion value change is refused again
    assert rc == 1 and f"{FILE}: refused — {NO_ANSWER}" in out


def test_the_order_of_assertion_lines_does_not_matter_only_the_multiset_ac_239_1(world):  # AC-239.1
    world.unattended()
    world.write(KEPT_SWAPPED)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [KEPT_LINE], out + err


def test_a_second_fix_is_judged_against_the_first_deferred_content_ac_239_1(world):  # AC-239.1
    """The comparison base is the last accepted content (A4), not the frozen red commit."""
    world.unattended()
    world.ship_state()
    world.write(CHANGED_VALUE)
    assert world.defer(FILE)[1].splitlines() == [ANSWER_LINE]
    (world.root / ".git" / "cplat-ship.json").unlink()                   # no answer any more
    world.write(KEPT_THEN_VALUE)                                         # only setup differs from the deferred content
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [KEPT_LINE], out + err        # against the red commit the value would differ


def test_a_change_after_the_users_own_approval_is_judged_against_it_ac_239_1(world):  # AC-239.1
    world.attended()
    world.write(CHANGED_VALUE)
    assert world.test_diff("--approve", FILE, "--reason", "the value was wrong")[0] == 0
    world.unattended()
    world.write(CHANGED_VALUE.replace("def test_alert(client):", "def test_alert(client, tmp_path):"))
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [KEPT_LINE], out + err


def test_a_file_equal_to_its_last_accepted_content_records_nothing_ac_239_1(world):  # AC-239.1
    world.unattended()
    rc, out, _ = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [f"{FILE}: unchanged — nothing recorded"]
    assert world.ledger() == [] and world.approvals() == {}


def test_a_second_deferral_of_a_file_replaces_the_pending_entry_ac_239_1(world):  # AC-239.1
    world.unattended()
    world.write(KEPT)
    assert world.defer(FILE, reason="first")[0] == 0
    world.write(KEPT.replace("tmp_path", "home_dir"))
    assert world.defer(FILE, reason="second")[0] == 0
    entry = world.entry()
    assert entry["reason"] == "second" and entry["status"] == "pending" and len(world.ledger()) == 1


# ---------------- AC-239.2: the rule "answer" ----------------

def test_an_answer_that_names_the_file_lets_changed_assertion_lines_through_ac_239_2(world):  # AC-239.2
    world.unattended()
    world.ship_state()
    world.write(CHANGED_VALUE)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [ANSWER_LINE], out + err
    assert world.entry()["answer"] == ANSWER and world.entry()["rule"] == "answer"
    rc, out, _ = world.test_diff()
    assert rc == 0 and f"{FILE}: deferred approval (rule: answer): {WHY}" in out.splitlines()


def test_an_answer_may_add_assertions_ac_239_2(world):  # AC-239.2
    world.unattended()
    world.ship_state()
    world.write(OLD.replace("    assert call_hook() == 1\n", "    assert call_hook() == 1\n    assert call_hook() == 1\n"))
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [ANSWER_LINE], out + err


def test_an_answer_counts_when_the_stop_named_the_file_without_its_folder_ac_239_2(world):  # AC-239.2
    world.unattended()
    world.ship_state(file=FILE.rsplit("/", 1)[-1] + ":12")
    world.write(CHANGED_VALUE)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [ANSWER_LINE], out + err


def test_no_recorded_answer_means_the_first_rule_alone_decides_ac_239_2(world):  # AC-239.2
    world.unattended()
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: refused — {NO_ANSWER}" in out.splitlines()


def test_an_answer_to_a_refusal_about_another_file_does_not_apply_ac_239_2(world):  # AC-239.2
    world.unattended()
    world.ship_state(file=OTHER)
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: refused — {NO_ANSWER}" in out.splitlines()
    world.write(KEPT)                                                    # AC-239.1 still judges it alone
    assert world.defer(FILE)[1].splitlines() == [KEPT_LINE]


@pytest.mark.parametrize("state", [{"cause": "platform"}, {"answer": ""}, {"answer": "   "}], ids=["not-a-decision", "empty", "blank"])
def test_an_answer_counts_only_for_an_escalation_of_cause_decision_with_text_ac_239_2(world, state):  # AC-239.2
    world.unattended()
    world.ship_state(**state)
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: refused — {NO_ANSWER}" in out.splitlines()


def test_the_file_may_be_named_in_the_question_instead_of_the_reason_ac_239_2(world):  # AC-239.2
    world.unattended()
    world.ship_state(reason="a frozen acceptance test change was refused", question=f"Apply the change to {FILE}? (suggested: yes)")
    world.write(CHANGED_VALUE)
    assert world.defer(FILE)[1].splitlines() == [ANSWER_LINE]


@pytest.mark.parametrize("text, reason", [
    (OLD.replace("    assert client.outbox == [\"owner\"]\n", ""), "fewer assertions (3 before, 2 now)"),
    (OLD.replace("def test_hook():", "def test_hooks():"), "test removed or renamed: test_hook"),
    (OLD.replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():"), "adds a skip"),
], ids=["fewer", "removed", "skip"])
def test_an_answer_never_lets_fewer_assertions_a_lost_test_or_a_skip_through_ac_239_2(world, text, reason):  # AC-239.2
    world.unattended()
    world.ship_state()
    world.write(text)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: refused — {reason}" in out.splitlines()


def test_a_resumed_run_keeps_the_questions_and_the_answer_in_the_ship_state_ac_239_2(repo, monkeypatch):  # AC-239.2
    """`ship start` on an escalated run stores the escalation's questions and the resume's answer in `resumed_from`."""
    monkeypatch.setattr(ship, "say", lambda line: None)
    monkeypatch.setenv("CPLAT_SHIP_ANSWER", "yes, apply it")
    ship.start(repo, "7", True)
    ship.escalate(repo, f"{FILE}: frozen acceptance test change refused", "decision", questions=[f"Apply the change to {FILE}? (suggested: yes)"])
    st = ship.start(repo, "7", True)
    assert st["resumed_from"].get("answer") == "yes, apply it" and st["resumed_from"]["cause"] == "decision"
    assert [q["text"] for q in st["resumed_from"].get("questions") or []] == [f"Apply the change to {FILE}?"]
    assert ship.load_state(repo)["resumed_from"].get("answer") == "yes, apply it"


# ---------------- AC-239.3: refusals, exit codes, nothing recorded ----------------

NEW_FILE = "tests/test_new.py"


def broken(world, kind):
    if kind == "new":
        world.write("# AC-007.1\ndef test_new():\n    assert 1\n", NEW_FILE)
        return NEW_FILE
    (world.root / FILE).unlink()
    return FILE


@pytest.mark.parametrize("kind", ["new", "deleted"])
def test_a_new_or_a_deleted_file_is_refused_ac_239_3(world, kind):  # AC-239.3
    world.unattended()
    f = broken(world, kind)
    rc, out, _ = world.defer(f)
    assert rc == 1 and f"{f}: refused — new or deleted file" in out.splitlines()
    assert world.ledger() == [] and world.approvals() == {}


REFUSALS = [
    ("removed", OLD.replace("def test_hook():", "def test_hooks():"), "test removed or renamed: test_hook"),
    ("ids", OLD.replace("# AC-007.2", "# AC-007.1"), "criterion ids changed: "),
    ("skip", OLD.replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():"), "adds a skip"),
    ("xfail", OLD.replace("def test_hook():", "@pytest.mark.xfail\ndef test_hook():"), "adds a skip"),
    ("skip-call", OLD.replace("    assert call_hook() == 1\n", "    pytest.skip('no hook here')\n    assert call_hook() == 1\n"), "adds a skip"),
    ("xfail-call", OLD.replace("    assert call_hook() == 1\n", "    pytest.xfail('known')\n    assert call_hook() == 1\n"), "adds a skip"),
    ("skipif-marker", OLD.replace("def test_hook():", "@pytest.mark.skipif(True, reason='x')\ndef test_hook():"), "adds a skip"),
    ("fewer", OLD.replace('    assert client.outbox == ["owner"]\n', ""), "fewer assertions (3 before, 2 now)"),
    ("changed", CHANGED_VALUE, NO_ANSWER),
    # several reasons at once: the first in the order of AC-239.3 names the refusal
    ("removed-and-skip-and-changed", CHANGED_VALUE.replace("def test_hook():", "@pytest.mark.skip\ndef test_hooks():"),
     "test removed or renamed: test_hook"),
    ("ids-and-skip", OLD.replace("# AC-007.2", "# AC-007.1").replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():"),
     "criterion ids changed: "),
    ("skip-and-changed", CHANGED_VALUE.replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():"), "adds a skip"),
    ("fewer-and-changed", CHANGED_VALUE.replace('    assert client.outbox == ["owner"]\n', ""), "fewer assertions (3 before, 2 now)"),
]


@pytest.mark.parametrize("text, reason", [r[1:] for r in REFUSALS], ids=[r[0] for r in REFUSALS])
def test_a_change_no_rule_accepts_is_refused_with_the_first_reason_and_records_nothing_ac_239_3(world, text, reason):  # AC-239.3
    world.unattended()
    world.write(text)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and out.splitlines()[0].startswith(f"{FILE}: refused — {reason}"), out
    assert reason != "criterion ids changed: " or "AC-007.2" in out.splitlines()[0]
    assert world.ledger() == [] and world.approvals() == {}
    assert (world.root / FILE).read_text() == OLD                        # #1452: put back, no raw git command needed
    assert world.test_diff()[0] == 0


def test_a_refusal_prints_the_escalate_line_with_a_suggested_answer_stating_the_change_ac_239_3(world):  # AC-239.3
    world.unattended()
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE, reason="the value it asserts can not be produced")
    assert rc == 1
    first, back, second = out.splitlines()
    assert first == f"{FILE}: refused — {NO_ANSWER}" and back == f"{FILE}: put back to its last accepted content"
    assert second.startswith("  escalate: cplat component ship escalate ") and FILE in second
    assert "--cause decision" in second and "--question " in second
    assert "the value it asserts can not be produced" in second and "suggested:" in second
    assert re.search(r"\+\d+/-\d+ lines; tests changed: test_alert", second)   # the diff summary states the proposed change


def test_one_refused_file_does_not_stop_the_others_and_the_exit_is_1_ac_239_3(world):  # AC-239.3
    world.unattended()
    world.write(CHANGED_VALUE)
    world.write("# AC-007.2\ndef test_other():\n    x = 1\n    assert 1\n", OTHER)
    rc, out, _ = world.defer(FILE, OTHER)
    lines = out.splitlines()
    assert rc == 1 and lines[0] == f"{FILE}: refused — {NO_ANSWER}"
    assert f"{OTHER}: deferred approval recorded (rule: assertions kept)" in lines
    assert [e["file"] for e in world.ledger()] == [OTHER]


def test_defer_needs_the_files_and_a_reason_ac_239_3(world):  # AC-239.3
    world.unattended()
    world.write(KEPT)
    rc, _, err = world.cplat("test-diff", world.red, "--defer", FILE, "--task", "t2")
    assert rc == 2 and "--defer needs the files and --reason" in err
    rc, _, err = world.cplat("test-diff", world.red, "--defer", "--task", "t2", "--reason", WHY)
    assert rc == 2 and "--defer needs the files and --reason" in err
    assert world.ledger() == [] and world.approvals() == {}


def test_defer_in_an_attended_session_is_refused_and_records_nothing_ac_239_3(world):  # AC-239.3
    world.attended()
    world.write(KEPT)
    rc, out, err = world.defer(FILE)
    assert rc == 1 and "the user is present: approve with --approve" in err
    assert world.ledger() == [] and world.approvals() == {}
    assert world.test_diff()[0] == 1


# ---------------- AC-239.4: the record in the run ----------------

def test_the_run_record_holds_one_entry_per_deferred_file_ac_239_4(world):  # AC-239.4
    world.unattended()
    world.with_run()
    world.write(KEPT)
    assert world.defer(FILE, task="t3")[0] == 0
    (item,) = world.run_items("deferred_test_approvals")
    added, removed = diff_counts(OLD, KEPT)
    assert item["file"] == FILE and item["task"] == "t3" and item["rule"] == "assertions kept" and item["reason"] == WHY
    assert item["answer"] == ""
    assert item["diff"] == f"+{added}/-{removed} lines; tests changed: test_alert; assertion lines changed: 0"
    assert world.red.startswith(item["red"]) or item["red"].startswith(world.red)
    assert item["sha256"] == hashlib.sha256(KEPT.encode()).hexdigest()
    assert item["status"] == "pending" and item["at"]


def test_the_entry_of_the_answer_rule_holds_the_answer_text_ac_239_4(world):  # AC-239.4
    world.unattended()
    world.with_run()
    world.ship_state()
    world.write(CHANGED_VALUE)
    assert world.defer(FILE)[0] == 0
    (item,) = world.run_items("deferred_test_approvals")
    assert item["rule"] == "answer" and item["answer"] == ANSWER
    assert item["diff"].endswith("tests changed: test_alert; assertion lines changed: 1")


def test_a_second_deferral_of_the_same_file_upserts_the_run_entry_ac_239_4(world):  # AC-239.4
    world.unattended()
    world.with_run()
    world.write(KEPT)
    assert world.defer(FILE, reason="first")[0] == 0
    world.write(KEPT.replace("tmp_path", "home_dir"))
    assert world.defer(FILE, reason="second")[0] == 0
    (item,) = world.run_items("deferred_test_approvals")
    assert item["reason"] == "second"


def test_the_ledger_keeps_the_entry_the_settling_commands_need_ac_239_4(world):  # AC-239.4
    world.unattended()
    world.write(KEPT)
    branch = git(world.root, "branch", "--show-current")
    assert world.defer(FILE, task="t2")[0] == 0
    e = world.entry()
    assert e["repo"] == SLUG and e["spec"] == SPEC and e["branch"] == branch and e["status"] == "pending"
    assert e["task"] == "t2" and e["rule"] == "assertions kept" and e["reason"] == WHY and e["answer"] == ""
    assert world.red.startswith(e["red"]) or e["red"].startswith(world.red)
    assert e["sha256"] == hashlib.sha256(KEPT.encode()).hexdigest()
    assert git(world.root, "cat-file", "blob", e["before_blob"]) + "\n" == OLD      # the last accepted content, kept as a blob
    assert e["previous_approval"] is None and e["settled_at"] is None


def test_a_refused_deferral_is_counted_in_the_run_record_but_no_approval_ac_239_3(world):  # AC-239.3
    world.unattended()
    world.with_run()
    world.write(CHANGED_VALUE)
    assert world.defer(FILE, task="t4")[0] == 1
    (item,) = world.run_items("deferred_test_refusals")
    assert item["file"] == FILE and item["task"] == "t4" and item["reason"] and item["at"]
    assert world.run_items("deferred_test_approvals") == []


# ---------------- AC-239.10 (guard): --approve and the other paths stay as they are ----------------

@pytest.mark.parametrize("how", ["CPLAT_HEADLESS", "CPLAT_UNIT"])
def test_an_unattended_session_still_cannot_approve_and_nothing_is_recorded_ac_239_10(world, how):  # AC-239.10
    world.unattended(how)
    world.write(KEPT)
    rc, out, err = world.test_diff("--approve", FILE, "--reason", "system ship answer: yes, approve")
    assert rc == 1
    assert err.splitlines()[0] == "ERROR: an unattended session cannot approve a test change: only the user approves it"
    assert world.approvals() == {} and world.ledger() == []
    assert world.test_diff()[0] == 1


def test_the_fix_line_of_the_approve_refusal_names_defer_ac_239_3(world):  # AC-239.3
    """The `fix:` line of the #983 refusal names the new path (design.md, section `--approve` in an unattended session)."""
    world.unattended()
    world.write(KEPT)
    _, _, err = world.test_diff("--approve", FILE, "--reason", "x")
    assert "--defer" in err


def test_tighten_still_records_a_type_only_change_in_an_unattended_session_ac_239_10(world):  # AC-239.10
    world.unattended()
    world.write(OLD.replace("def test_hook():", "def test_hook() -> None:"))
    rc, out, err = world.test_diff("--tighten", FILE, "--task", "t2", "--reason", "the type check needs the annotation")
    assert rc == 0 and f"{FILE}: tightened by an agent, recorded" in out, out + err
    assert world.ledger() == []                                          # a tightening is no deferred approval


@pytest.mark.parametrize("how", ["CPLAT_HEADLESS", "CPLAT_UNIT"])
def test_the_helper_path_still_records_a_helper_fix_in_an_unattended_session_ac_239_10(fix_round, monkeypatch, capsys, tmp_path, how):  # AC-239.10
    root, red = fix_round
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.delenv("CPLAT_HEADLESS", raising=False)
    monkeypatch.delenv("CPLAT_UNIT", raising=False)
    monkeypatch.setenv(how, "1" if how == "CPLAT_HEADLESS" else "verification")
    (root / HELPER).write_text(HELPER_TEXT.replace("10", "12"))
    helper_commit(root, "fix(ci): the helper path")
    rc, out = helper_main(root, monkeypatch, capsys, red, "--tighten", HELPER, "--task", "t2", "--reason", HELPER_REASON)
    assert rc == 0 and f"{HELPER}: tightened by an agent, recorded" in out
    assert spec.test_diff(root, red, [])[HELPER] == (True, f"tightened by an agent: {HELPER_REASON}")
    assert not (tmp_path / "runs" / "deferred-tests.json").exists()      # a tightening is no deferred approval


def test_the_attended_session_still_approves_with_approve_ac_239_10(world):  # AC-239.10
    world.attended()
    world.write(CHANGED_VALUE)
    assert world.test_diff("--approve", FILE, "--reason", "ok")[0] == 0
    rc, out, _ = world.test_diff()
    assert rc == 0 and f"{FILE}: approved by the user: ok" in out.splitlines()



# ---------------- #1452: a refused file is put back without a raw git command ----------------

def test_a_refused_staged_change_is_put_back_in_the_work_tree_and_the_index_1452(world):
    world.unattended()
    world.write(CHANGED_VALUE)
    git(world.root, "add", FILE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: put back to its last accepted content" in out.splitlines()
    assert (world.root / FILE).read_text() == OLD
    assert git(world.root, "status", "--porcelain", "--", FILE) == ""


def test_a_refused_change_goes_back_to_the_last_deferred_content_not_the_red_commit_1452(world):
    world.unattended()
    world.write(KEPT)
    assert world.defer(FILE)[0] == 0
    world.write(KEPT_THEN_VALUE)
    assert world.defer(FILE)[0] == 1
    assert (world.root / FILE).read_text() == KEPT


def test_a_refused_new_file_is_left_in_place_1452(world):
    world.unattended()
    f = broken(world, "new")
    rc, out, _ = world.defer(f)
    assert rc == 1 and "put back" not in out and (world.root / f).is_file()


# ---------------- #1566: a refusal names the fix and never stages a revert of a committed change ----------------

def test_a_refusal_names_the_command_the_file_and_the_approve_fix_1566(world):
    world.unattended()
    world.write(CHANGED_VALUE)
    rc, out, _ = world.defer(FILE)
    assert rc == 1
    assert f"command: cplat spec test-diff --defer {FILE}" in out and f"--approve {FILE}" in out and "cause decision" in out


def test_a_refusal_never_removes_committed_content_beyond_the_last_accepted_1759(world):
    world.unattended()
    world.write(KEPT)
    git(world.root, "add", FILE)
    git(world.root, "commit", "-q", "-m", "test: tighten")
    world.write(CHANGED_VALUE)                       # an uncommitted edit on top of the committed one
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: put back to its last committed content" in out
    assert (world.root / FILE).read_text() == KEPT   # the committed lines stay
    assert git(world.root, "status", "--porcelain", "--", FILE) == ""


def test_a_refused_committed_change_is_not_put_back_as_a_staged_revert_1566(world):
    world.unattended()
    world.write(CHANGED_VALUE)
    git(world.root, "add", FILE)
    git(world.root, "commit", "-q", "-m", "test: change")
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: NOT put back" in out
    assert (world.root / FILE).read_text() == CHANGED_VALUE
    assert git(world.root, "status", "--porcelain", "--", FILE) == ""
