"""Spec 239 acceptance tests: `cplat spec deferred` lists, confirms, reverts and restores deferred approvals
(AC-239.5 the reviewer lines and `restore`, AC-239.6, AC-239.7).

Seams: `spec.main(["deferred", ...])` on the world of support_239.py: a repo on its feature branch, a bare `origin`, a fake `gh` on
PATH that answers `pr list` and logs every call, the ledger under the runs state dir. A deferral is made through
`cplat spec test-diff --defer` in an unattended session; the settling commands run in the user's own session. Contract: design.md.
"""
import hashlib
import json

import pytest

import runs
from support_239 import BRANCH, CHANGED_VALUE, FILE, KEPT, NEW_PR_URL, OLD, SPEC, WHY, git, world  # noqa: F401  (fixture)

CONFIRM_WHY = "I read the diff and it checks the same"


def deferred_world(world, text=KEPT, *, with_run=False):
    """A fix committed and pushed on the feature branch and recorded as a deferred approval; then the user is present."""
    world.unattended()
    if with_run:
        world.with_run()
    world.write(text)
    world.commit_push()
    rc, out, err = world.defer(FILE)
    assert rc == 0, out + err
    world.attended()
    return world


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


# ---------------- AC-239.6: list ----------------

def test_the_list_shows_every_entry_with_its_status_ac_239_6(world):  # AC-239.6
    deferred_world(world)
    rc, out, err = world.deferred(SPEC)
    assert rc == 0, err
    (line,) = [ln for ln in out.splitlines() if FILE in ln]
    assert "pending" in line and "assertions kept" in line and "t2" in line and WHY in line


def test_the_list_json_is_the_ledger_entries_ac_239_6(world):  # AC-239.6
    deferred_world(world)
    rc, out, _ = world.deferred("007", "--json")
    (entry,) = json.loads(out)
    assert rc == 0 and entry["file"] == FILE and entry["status"] == "pending" and entry["rule"] == "assertions kept"


def test_the_list_says_when_there_is_none_ac_239_6(world):  # AC-239.6
    rc, out, _ = world.deferred(SPEC)
    assert rc == 0 and out.strip() == f"no deferred test approvals for {SPEC}"


def test_an_unknown_spec_is_refused_naming_it_ac_239_6(world):  # AC-239.6
    rc, _, err = world.deferred("999")
    assert rc == 1 and "999" in err


# ---------------- AC-239.6: confirm ----------------

def test_confirm_settles_the_entry_records_the_users_approval_and_comments_ac_239_6(world):  # AC-239.6
    deferred_world(world)
    rc, out, err = world.deferred("confirm", SPEC, FILE, "--reason", CONFIRM_WHY)
    assert rc == 0, err
    assert out.strip() == f"{FILE}: deferred approval confirmed"
    e = world.entry()
    assert e["status"] == "confirmed" and e["settle_reason"] == CONFIRM_WHY and e["settled_at"]
    rec = world.approvals()[world.red][FILE]                              # A7: the user's approval of the deferred content
    assert rec["kind"] == "approved" and rec["sha256"] == sha256(KEPT) and rec["reason"] == CONFIRM_WHY
    rc, out, _ = world.test_diff()
    assert rc == 0 and f"{FILE}: approved by the user: {CONFIRM_WHY}" in out.splitlines()
    assert f"deferred test approval confirmed: {FILE} — {CONFIRM_WHY}" in world.gh_comments()


def test_confirm_comments_on_a_merged_pr_too_ac_239_6(world):  # AC-239.6
    deferred_world(world)
    world.set_pr("MERGED")
    assert world.deferred("confirm", SPEC, FILE, "--reason", CONFIRM_WHY)[0] == 0
    assert f"deferred test approval confirmed: {FILE} — {CONFIRM_WHY}" in world.gh_comments()


def test_confirm_without_a_pull_request_notes_it_and_still_confirms_ac_239_6(world):  # AC-239.6
    deferred_world(world)
    world.set_pr(None)
    rc, out, err = world.deferred("confirm", SPEC, FILE, "--reason", CONFIRM_WHY)
    assert rc == 0 and "no pull request" in out + err and world.entry()["status"] == "confirmed"
    assert world.gh_comments() == []


@pytest.mark.parametrize("how", ["CPLAT_HEADLESS", "CPLAT_UNIT"])
@pytest.mark.parametrize("verb", ["confirm", "revert"])
def test_an_unattended_session_cannot_settle_and_changes_nothing_ac_239_6_ac_239_7(world, how, verb):  # AC-239.6, AC-239.7
    deferred_world(world)
    before = world.ledger()
    world.unattended(how)
    argv = ["--reason", CONFIRM_WHY] if verb == "confirm" else []
    rc, out, err = world.deferred(verb, SPEC, FILE, *argv)
    assert rc == 1 and "only the user confirms a deferred approval" in err
    assert world.ledger() == before and world.gh_comments() == []
    assert world.test_diff()[1].count("deferred approval (rule") == 1   # the deferred record is still the one in force


