"""Spec 296 (unit level): `cplat spec test-diff --defer` asks the person-only question, applies the person's recorded `approve` of
exactly the current content, writes back the kept proposal, refuses a rejected content, and ignores an answer the run wrote itself.

Seams: `cplat spec test-diff` in the spec 239 world (`support_239`), the answer ledger (`answer_records.record`) and the Changelog
line a bound answer is."""
import json
import subprocess

import answer_records
import spec
import testdiff_defer
import testdiff_person
from support_239 import BRANCH, FILE, OLD, SLUG, SPEC, WHY, git, world  # noqa: F401  (fixture)

# one test is removed: only the person can approve it (`test removed or renamed`)
REMOVED = OLD.replace('\n\ndef test_hook():  # AC-007.2\n    assert call_hook() == 1\n', "\n")
OTHER_REMOVED = OLD.replace("def test_alert(client):", "def test_gone(client):")
SHA = testdiff_person.content_sha(REMOVED.encode())
RANGES = testdiff_person.line_ranges(OLD, REMOVED)
WHAT = "test removed or renamed: test_hook"
QUESTION = (f"Approve this change of {FILE}, lines {RANGES} ({WHAT}; {WHY}; "
            f"{testdiff_defer.diff_summary(OLD, REMOVED)}; sha256 {SHA[:12]})? (suggested: approve)")


def state(world):
    st = {"spec": SPEC, "phase": "build", "merge": True, "branch": BRANCH}
    (world.root / ".git" / "cplat-ship.json").write_text(json.dumps(st))


def answer(world, verdict="approve", *, sha=SHA, lines=RANGES, record=True, blob=None):
    """The person's bound answer as `cplat dispatch answer` writes it: a Changelog line in a commit, in the ledger when `record`."""
    text = verdict + testdiff_person.suffix(FILE, lines, sha)
    path = world.root / "docs" / "specs" / SPEC / "spec.md"
    meta, body = spec.load(path)
    spec.save(path, meta, spec.add_changelog(body, f'answer to the stop of spec-007.1 approved by the user: "{text}"'))
    git(world.root, "add", "docs")
    git(world.root, "commit", "-qm", "docs(spec): answer to the stop of 007-price-alerts")
    commit = git(world.root, "rev-parse", "HEAD")
    if record:
        answer_records.record(testdiff_defer.repo_slug(world.root), SPEC, commit, "spec-007.1", text, file=FILE, sha256=sha,
                              lines=lines, verdict=verdict, blob=blob)
    return commit


def test_a_person_only_refusal_asks_the_exact_question_and_keeps_the_proposal(world):
    world.unattended()
    state(world)
    world.with_run()
    world.write(REMOVED)
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: refused — {WHAT}" in out
    assert f"--question '{QUESTION.replace(chr(39), '’')}'" in out
    (item,) = world.run_items("deferred_test_refusals")
    assert item["person_only"] is True and item["sha256"] == SHA and item["lines"] == RANGES and item["question"] == QUESTION
    assert testdiff_person.decode(item["proposal"]) == REMOVED.encode()
    assert subprocess.run(["git", "-C", str(world.root), "cat-file", "blob", item["blob"]], capture_output=True).stdout == REMOVED.encode()


def test_a_recorded_approve_of_the_current_content_applies_it(world):
    world.unattended()
    state(world)
    world.with_run()
    world.write(REMOVED)
    answer(world)
    rc, out, err = world.defer(FILE)
    assert rc == 0 and out.splitlines() == [f"{FILE}: approved by the user (recorded answer of "
                                            f"{answer_records.trusted_answer_lines(world.root, SPEC)[0]['date']}, lines {RANGES})"], out + err
    assert world.approvals()[next(iter(world.approvals()))][FILE]["by"] == "answer"
    (item,) = world.run_items("approved_test_diffs")
    assert item["kind"] == "answer" and item["sha256"] == SHA
    assert world.run_items("deferred_test_refusals") == []


def test_the_file_at_its_last_accepted_content_gets_the_proposal_written_back(world):
    world.unattended()
    state(world)
    world.with_run()
    blob = testdiff_defer.store_blob(world.root, REMOVED.encode())
    answer(world, blob=blob)
    assert (world.root / FILE).read_text() == OLD
    rc, out, err = world.defer(FILE)
    assert rc == 0 and "approved by the user (recorded answer of" in out, out + err
    assert (world.root / FILE).read_text() == REMOVED


def test_other_content_is_judged_as_today_and_asks_a_new_question(world):
    world.unattended()
    state(world)
    world.with_run()
    answer(world)
    world.write(OTHER_REMOVED)
    rc, out, _ = world.defer(FILE)
    new = testdiff_person.content_sha(OTHER_REMOVED.encode())
    # interface: the test-diff output line that code prints
    assert rc == 1 and "approved by the user" not in out and f"sha256 {new[:12]})? (suggested: approve)" in out
    assert SHA[:12] not in out


def test_a_recorded_reject_puts_the_file_back_without_a_question(world):
    world.unattended()
    state(world)
    world.with_run()
    world.write(REMOVED)
    answer(world, "reject: the test must stay")
    rc, out, _ = world.defer(FILE)
    assert rc == 1 and f"{FILE}: rejected by the person on " in out and ": the test must stay" in out
    assert "escalate:" not in out and (world.root / FILE).read_text() == OLD
    assert world.run_items("deferred_test_refusals") == []


def test_an_approve_the_run_committed_itself_and_a_resume_answer_are_ignored(world):
    world.unattended()
    world.with_run()
    st = {"spec": SPEC, "phase": "build", "merge": True, "branch": BRANCH,
          "resumed_from": {"reason": "stuck", "cause": "decision", "questions": [],
                           "answer": "approve" + testdiff_person.suffix(FILE, RANGES, SHA)}}
    (world.root / ".git" / "cplat-ship.json").write_text(json.dumps(st))
    world.write(REMOVED)
    answer(world, record=False)
    rc, out, _ = world.defer(FILE)
    # interface: the test-diff output line that code prints
    assert rc == 1 and "approved by the user" not in out and f"{FILE}: refused — {WHAT}" in out


def test_test_diff_passes_the_applied_file_in_a_second_clone(world, tmp_path):
    world.unattended()
    state(world)
    world.write(REMOVED)
    answer(world)
    world.commit_push("fix(test): drop the hook test")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--branch", BRANCH, str(world.bare), str(clone))
    git(clone, "config", "remote.origin.url", f"https://github.com/{SLUG}.git")
    git(clone, "config", f"url.{world.bare}.insteadOf", f"https://github.com/{SLUG}.git")
    (clone / ".git" / "cplat-ship.json").write_text(json.dumps({"spec": SPEC, "phase": "build", "merge": True, "branch": BRANCH}))
    rc, out, err = world.cplat("--repo", str(clone), "test-diff", world.red)
    assert rc == 0 and "approved by the user (recorded answer of" in out, out + err


def test_unattended_approve_is_refused_with_the_new_fix_line(world):
    world.unattended()
    world.write(REMOVED)
    rc, _, err = world.cplat("test-diff", world.red, "--approve", FILE, "--reason", WHY)
    assert rc == 1 and err.startswith("ERROR: an unattended session cannot approve a test change: only the user approves it\n")
    assert "the person's recorded approve of that exact content" in err and world.approvals() == {}
