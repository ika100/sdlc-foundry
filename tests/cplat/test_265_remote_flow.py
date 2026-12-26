"""Spec 265 acceptance tests: answers to a remote stop (AC-265.5) and the end-to-end round trip through two machines (AC-265.10).

Two state directories stand for the machines: the dispatcher's (the world of spec 167, `world.state_home`) and a slot's (one directory per
slot, `support_265.slot`, no checkout of the repo). The documents travel as files, GitHub is the fake `gh` plus the world's bare origin,
and the model calls are fakes: the premise check on the dispatcher, `support_265.FAKE_SLOT` on the slot, which commits real work, opens
pull requests and leaves a ship state that names its finished tasks.
"""
import re

import support_265 as s
from dispatch_world import git, world  # noqa: F401  (fixture)

BRANCH = "feature/007-price-alerts"
STOP_THEN_FINISH = ({"tasks": ["t1", "t2"], "stop_after": 1, "then": "escalate"}, {"tasks": ["t1", "t2"], "then": "done"})


def stopped_ship(world, slot="slot-a"):
    """A ship claimed, built on a slot until it asks a question, and reported: returns (claim, outcome)."""
    s.route_clones(world)
    s.install_slot(world, *STOP_THEN_FINISH)
    s.ship_world(world)
    doc = s.claim(world)
    r, out = s.build(world, doc, name=slot)
    assert r.rc == 0, r
    outcome = s.load(out)
    assert outcome["outcome"] == "escalated"
    r = s.report(world, outcome)
    assert r.rc == 0, r
    return doc, outcome


# ---------------------------------------------------------------- AC-265.5

def test_an_answer_is_committed_with_sign_off_to_the_unit_branch_on_github_ac_265_5(world):  # AC-265.5
    doc, outcome = stopped_ship(world)
    assert "escalation" in s.inbox_kinds(world)
    r = world.run("answer", doc["item"], "--answer", "EUR")
    assert r.rc == 0, r
    assert re.fullmatch(rf"Undo: git revert --no-edit [0-9a-f]{{40}} on {BRANCH}", r.lines[-1]), r
    head = s.origin_head(world, BRANCH)
    assert head != outcome["head_commit"] and r.lines[-1].split()[4] == head
    assert git(world.bare, "merge-base", "--is-ancestor", outcome["head_commit"], head) == ""
    message = git(world.bare, "log", "-1", "--format=%B", head)
    assert "docs(spec): answer to the stop of 007-price-alerts" in message and "Signed-off-by:" in message
    text = s.origin_file(world, head, "docs/specs/007-price-alerts/spec.md")
    assert '- Decided by the user (2026-11-10, stop of spec-007.1): Which currency? Answer: "EUR"' in text      # a local answer's wording


def test_an_answer_to_a_remote_stop_needs_no_worktree_and_leaves_nothing_behind_ac_265_5(world):  # AC-265.5
    doc, _ = stopped_ship(world)
    before = s.git_dirs(world.tmp, world.state_home)
    assert world.run("answer", doc["item"], "--answer", "EUR").rc == 0
    assert not world.worktree("spec-007").exists() and len(git(world.repo, "worktree", "list").splitlines()) == 1
    assert s.git_dirs(world.tmp, world.state_home) == before                   # no clone of the repo is left anywhere


def test_a_stop_with_two_questions_waits_for_both_answers_ac_265_5(world):  # AC-265.5
    s.route_clones(world)
    s.install_slot(world, {"tasks": ["t1"], "then": "escalate", "questions": ["Which currency?", "How long?"]})
    s.ship_world(world)
    doc = s.claim(world)
    r, out = s.build(world, doc)
    assert r.rc == 0 and s.report(world, s.load(out)).rc == 0, r
    first = world.run("answer", doc["item"], "--answer", "EUR", "--question", "1")
    assert first.rc == 0 and "answered 1 of 2" in first.out, first
    assert world.cand(world.plan(), doc["item"])["verdict"] == "held" and "escalation" in s.inbox_kinds(world)
    second = world.run("answer", doc["item"], "--answer", "two days", "--question", "2")
    assert second.rc == 0, second
    head = s.origin_head(world, BRANCH)
    assert second.lines[-1].split()[4] == head                  # the second answer is on top of the first
    text = s.origin_file(world, head, "docs/specs/007-price-alerts/spec.md")
    assert 'Which currency? Answer: "EUR"' in text and 'How long? Answer: "two days"' in text
    assert world.cand(world.plan(), doc["item"])["verdict"] == "ready" and "answer" not in s.inbox_kinds(world)
    nxt = s.claim(world)
    assert nxt["resume_commit"] == head and nxt["answer"] == "EUR; two days"