def test_confirm_needs_a_reason_ac_239_6(world):  # AC-239.6
    deferred_world(world)
    assert world.deferred("confirm", SPEC, FILE)[0] == 2
    assert world.entry()["status"] == "pending"


def test_confirm_of_an_unknown_spec_or_a_file_without_a_pending_entry_names_it_ac_239_6(world):  # AC-239.6
    deferred_world(world)
    rc, _, err = world.deferred("confirm", "999", FILE, "--reason", "x")
    assert rc == 1 and "999" in err
    rc, _, err = world.deferred("confirm", SPEC, "tests/test_nothing.py", "--reason", "x")
    assert rc == 1 and "tests/test_nothing.py" in err and "no pending deferred approval" in err
    assert world.deferred("confirm", SPEC, FILE, "--reason", "x")[0] == 0
    rc, _, err = world.deferred("confirm", SPEC, FILE, "--reason", "again")   # settled once: nothing is pending any more
    assert rc == 1 and FILE in err and "no pending deferred approval" in err


def test_a_status_change_is_one_follow_up_line_in_the_run_store_ac_239_6(world, monkeypatch):  # AC-239.6
    deferred_world(world)
    seen = []
    monkeypatch.setattr(runs, "deferred_followup",
                        lambda run_id, file, status, reason, ref: seen.append((run_id, file, status, reason, ref)), raising=False)
    assert world.deferred("confirm", SPEC, FILE, "--reason", CONFIRM_WHY)[0] == 0
    ((_, file, status, reason, _),) = seen
    assert (file, status, reason) == (FILE, "confirmed", CONFIRM_WHY)


# ---------------- AC-239.7: revert ----------------

def test_revert_on_an_open_pr_commits_the_last_accepted_content_to_the_branch_ac_239_7(world):  # AC-239.7
    deferred_world(world)
    head = git(world.root, "rev-parse", "HEAD")
    rc, out, err = world.deferred("revert", SPEC, FILE)
    assert rc == 0, err
    tip = git(world.bare, "rev-parse", f"refs/heads/{BRANCH}")
    assert tip != head and out.strip() == f"{FILE}: reverted in {tip[:7]} on {BRANCH}"
    assert world.origin_file(f"refs/heads/{BRANCH}") == OLD
    message = git(world.bare, "log", "-1", "--format=%B", f"refs/heads/{BRANCH}")
    assert message.splitlines()[0] == f"test(007): revert deferred change to {FILE}" and "Signed-off-by:" in message
    e = world.entry()
    assert e["status"] == "reverted" and e["settled_at"] and tip.startswith(e["settle_ref"][:7])
    assert any(c.startswith(f"deferred test approval reverted: {FILE} — ") and tip[:7] in c for c in world.gh_comments())


def test_revert_never_touches_the_users_checkout_ac_239_7(world):  # AC-239.7
    deferred_world(world)
    head = git(world.root, "rev-parse", "HEAD")
    assert world.deferred("revert", SPEC, FILE)[0] == 0
    assert git(world.root, "rev-parse", "HEAD") == head and git(world.root, "branch", "--show-current") == BRANCH
    assert (world.root / FILE).read_text() == KEPT and git(world.root, "status", "--porcelain") == ""
    assert len(git(world.root, "worktree", "list").splitlines()) == 1     # the temporary worktree is gone


def test_a_reverted_deferral_no_longer_covers_the_content_ac_239_7(world):  # AC-239.7
    deferred_world(world)
    assert world.deferred("revert", SPEC, FILE)[0] == 0
    assert FILE not in world.approvals().get(world.red, {})
    rc, out, _ = world.test_diff()
    assert rc == 1 and f"{FILE}: changed" in out


def test_revert_puts_back_the_users_earlier_approval_not_the_red_content_ac_239_7(world):  # AC-239.7
    world.attended()
    world.write(CHANGED_VALUE)
    assert world.test_diff("--approve", FILE, "--reason", "the value was wrong")[0] == 0
    deferred_world(world, CHANGED_VALUE.replace("def test_alert(client):", "def test_alert(client, tmp_path):"))
    assert world.deferred("revert", SPEC, FILE)[0] == 0
    assert world.origin_file(f"refs/heads/{BRANCH}") == CHANGED_VALUE
    rec = world.approvals()[world.red][FILE]
    assert rec["kind"] == "approved" and rec["sha256"] == sha256(CHANGED_VALUE)


