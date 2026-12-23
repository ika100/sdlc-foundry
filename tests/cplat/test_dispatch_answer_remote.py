"""Spec 265 t11: `dispatch_answer.answer` for the stop of a remote unit (a claim record, no worktree)."""
import json

import pytest

import dispatch_answer
import dispatch_claims
import dispatch_state as ds
from core import PlatformError
from dispatch_world import git, world  # noqa: F401  (fixture)
from waiting import with_prelude

SLUG = "acme/shop-api"
BRANCH = "feature/007-price-alerts"
CLAIM = "spec-007.1-5f2a9c1e"


@pytest.fixture()
def env(world):
    world._patch_clock()
    world.policy(sources=["specs"], slots=1)
    return world


def stopped(world, questions=("Which currency?",), ended_at="2026-11-10T10:00:00Z"):
    """A spec branch on origin carrying a checkpoint with the questions, and the escalated claim record of its unit."""
    sid = world.spec(7, "price-alerts")
    git(world.repo, "checkout", "-q", "-b", BRANCH, "origin/main")
    cp = world.repo / ".platform" / "dispatch-checkpoint.json"
    cp.parent.mkdir(exist_ok=True)
    cp.write_text(json.dumps({"schema": 1, "claim_id": CLAIM, "ship": {"phase": "build", "questions": [{"text": q} for q in questions]},
                              "units": None}))
    git(world.repo, "add", "-f", ".platform/dispatch-checkpoint.json")
    git(world.repo, "commit", "-q", "-s", "-m", "chore(dispatch): ship checkpoint")
    head = git(world.repo, "rev-parse", "HEAD")
    git(world.repo, "push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    git(world.repo, "checkout", "-q", "main")
    dispatch_claims.update(SLUG, CLAIM, lambda r: r.update(
        unit="spec-007.1", item="spec-007", key="spec-007", kind="ship", spec=sid, branch=BRANCH, status="escalated",
        head_commit=head, ended_at=ended_at, reason="asks"))
    return sid, head


def test_the_answer_is_pushed_to_the_branch_and_recorded(env):
    sid, head = stopped(env)
    lines = dispatch_answer.answer(env.repo, SLUG, "spec-007", "EUR")
    new = git(env.bare, "rev-parse", BRANCH)
    assert new != head and lines[-1] == f"Undo: git revert --no-edit {new} on {BRANCH}"
    assert any(ln.startswith("answered: spec") for ln in lines)
    rec = dispatch_claims.load(SLUG, CLAIM)
    assert rec["answers"] == {"1": "EUR"} and rec["answer_commit"] == new
    assert "Signed-off-by:" in git(env.bare, "log", "-1", "--format=%B", new)
    assert not (dispatch_claims._dir(SLUG) / "checkouts" / f"answer-{CLAIM}").exists()
    assert ds.worktree_path(SLUG, "spec-007").exists() is False


def test_a_second_answer_goes_on_top_of_the_first(env):
    stopped(env, questions=("Which currency?", "How long?"))
    first = dispatch_answer.answer(env.repo, SLUG, "spec-007", "EUR", 1)
    assert first[0].startswith("answered 1 of 2")
    dispatch_answer.answer(env.repo, SLUG, "spec-007", "two days", 2)
    rec = dispatch_claims.load(SLUG, CLAIM)
    assert rec["answers"] == {"1": "EUR", "2": "two days"}


def test_a_push_failure_records_nothing(env):
    stopped(env)
    hook = env.bare / "hooks" / "pre-receive"
    hook.write_text(with_prelude("#!/bin/sh\necho no >&2\nexit 1\n"))
    hook.chmod(0o755)
    before = git(env.bare, "rev-parse", BRANCH)
    with pytest.raises(PlatformError, match=f"the answer could not be pushed to {BRANCH}"):
        dispatch_answer.answer(env.repo, SLUG, "spec-007", "EUR")
    rec = dispatch_claims.load(SLUG, CLAIM)
    assert "answers" not in rec and "answer_commit" not in rec and git(env.bare, "rev-parse", BRANCH) == before


def test_a_fix_record_is_answered_as_an_issue(env):
    env.issue(42, labels=["triaged", "needs-decision"])
    dispatch_claims.update(SLUG, "issue-42.1-aaaaaaaa", lambda r: r.update(
        unit="issue-42.1", item="#42", key="issue-42", kind="fix", branch="fix/issue-42", status="escalated", ended_at="2026-11-10T10:00:00Z"))
    assert dispatch_answer.answer(env.repo, SLUG, "issue-42", "EUR") == ["answered: #42"]
    assert "needs-decision" not in env.labels_of(42) and any("EUR" in c for c in env.comments_of(42))


def test_no_stop_is_refused(env):
    with pytest.raises(ds.ItemRefused):
        dispatch_answer.answer(env.repo, SLUG, "spec-007", "EUR")
