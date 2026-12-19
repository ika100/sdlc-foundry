"""`cplat dispatch answer` decides "the answer changes criteria" against the spec as it was before the answer, not against
origin/main: a spec amended and approved on the unit branch (not landed yet) keeps its approval through an answer, also when the
approval is not committed yet; an answer that changes a criterion still sends it back to draft."""
import re

import spec as specmod
from dispatch_world import git, world  # noqa: F401  (fixture)
from test_193_answer import spec_in_worktree, stopped_spec

NEW_AC = ("Given x1, when y, then z.", "Given x1, when y, then z in euro.")


def amend_on_branch(world, sid, *, approve: bool, commit_approval: bool) -> None:
    """The spec's criteria amended on the unit branch (committed as a draft), then approved with `cplat spec approve`."""
    wt = world.worktree("spec-007")
    path = spec_in_worktree(world, sid)
    path.write_text(path.read_text().replace(*NEW_AC).replace("status: approved", "status: draft"))
    git(wt, "commit", "-qam", "amend")
    if approve:
        specmod.approve(specmod.read(path.parent), None, by="the user")
        if commit_approval:
            git(wt, "commit", "-qam", "approve")


def test_an_answer_keeps_a_spec_approved_on_the_branch_but_not_on_main(world):
    sid = stopped_spec(world)
    amend_on_branch(world, sid, approve=True, commit_approval=True)
    r = world.run("answer", "spec-7", "--answer", "EUR")
    assert r.rc == 0, r
    assert re.search(r"^answered: spec \d+; it goes on from build$", r.out, re.M), r
    text = spec_in_worktree(world, sid).read_text()
    assert "status: approved" in text and NEW_AC[1] in text
    assert "back to approval" not in text
    assert ("pr", "create") not in [tuple(a[:2]) for a in world.gh_writes()]


def test_an_uncommitted_approval_is_kept_and_committed_with_the_answer(world):
    sid = stopped_spec(world)
    amend_on_branch(world, sid, approve=True, commit_approval=False)
    r = world.run("answer", "spec-7", "--answer", "EUR")
    assert r.rc == 0, r
    assert re.search(r"^answered: spec \d+; it goes on from build$", r.out, re.M), r
    wt = world.worktree("spec-007")
    committed = git(wt, "show", f"HEAD:docs/specs/{sid}/spec.md")
    assert "status: approved" in committed and NEW_AC[1] in committed
    assert re.search(r"^- \d{4}-\d\d-\d\d approved by the user\b", committed, re.M), committed
    assert git(wt, "status", "--porcelain", "--", f"docs/specs/{sid}") == ""   # the plan set aside by the approval too


def test_an_answer_that_changes_a_criterion_of_a_branch_approved_spec_sends_it_back_to_draft(world):
    sid = stopped_spec(world)
    amend_on_branch(world, sid, approve=True, commit_approval=True)
    path = spec_in_worktree(world, sid)
    path.write_text(path.read_text().replace(NEW_AC[1], "Given x1, when y, then z in euro, rounded."))
    r = world.run("answer", "spec-7", "--answer", "Euro, rounded")
    assert r.rc == 0, r
    assert re.search(r"^back to approval: spec \d+ \(PR #\d+\)$", r.out, re.M), r
    assert "status: draft" in path.read_text()


def test_an_answer_to_an_unapproved_amendment_leaves_the_approval_to_the_person(world):
    sid = stopped_spec(world)
    amend_on_branch(world, sid, approve=False, commit_approval=False)
    r = world.run("answer", "spec-7", "--answer", "EUR")
    assert r.rc == 0, r
    assert re.search(r"^back to approval: spec \d+ \(PR #\d+\)$", r.out, re.M), r
    text = spec_in_worktree(world, sid).read_text()
    assert "status: draft" in text and 'answer of the user recorded: "EUR"; waits for approval' in text
