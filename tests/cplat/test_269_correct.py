"""Spec 269 acceptance tests: a frozen test an independent review finds wrong is corrected and recorded (AC-269.1, AC-269.2), a test that
only follows a path renamed on `main` passes alone (AC-269.5), and every recorded correction is listed (AC-269.6, record part).

Seams: `cplat spec corrections review ...` and `cplat spec test-diff <red> --correct <file> ...` (`spec.main`) on the world of spec 239
(support_239.py, extended by support_269.py): a repo on its feature branch, a bare `origin`, a fake `gh`; the ledger
`<runs state dir>/spec-corrections.json`, the approvals file and the run record. Contract: design.md, section Contract.
"""
import json

import pytest

from support_269 import (CORRECTED, FILE, FINDING, OLD, REASON, SPEC, add_main_specs, correct, corrected_world, git, ledger, main_moves,
                         review, world)  # noqa: F401  (fixture)

RECORDED = f"{FILE}: correction recorded (design), pending the person's approval before the merge"
NO_REVIEW = f"{FILE}: no independent review confirms this test is wrong"
PATHED = OLD.replace('    assert client.outbox == ["owner"]\n', '    assert client.outbox == ["owner"]\n    assert exists("templates/a")\n')
MOVED = PATHED.replace("templates/a", "templates/b")


# ---------------- AC-269.1: a corrected test is recorded and the build goes on ----------------

@pytest.mark.parametrize("who", ["unattended", "attended"])
def test_a_reviewed_correction_is_recorded_and_the_build_goes_on_ac_269_1(world, who):  # AC-269.1
    getattr(world, who)()
    assert review(world, "wrong", "design")[0] == 0
    world.write(CORRECTED)
    rc, out, err = correct(world)
    assert rc == 0, out + err
    assert out.splitlines() == [RECORDED]


def test_the_later_test_diff_passes_the_exact_content_as_pending_ac_269_1(world):  # AC-269.1
    corrected_world(world)
    rc, out, err = world.test_diff()
    assert rc == 0, out + err
    assert f"{FILE}: pending correction (design): {REASON}" in out.splitlines()


def test_a_further_change_after_a_correction_is_judged_again_ac_269_1(world):  # AC-269.1
    corrected_world(world)
    world.write(CORRECTED.replace('== {"sent": 2}', '== {"sent": 3}'))
    rc, out, _ = world.test_diff()
    assert rc == 1 and f"{FILE}: changed" in out


@pytest.mark.parametrize("kind", ["design", "existing"])
def test_each_kind_is_recorded_with_its_name_ac_269_1(world, kind):  # AC-269.1
    world.unattended()
    assert review(world, "wrong", kind)[0] == 0
    world.write(CORRECTED)
    rc, out, err = correct(world, kind=kind)
    assert rc == 0, out + err
    assert out.splitlines() == [f"{FILE}: correction recorded ({kind}), pending the person's approval before the merge"]
    assert [e["kind"] for e in ledger()] == [kind]


def test_a_correction_does_not_escalate_the_build_ac_269_1(world):  # AC-269.1
    world.unattended()
    world.ship_state()
    assert review(world, "wrong", "design")[0] == 0
    world.write(CORRECTED)
    assert correct(world)[0] == 0
    st = json.loads((world.root / ".git" / "cplat-ship.json").read_text())
    assert not st.get("escalated") and st["phase"] == "build"


def test_the_approvals_file_holds_the_corrected_content_ac_269_1(world):  # AC-269.1
    import hashlib
    corrected_world(world)
    rec = world.approvals()[world.red][FILE]
    assert rec["kind"] == "corrected" and rec["correction_kind"] == "design" and rec["correction"] == "C1"
    assert rec["sha256"] == hashlib.sha256(CORRECTED.encode()).hexdigest()


# ---------------- AC-269.2: what refuses a correction ----------------

def nothing_recorded(world):
    assert ledger() == [] and world.approvals() == {}


def test_without_a_review_verdict_nothing_is_recorded_ac_269_2(world):  # AC-269.2
    world.unattended()
    world.write(CORRECTED)
    rc, out, _ = correct(world)
    assert rc == 1 and out.splitlines() == [NO_REVIEW]
    nothing_recorded(world)


def test_a_review_verdict_right_keeps_the_test_as_frozen_ac_269_2(world):  # AC-269.2
    world.unattended()
    assert review(world, "right", None, finding="AC-007.1: the test is right")[0] == 0
    world.write(CORRECTED)
    rc, out, _ = correct(world)
    assert rc == 1 and out.splitlines() == [NO_REVIEW]
    nothing_recorded(world)


def test_the_newest_verdict_counts_ac_269_2(world):  # AC-269.2
    world.unattended()
    assert review(world, "wrong", "design")[0] == 0
    assert review(world, "right", None, finding="AC-007.1: on a second look the test is right")[0] == 0
    world.write(CORRECTED)
    assert correct(world)[0] == 1
    nothing_recorded(world)