def test_revert_after_the_merge_opens_a_new_pull_request_from_the_default_branch_ac_239_7(world):  # AC-239.7
    deferred_world(world)
    git(world.root, "push", "-q", "origin", f"{BRANCH}:main")             # the PR was merged
    world.set_pr("MERGED")
    rc, out, err = world.deferred("revert", SPEC, FILE)
    assert rc == 0, err
    assert out.strip() == f"{FILE}: revert opened as {NEW_PR_URL}"
    (create,) = world.gh_creates()
    title = create[create.index("--title") + 1]
    head = create[create.index("--head") + 1]
    assert title == f"test(007): revert deferred change to {FILE}"
    assert head.startswith("revert/007-deferred-") and create[create.index("--base") + 1] == "main"
    assert world.origin_file(f"refs/heads/{head}") == OLD
    assert world.origin_file("refs/heads/main") == KEPT                   # the default branch itself is never pushed to
    e = world.entry()
    assert e["status"] == "reverted" and e["settle_ref"] == NEW_PR_URL
    assert any(c.startswith("deferred test approval reverted: ") and NEW_PR_URL in c for c in world.gh_comments())


@pytest.mark.parametrize("state, word", [(None, "missing"), ("CLOSED", "closed")])
def test_revert_without_an_open_or_merged_pull_request_changes_nothing_ac_239_7(world, state, word):  # AC-239.7
    deferred_world(world)
    world.set_pr(state)
    before, tip = world.ledger(), git(world.bare, "rev-parse", f"refs/heads/{BRANCH}")
    rc, _, err = world.deferred("revert", SPEC, FILE)
    assert rc == 1 and FILE in err and word in err and "nothing to revert" in err
    assert world.ledger() == before and git(world.bare, "rev-parse", f"refs/heads/{BRANCH}") == tip
    assert world.gh_comments() == []


def test_revert_of_an_unknown_file_names_it_ac_239_7(world):  # AC-239.7
    deferred_world(world)
    rc, _, err = world.deferred("revert", SPEC, "tests/test_nothing.py")
    assert rc == 1 and "tests/test_nothing.py" in err


# ---------------- AC-239.5: the reviewer's lines and the build's restore ----------------

def test_the_reviewer_gets_one_line_per_pending_entry_ac_239_5(world):  # AC-239.5
    deferred_world(world)
    rc, out, _ = world.deferred(SPEC, "--reviewer")
    assert rc == 0 and out.splitlines() == [f"DEFERRED: {FILE} — assertions kept — {WHY}"]


def test_the_reviewer_line_is_none_without_a_pending_entry_ac_239_5(world):  # AC-239.5
    assert world.deferred(SPEC, "--reviewer")[1].splitlines() == ["DEFERRED: none"]
    deferred_world(world)
    assert world.deferred("confirm", SPEC, FILE, "--reason", "ok")[0] == 0
    assert world.deferred(SPEC, "--reviewer")[1].splitlines() == ["DEFERRED: none"]


def test_restore_puts_back_the_last_accepted_content_and_marks_the_entry_reverted_ac_239_5(world):  # AC-239.5
    deferred_world(world, with_run=True)
    world.unattended()                                                    # the build runs it unattended
    finding = "the outbox check can no longer fail"
    rc, out, err = world.deferred("restore", SPEC, FILE, "--finding", finding)
    assert rc == 0, err
    assert out.splitlines() == [f"{FILE}: restored to its last accepted content (DEFERRED LOOSER: {finding})",
                                "  whole file: the finding names no changed test or criterion"]
    assert (world.root / FILE).read_text() == OLD
    e = world.entry()
    assert e["status"] == "reverted" and e["settle_reason"] == finding
    assert FILE not in world.approvals().get(world.red, {})
    (item,) = world.run_items("deferred_test_approvals")
    assert item["status"] == "reverted"
    rc, out, _ = world.test_diff()
    assert rc == 0 and f"{FILE}: changed" not in out
    assert world.deferred(SPEC, "--reviewer")[1].splitlines() == ["DEFERRED: none"]


def test_restore_returns_to_the_users_earlier_approval_ac_239_5(world):  # AC-239.5
    world.attended()
    world.write(CHANGED_VALUE)
    assert world.test_diff("--approve", FILE, "--reason", "the value was wrong")[0] == 0
    deferred_world(world, CHANGED_VALUE.replace("def test_alert(client):", "def test_alert(client, tmp_path):"))
    assert world.deferred("restore", SPEC, FILE, "--finding", "looser")[0] == 0
    assert (world.root / FILE).read_text() == CHANGED_VALUE
    assert world.approvals()[world.red][FILE]["sha256"] == sha256(CHANGED_VALUE)
    assert world.test_diff()[0] == 0


def test_restore_needs_a_finding_and_a_pending_entry_ac_239_5(world):  # AC-239.5
    deferred_world(world)
    assert world.deferred("restore", SPEC, FILE)[0] == 2
    assert world.entry()["status"] == "pending" and (world.root / FILE).read_text() == KEPT
    rc, _, err = world.deferred("restore", SPEC, "tests/test_nothing.py", "--finding", "x")
    assert rc == 1 and "tests/test_nothing.py" in err