def test_the_answer_need_closes_and_the_item_is_ready_with_the_answer_in_its_next_claim_ac_265_5(world):  # AC-265.5
    doc, outcome = stopped_ship(world)
    assert world.run("answer", doc["item"], "--answer", "EUR").rc == 0
    assert "answer" not in s.inbox_kinds(world)
    assert world.cand(world.plan(), doc["item"])["verdict"] == "ready"
    nxt = s.claim(world)
    assert nxt["unit"] == "spec-007.2" and nxt["resume"] is True and nxt["answer"] == "EUR"
    assert nxt["resume_commit"] == s.origin_head(world, BRANCH) != outcome["head_commit"]      # the answer commit, not the old head


def test_an_issue_item_gets_its_comment_and_loses_needs_decision_without_a_worktree_ac_265_5(world):  # AC-265.5
    s.fix_world(world, slots=1)
    doc = s.claim(world)
    escalation = {"cause": "decision", "reason": "which currency do we show?"}
    assert s.report(world, s.outcome(doc, "escalated", escalation=escalation)).rc == 0
    assert "needs-decision" in world.labels_of(42)
    r = world.run("answer", "#42", "--answer", "EUR")
    assert r.rc == 0, r
    assert "needs-decision" not in world.labels_of(42) and any("EUR" in c for c in world.comments_of(42))
    assert not world.worktree("issue-42").exists()
    assert s.claim(world)["unit"] == "issue-42.2"


# ---------------------------------------------------------------- AC-265.10

def test_a_fix_unit_goes_through_two_machines_to_a_merged_pull_request_ac_265_10(world):  # AC-265.10
    s.route_clones(world)
    s.install_slot(world, {"then": "done"})
    s.fix_world(world)
    doc = s.claim(world)                                              # machine one prints the claim ...
    r, out = s.build(world, doc)                                      # ... a file is carried to machine two, which builds ...
    assert r.rc == 0, r
    assert s.pr_state(world, 100) == "OPEN"                           # the slot stops before the merge
    report = s.report(world, s.load(out))                             # ... the outcome file is carried back and reported
    assert report.rc == 0, report
    assert s.pr_state(world, 100) == "MERGED" and world.issue_of(42)["state"] == "CLOSED"
    assert [e["item"] for e in s.delivered(world)] == ["#42"]
    assert (world.tmp / "slot-state").is_dir() and not (world.tmp / "slot-state" / "sdlc-foundry" / "dispatch").exists()   # two states
    assert world.dispatch_dir().is_dir() and world.run("status", "--json").json()["slots"]["remote"] == []


def test_an_escalated_answered_unit_is_built_again_on_a_fresh_slot_and_merges_ac_265_10(world):  # AC-265.10
    doc, outcome = stopped_ship(world, "slot-a")
    assert world.run("answer", doc["item"], "--answer", "EUR").rc == 0
    second = s.claim(world)
    assert second["resume"] is True and second["unit"] == "spec-007.2"
    r, out = s.build(world, second, name="slot-b")                    # a slot directory of its own: no file of the first one
    assert r.rc == 0, r
    assert s.load(out)["outcome"] == "ready-to-land"
    report = s.report(world, s.load(out), "second-outcome.json")
    assert report.rc == 0, report
    assert s.pr_state(world, 100) == "MERGED"
    assert [e["item"] for e in s.delivered(world)] == [doc["item"]]
    assert s.tasks_run(world) == ["t1", "t2"]                         # no checkpoint task ran twice
    assert world.run("status", "--json").json()["slots"]["remote"] == []