REMOVED = OLD.replace('\n\ndef test_hook():  # AC-007.2\n    assert call_hook() == 1\n', "\n")
IDS = OLD.replace("# AC-007.2", "# AC-007.5")
SKIP = OLD.replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():")
FEWER = OLD.replace('    assert client.outbox == ["owner"]\n', "")


@pytest.mark.parametrize("text, reason", [
    (REMOVED, "test removed or renamed"), (IDS, "criterion ids changed"), (SKIP, "adds a skip"), (FEWER, "fewer assertions (")],
    ids=["removed", "ids", "skip", "fewer"])
def test_a_change_that_drops_a_check_is_refused_even_with_a_verdict_ac_269_2(world, text, reason):  # AC-269.2
    world.unattended()
    assert review(world, "wrong", "design")[0] == 0
    world.write(text)
    rc, out, _ = correct(world)
    assert rc == 1
    (line,) = [ln for ln in out.splitlines() if ln.startswith(f"{FILE}: refused — ")]
    assert line.startswith(f"{FILE}: refused — {reason}"), line
    nothing_recorded(world)
    assert (world.root / FILE).read_text() == text                        # the file is left as it is


def test_a_bad_kind_or_a_missing_reason_exits_2_ac_269_2(world):  # AC-269.2
    world.unattended()
    assert review(world, "wrong", "design")[0] == 0
    world.write(CORRECTED)
    assert world.cplat("test-diff", world.red, "--correct", FILE, "--kind", "typo", "--reason", REASON, "--task", "t2")[0] == 2
    assert world.cplat("test-diff", world.red, "--correct", FILE, "--kind", "design", "--task", "t2")[0] == 2
    nothing_recorded(world)


def test_the_kind_main_moved_needs_follows_ac_269_2(world):  # AC-269.2
    world.unattended()
    assert review(world, "wrong", "main-moved")[0] == 0
    world.write(CORRECTED)
    assert correct(world, kind="main-moved")[0] == 2
    nothing_recorded(world)


@pytest.mark.parametrize("by", ["coder", "tester", "quality", "svc:coder", "web:tester"])
def test_the_review_by_the_coder_or_the_tester_is_refused_ac_269_2(world, by):  # AC-269.2
    rc, out, err = review(world, "wrong", "design", by=by)
    assert rc == 2, out + err
    assert "neither the task's coder nor the test's tester" in out + err
    world.unattended()
    world.write(CORRECTED)
    assert correct(world)[0] == 1                                          # so no verdict is on record


def test_a_wrong_verdict_needs_a_kind_and_a_finding_naming_the_criterion_ac_269_2(world):  # AC-269.2
    assert review(world, "wrong", None)[0] == 2
    assert review(world, "wrong", "design", finding="no criterion named here")[0] == 2
    assert review(world, "wrong", "other")[0] == 2
    assert review(world, "maybe", "design")[0] == 2
    world.unattended()
    world.write(CORRECTED)
    assert correct(world)[0] == 1


# ---------------- AC-269.5: a path renamed on main passes without approval ----------------

def rename_world(world):
    """The frozen test names `templates/a`; `main` records the rename of `templates/a/x.txt` to `templates/b/x.txt`."""
    world.attended()
    world.write(PATHED)
    assert world.test_diff("--approve", FILE, "--reason", "adds the template check")[0] == 0
    world.commit_push("test(007): template check")
    main_moves(world, {"templates/a/x.txt": "x\n"}, "feat: templates/a")
    main_moves(world, {}, "refactor: templates/a becomes templates/b", rename=[("templates/a/x.txt", "templates/b/x.txt")])
    return world


def test_a_test_that_only_follows_a_renamed_path_passes_alone_ac_269_5(world):  # AC-269.5
    rename_world(world)
    world.write(MOVED)
    rc, out, err = world.test_diff()
    assert rc == 0, out + err
    assert f"{FILE}: path renamed on main: templates/a -> templates/b" in out.splitlines()


def test_the_rename_is_recorded_for_the_pr_and_needs_no_approval_ac_269_5(world):  # AC-269.5
    import corrections_pr
    rename_world(world)
    world.with_run()
    world.write(MOVED)
    assert world.test_diff()[0] == 0
    (item,) = world.run_items("paths_renamed_on_main")
    assert (item["file"], item["old"], item["new"]) == (FILE, "templates/a", "templates/b")
    assert ledger() == []
    block = corrections_pr.section(world.root, SPEC)
    assert "## Paths renamed on main" in block and FILE in block and "templates/a" in block and "templates/b" in block
    assert "Spec changes awaiting approval" not in block


def test_another_change_beside_the_path_is_not_a_rename_ac_269_5(world):  # AC-269.5
    rename_world(world)
    world.write(MOVED)
    assert "path renamed on main" in world.test_diff()[1]                 # the rename alone passes
    world.write(MOVED.replace('== {"sent": 1}', '== {"sent": 2}'))
    rc, out, _ = world.test_diff()
    assert rc == 1 and "path renamed on main" not in out


