"""Unit tests of `claim_docs`: the hash, the two documents built from inputs and the field checks (spec 265, task t1)."""
import copy
import hashlib

import pytest

import claim_docs

CLAIM = {"schema": 1, "claim_id": "issue-12.3-5f2a9c1e", "repo": "acme/shop", "unit": "issue-12.3", "item": "#12", "kind": "fix",
         "mode": "single", "spec": None, "branch": "fix/issue-12", "base": "main", "approve": None, "task": "/component:fix x",
         "budget": {"minutes": 90, "cost": "off"}, "loop_guard": {"calls": 7, "minutes": 3},
         "lease_expires_at": "2026-11-10T18:00:00+00:00", "resume": False, "resume_commit": None, "answer": None,
         "admission_value": None, "issue": {"number": 12, "title": "T", "body": "B", "sha256": claim_docs.issue_sha256("T", "B")},
         "run_id": "dispatch-run-1"}
OUTCOME = {"schema": 1, "claim_id": "issue-12.3-5f2a9c1e", "unit": "issue-12.3", "admission_value": None, "outcome": "done",
           "head_commit": None, "pull_request": None,
           "usage": {"tokens": {"input": 1, "output": 2, "cache_read": 0, "cache_write": 0}, "by_model": {}, "model": None,
                     "cost_usd": None, "complete": False},
           "readings": None, "reset_at": None, "escalation": None, "run_record": [], "ended_at": "2026-11-10T13:00:00+00:00"}


def broken(base, **over):
    doc = copy.deepcopy(base)
    doc.update(over)
    return doc


def test_issue_hash_joins_title_and_body_with_a_newline():
    assert claim_docs.issue_sha256("a", "b") == hashlib.sha256(b"a\nb").hexdigest()
    assert claim_docs.issue_sha256("é", "") == hashlib.sha256("é\n".encode()).hexdigest()


def test_claim_doc_has_exactly_the_claim_fields_in_order():
    record = {**CLAIM, "key": "issue-12", "slot": 1, "tracks": [], "status": "out", "schema": 9}
    doc = claim_docs.claim_doc(record, repo="acme/other")
    assert list(doc) == list(claim_docs.CLAIM_FIELDS)
    assert doc["schema"] == 1 and doc["repo"] == "acme/other" and doc["issue"] == CLAIM["issue"]
    assert claim_docs.claim_doc({**record, "issue": None}, repo="a/b")["issue"] is None


def test_valid_documents_have_no_problems():
    assert claim_docs.validate_claim(CLAIM) == []
    assert claim_docs.validate_claim(broken(CLAIM, kind="ship", spec="007-x", issue=None, claim_id="spec-007.1-0123abcd")) == []
    assert claim_docs.validate_claim(broken(CLAIM, resume=True, resume_commit="a" * 40)) == []
    assert claim_docs.validate_outcome(OUTCOME) == []


@pytest.mark.parametrize("over", [
    {"claim_id": "issue-12.3-5F2A9C1E"}, {"claim_id": "spec-7.1-5f2a9c1e"}, {"kind": "deploy"}, {"mode": "solo"},
    {"resume": "yes"}, {"resume": True, "resume_commit": None}, {"resume_commit": "nothex"}, {"admission_value": "v" * 4097},
    {"issue": None}, {"kind": "ship"}, {"budget": {"minutes": True}}, {"budget": {"turns": 1}}, {"loop_guard": {"calls": 1}},
    {"task": None}, {"lease_expires_at": 5}, {"issue": {"number": True, "title": "T", "body": "B", "sha256": "0" * 64}},
    {"issue": {"number": 1, "title": "T", "body": "B", "sha256": "ABC"}}])
def test_a_broken_claim_names_the_field(over):
    problems = claim_docs.validate_claim(broken(CLAIM, **over))
    assert problems and all(": " in p for p in problems)
    assert any(p.startswith(next(iter(over))) or p.startswith("issue") or p.startswith("resume_commit") for p in problems)


def test_a_missing_claim_field_and_a_non_object_are_problems():
    assert claim_docs.validate_claim({k: v for k, v in CLAIM.items() if k != "task"}) == ["task: missing"]
    assert claim_docs.validate_claim([]) and claim_docs.validate_outcome("x")


@pytest.mark.parametrize("over", [
    {"outcome": "exploded"}, {"head_commit": "abc"}, {"usage": None}, {"run_record": None}, {"ended_at": None},
    {"escalation": {"cause": "x"}}, {"readings": {"five_hour": []}}, {"admission_value": "v" * 4097},
    {"usage": {**OUTCOME["usage"], "complete": 1}}, {"usage": {**OUTCOME["usage"], "cost_usd": "1"}},
    {"usage": {**OUTCOME["usage"], "tokens": {"input": 1}}}, {"usage": {**OUTCOME["usage"], "by_model": {"m": {"input": 1}}}}])
def test_a_broken_outcome_is_refused(over):
    assert claim_docs.validate_outcome(broken(OUTCOME, **over))


def test_outcome_copies_identity_from_the_claim_and_ignores_overrides_of_it():
    claim = broken(CLAIM, admission_value="grant")
    doc = claim_docs.outcome_doc(claim, outcome="done", claim_id="x", unit="y", admission_value="z", schema=7, head_commit=None)
    assert (doc["schema"], doc["claim_id"], doc["unit"], doc["admission_value"]) == (1, claim["claim_id"], claim["unit"], "grant")
    assert doc["outcome"] == "done"


def test_schema_of_reads_integers_only():
    assert claim_docs.schema_of({"schema": 2}) == 2
    assert claim_docs.schema_of({"schema": True}) is None and claim_docs.schema_of([]) is None and claim_docs.schema_of({}) is None
