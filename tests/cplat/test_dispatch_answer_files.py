"""Spec 275 t6: `dispatch answer --question <file>`: the arg form, the remote path, the ledger and what reaches the runners."""
import re

import pytest

import answer_records
import dispatch_answer
import dispatch_build_claim
import dispatch_claims
import dispatch_units
import runs
from dispatch_world import git, world  # noqa: F401  (fixture)

SLUG = "acme/shop-api"
BRANCH = "feature/007-price-alerts"
CLAIM = "spec-007.1-5f2a9c1e"
A = "tests/test_alerts.py"
B = "tests/test_hooks.py"
STOP = "frozen acceptance test change refused (assertion lines changed)"


def refusal(file, sha, spec_id):
    return {"file": file, "task": "t2", "reason": "assertion lines changed (no answer names this file)", "at": "2026-11-10T11:00:00Z",
            "sha256": sha * 64, "proposed": "the fixture", "diff": "+1/-1 lines", "spec": spec_id}


def test_question_arg_has_three_forms():
    assert dispatch_answer._question_arg(None) == (None, None, None)
    assert dispatch_answer._question_arg("2") == (2, None, None)
    assert dispatch_answer._question_arg("C3") == (None, "C3", None)
    assert dispatch_answer._question_arg(A) == (None, None, A)
    with pytest.raises(Exception, match="--question nope"):
        dispatch_answer._question_arg("nope")


def test_stop_answer_puts_file_keys_after_numbered_keys_sorted_by_path():
    prev = {"kind": "ship", "status": "escalated", "answers": {B: "same", "2": "two", A: "first", "1": "one"}}
    assert dispatch_units.stop_answer(prev) == f"one; two; first ({A}); same ({B})"


def test_run_family_follows_the_parent_chain():
    rows = [{"run_id": "r1", "parent": ""}, {"run_id": "r2", "parent": "r1"}, {"run_id": "r3", "parent": "r2"}, {"run_id": "r4", "parent": "x"}]
    assert dispatch_answer._run_family(rows, "r1") == {"r1", "r2", "r3"}
    assert dispatch_answer._run_family(rows, None) == set()


def test_the_build_claim_env_carries_the_answer_commits_and_drops_an_inherited_list(monkeypatch, tmp_path):
    monkeypatch.setenv("CPLAT_ANSWER_COMMITS", "deadbeef")
    doc = {"run_id": "r1", "unit": "spec-007.1", "answer_commits": ["abc1234", "def5678"]}
    clone = tmp_path / "clone"
    clone.mkdir()
    git(clone, "init", "-q")
    env = dispatch_build_claim._env(doc, clone, tmp_path)
    assert env["CPLAT_ANSWER_COMMITS"] == "abc1234,def5678"
    env = dispatch_build_claim._env({**doc, "answer_commits": []}, clone, tmp_path)
    assert "CPLAT_ANSWER_COMMITS" not in env


@pytest.fixture()
def env(world):
    world._patch_clock()
    world.policy(sources=["specs"], slots=1)
    return world


def test_a_remote_file_answer_is_pushed_recorded_and_resumes_when_all_are_answered(env, monkeypatch):
    for var in ("CPLAT_HEADLESS", "CPLAT_UNIT", "CPLAT_SYSTEM_DIR"):
        monkeypatch.delenv(var, raising=False)
    sid = env.spec(7, "price-alerts")
    git(env.repo, "checkout", "-q", "-b", BRANCH, "origin/main")
    cp = env.repo / ".platform" / "dispatch-checkpoint.json"
    cp.parent.mkdir(exist_ok=True)
    cp.write_text('{"schema": 1, "claim_id": "%s", "ship": {"phase": "build"}, "units": null}' % CLAIM)
    git(env.repo, "add", "-f", ".platform/dispatch-checkpoint.json")
    git(env.repo, "commit", "-q", "-s", "-m", "chore(dispatch): ship checkpoint")
    head = git(env.repo, "rev-parse", "HEAD")
    git(env.repo, "push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    git(env.repo, "checkout", "-q", "main")
    rid = runs.start("dispatch", repo=SLUG, spec=sid)
    runs.phase(rid, "build")
    runs.finish(rid, "escalated", escalation={"reason": f"{A}: {STOP}", "cause": "decision"},
                fields={"deferred_test_refusals": [refusal(A, "a", sid), refusal(B, "b", sid)]})
    dispatch_claims.update(SLUG, CLAIM, lambda r: r.update(
        unit="spec-007.1", item="spec-007", key="spec-007", kind="ship", spec=sid, branch=BRANCH, status="escalated",
        head_commit=head, ended_at="2026-11-10T10:00:00Z", reason="asks", run_id=rid))
    first = dispatch_answer.answer(env.repo, SLUG, "spec-007", "yes", A)
    assert first[0] == f"answered {A}: 1 of 2 questions of spec 007 answered; it waits for the others"
    new = git(env.bare, "rev-parse", BRANCH)
    assert first[-1] == f"Undo: git revert --no-edit {new} on {BRANCH}"
    rec = dispatch_claims.load(SLUG, CLAIM)
    assert rec["answers"] == {A: "yes"} and rec["answer_commit"] == new
    assert [e["commit"] for e in answer_records.entries(SLUG, sid)] == [new]
    assert re.search(rf'answer to the stop of spec-007\.1 approved by the user: "yes \({re.escape(A)}\)"',
                     git(env.bare, "show", f"{BRANCH}:docs/specs/{sid}/spec.md"))
    second = dispatch_answer.answer(env.repo, SLUG, "spec-007", "yes too", B)
    assert second[0] == f"answered {B}: spec 007; it goes on from build"
    assert dispatch_claims.load(SLUG, CLAIM)["answers"] == {A: "yes", B: "yes too"}