def test_a_path_that_main_did_not_rename_is_not_accepted_ac_269_5(world):  # AC-269.5
    rename_world(world)
    main_moves(world, {"templates/c/y.txt": "y\n"}, "feat: templates/c")
    world.write(MOVED)
    assert "path renamed on main" in world.test_diff()[1]                 # a recorded rename passes
    world.write(PATHED.replace("templates/a", "templates/c"))
    rc, out, _ = world.test_diff()
    assert rc == 1 and "path renamed on main" not in out


def test_an_old_path_that_is_still_on_main_is_not_accepted_ac_269_5(world):  # AC-269.5
    rename_world(world)
    world.write(MOVED)
    assert "path renamed on main" in world.test_diff()[1]                 # while the old path is gone from main
    main_moves(world, {"templates/a/y.txt": "y\n"}, "feat: templates/a again")
    rc, out, _ = world.test_diff()
    assert rc == 1 and "path renamed on main" not in out


def test_any_other_change_because_main_moved_is_a_correction_that_joins_the_approval_ac_269_5(world):  # AC-269.5
    add_main_specs(world, 9)
    world.unattended()
    assert review(world, "wrong", "main-moved")[0] == 0
    world.write(CORRECTED)
    rc, out, err = correct(world, kind="main-moved", follows="009-newer-rules")
    assert rc == 0, out + err
    assert out.splitlines() == [f"{FILE}: correction recorded (main-moved), pending the person's approval before the merge"]
    (e,) = ledger()
    assert e["kind"] == "main-moved" and e["follows"] == "009-newer-rules" and e["status"] == "pending"


# ---------------- AC-269.6: one item per correction, listed ----------------

def test_the_run_record_holds_one_item_per_correction_ac_269_6(world):  # AC-269.6
    corrected_world(world, with_run=True)
    (item,) = world.run_items("spec_corrections")
    assert item["id"] == "C1" and item["file"] == FILE and item["kind"] == "design" and item["reason"] == REASON
    assert item["task"] == "t2" and item["status"] == "pending" and item["at"] and item["follows"] is None
    assert item["finding"] == FINDING
    assert any('{"sent": 1}' in ln for ln in item["old"]) and any('{"sent": 2}' in ln for ln in item["new"])


def test_ids_count_up_per_spec_and_a_second_correction_of_a_file_keeps_its_id_ac_269_6(world):  # AC-269.6
    corrected_world(world)
    world.unattended()
    world.write(CORRECTED.replace('{"sent": 2}', '{"sent": 3}'))                 # a real second change of the same file
    rc, out, err = correct(world, reason="second")
    assert rc == 0 and "correction recorded" in out, out + err
    (e,) = ledger()
    assert e["id"] == "C1" and e["reason"] == "second" and e["status"] == "pending"
    other = "tests/test_hooks.py"                                                # a second file gets the next id
    assert review(world, "wrong", "existing", file=other, finding="AC-007.2: the older test expects 1")[0] == 0
    world.write("# AC-007.2\ndef test_other():\n    assert 2\n", other)
    rc, out, err = correct(world, other, kind="existing", task="t3")
    assert rc == 0, out + err
    assert [(x["id"], x["file"]) for x in ledger()] == [("C1", FILE), ("C2", other)]


def test_the_list_shows_text_and_json_ac_269_6(world):  # AC-269.6
    corrected_world(world)
    rc, out, err = world.cplat("corrections", SPEC)
    assert rc == 0, err
    (line,) = [ln for ln in out.splitlines() if FILE in ln]
    assert line.split()[:4] == ["C1", "pending", "design", FILE] and "task t2" in line and REASON in line
    rc, out, _ = world.cplat("corrections", SPEC, "--json")
    (entry,) = json.loads(out)
    assert rc == 0 and entry["id"] == "C1" and entry["file"] == FILE and entry["status"] == "pending"


def test_the_list_says_when_there_is_none_and_refuses_an_unknown_spec_ac_269_6(world):  # AC-269.6
    rc, out, _ = world.cplat("corrections", SPEC)
    assert rc == 0 and out.strip() == f"no spec corrections for {SPEC}"
    rc, _, err = world.cplat("corrections", "999")
    assert rc == 1 and "999" in err


def test_the_pr_section_lists_each_item_with_id_file_old_new_and_reason_ac_269_6(world):  # AC-269.6
    import corrections_pr
    corrected_world(world)
    block = corrections_pr.section(world.root, SPEC)
    lines = block.splitlines()
    assert lines[0] == corrections_pr.START == "<!-- cplat:spec-corrections -->" and lines[-1] == corrections_pr.END
    assert "## Spec changes awaiting approval" in block and "## Paths renamed on main" not in block
    for needle in ("C1", FILE, REASON, '{"sent": 1}', '{"sent": 2}', FINDING, "design", "pending"):
        assert needle in block, needle
    assert "cplat dispatch answer" in block and "--question C<n>" in block


def test_the_section_is_none_without_items_ac_269_6(world):  # AC-269.6
    import corrections_pr
    assert corrections_pr.section(world.root, SPEC) is None
    git(world.root, "status")
