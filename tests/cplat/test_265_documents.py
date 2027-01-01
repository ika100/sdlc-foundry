"""Spec 265 acceptance tests: the claim and outcome documents on the public page (AC-265.11) and their hash and checks (AC-265.13).

Seam: `claim_docs` (the pure module of the two documents), `json_outputs` (the page grammar, extended by `DOCUMENTS` and `PUBLIC`), the
real page `docs/JSON-OUTPUTS.md` and the fixtures of `support_json_outputs.documents`. The documents under test are written by hand
from the tables of design.md, so a page that drifts from the design fails here.
"""
from pathlib import Path

import pytest

import support_265 as s

ROOT = Path(__file__).resolve().parents[2]
CLAIM, OUTCOME = "cplat dispatch claim", "cplat dispatch build-claim"

CLAIM_FIELDS = {
    "schema": ("integer", "no"), "claim_id": ("string", "no"), "repo": ("string", "no"), "unit": ("string", "no"),
    "item": ("string", "no"), "kind": ("string", "no"), "mode": ("string", "no"), "spec": ("string", "yes"),
    "branch": ("string", "no"), "base": ("string", "no"), "approve": ("string", "yes"), "task": ("string", "no"),
    "budget": ("object", "no"), "loop_guard": ("object", "no"), "lease_expires_at": ("string", "no"), "resume": ("boolean", "no"),
    "resume_commit": ("string", "yes"), "answer": ("string", "yes"), "admission_value": ("string", "yes"), "issue": ("object", "yes"),
    "issue.number": ("integer", "no"), "issue.title": ("string", "no"), "issue.body": ("string", "no"),
    "issue.sha256": ("string", "no"), "run_id": ("string", "no")}
OUTCOME_FIELDS = {
    "schema": ("integer", "no"), "claim_id": ("string", "no"), "unit": ("string", "no"), "admission_value": ("string", "yes"),
    "outcome": ("string", "no"), "head_commit": ("string", "yes"), "pull_request": ("string", "yes"), "usage": ("object", "no"),
    "usage.tokens": ("object", "no"), "usage.by_model": ("object", "no"), "usage.model": ("string", "yes"),
    "usage.cost_usd": ("number", "yes"), "usage.complete": ("boolean", "no"), "readings": ("object", "yes"),
    "reset_at": ("string", "yes"), "escalation": ("object", "yes"), "run_record": ("array", "no"), "ended_at": ("string", "no")}


def jo():
    import json_outputs
    return json_outputs


def pages(names=None):
    return jo().parse_page((ROOT / jo().PAGE).read_text(), names=names or jo().PUBLIC)


# ---------------------------------------------------------------- AC-265.11

def test_public_is_the_six_outputs_and_the_two_documents_ac_265_11():  # AC-265.11
    assert tuple(jo().DOCUMENTS) == (CLAIM, OUTCOME) and tuple(jo().PUBLIC) == tuple(jo().OUTPUTS) + tuple(jo().DOCUMENTS) + tuple(jo().STREAMS)
    assert len(jo().OUTPUTS) == 6


def test_the_page_lists_both_documents_each_with_its_schema_number_ac_265_11():  # AC-265.11
    page = pages()
    assert tuple(page) == jo().PUBLIC
    assert page[CLAIM].schema == 1 and page[OUTCOME].schema == 1
    assert tuple(jo().parse_page((ROOT / jo().PAGE).read_text())) == tuple(jo().OUTPUTS)         # spec 263's reading of the page stays


@pytest.mark.parametrize("name, expected", [(CLAIM, CLAIM_FIELDS), (OUTCOME, OUTCOME_FIELDS)])
def test_every_field_is_listed_with_type_nullability_and_a_meaning_ac_265_11(name, expected):  # AC-265.11
    fields = pages()[name].fields
    for path, (type_, null) in expected.items():
        assert path in fields, (name, path)
        assert (fields[path].type, fields[path].null) == (type_, null), (name, path)
        assert fields[path].meaning.strip(), (name, path)


def test_the_page_says_what_the_claim_command_prints_when_it_hands_out_nothing_ac_265_11():  # AC-265.11
    import re
    text = (ROOT / jo().PAGE).read_text()
    m = re.search(rf"^## `{CLAIM}`\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, "the page has a section of the claim document"
    assert '"claim": null' in m[1] and "reason" in m[1]


def test_hand_made_documents_conform_to_the_page_ac_265_11():  # AC-265.11
    page = pages()
    full_outcome = s.outcome(s.fix_claim_doc(None, admission_value="grant"), "usage-limit", head_commit="a" * 40,
                             pull_request="https://github.com/acme/shop-api/pull/7", reset_at="2026-11-10T20:00:00+00:00",
                             escalation={"cause": "decision", "reason": "why"},
                             readings={"five_hour": [{"at": 1, "used": 2, "resets_at": 3}], "seven_day": []})
    for doc in (s.fix_claim_doc(None), s.ship_claim_doc(None, approve="self", resume=True, resume_commit="b" * 40, answer="EUR")):
        assert jo().check_output(page[CLAIM], doc) == []
    assert jo().check_output(page[OUTCOME], full_outcome) == [] and jo().check_output(page[OUTCOME], s.outcome(s.fix_claim_doc(None))) == []
    assert jo().check_output(page[CLAIM], {**s.fix_claim_doc(None), "schema": 2}) != []
    assert jo().check_output(page[CLAIM], {k: v for k, v in s.fix_claim_doc(None).items() if k != "task"}) != []


def test_the_fixtures_of_the_contract_check_cover_both_documents_ac_265_11():  # AC-265.11
    page, docs = pages(), s.documents()                  # claims and outcomes the producers make from fixture records
    for name in (CLAIM, OUTCOME):
        assert name in docs and docs[name]
        assert [p for doc in docs[name] for p in jo().check_output(page[name], doc)] == [], name
        assert jo().reached(page[name], docs[name]) == set(page[name].fields), name


def test_the_comparison_with_a_release_covers_the_documents_ac_265_11():  # AC-265.11
    new = pages()
    old = {n: o for n, o in new.items()}
    assert jo().compare(old, new, since="v1") == []
    text = (ROOT / jo().PAGE).read_text().replace("| `resume_commit` |", "| `resume_commit_x` |", 1)
    changed = jo().parse_page(text, names=jo().PUBLIC)
    problems = jo().compare(old, changed, since="v1")
    assert len(problems) == 1 and CLAIM in problems[0] and "resume_commit" in problems[0]
    assert jo().compare({}, new) == []


def test_a_changelog_entry_names_the_remote_slot_verbs_and_the_two_documents_ac_265_11():  # AC-265.11
    import re

    from changelog_support import changelog_entry
    entries = [e for kind in ("*.added.md", "*.changed.md") for e in changelog_entry(re.compile(r"cplat dispatch claim"), fragment=kind)]
    assert any("build-claim" in e and "report-claim" in e and "outcome" in e.lower() for e in entries)


# ---------------------------------------------------------------- claim_docs: the hash and the checks (AC-265.13, AC-265.3)

def test_the_issue_hash_is_the_sha256_of_title_newline_body_ac_265_13():  # AC-265.13
    import claim_docs
    assert claim_docs.issue_sha256("T", "B") == s.sha("T", "B")
    assert claim_docs.issue_sha256("é", "ü\n") == s.sha("é", "ü\n") and claim_docs.issue_sha256("a\nb", "") != claim_docs.issue_sha256("a", "b")


def test_a_valid_claim_and_outcome_pass_and_every_broken_field_is_named_ac_265_3():  # AC-265.3
    import claim_docs
    assert claim_docs.SCHEMA == 1 and claim_docs.schema_of({"schema": 2}) == 2 and claim_docs.schema_of([]) is None
    assert claim_docs.validate_claim(s.fix_claim_doc(None)) == [] and claim_docs.validate_claim(s.ship_claim_doc(None)) == []
    broken = {k: v for k, v in s.fix_claim_doc(None).items() if k != "task"}
    assert [p for p in claim_docs.validate_claim(broken) if p.startswith("task:")]
    assert claim_docs.validate_claim(s.fix_claim_doc(None, resume=True, resume_commit="nothex")) != []
    assert claim_docs.validate_claim(s.fix_claim_doc(None, admission_value="v" * 4097)) != []
    assert claim_docs.validate_claim(s.fix_claim_doc(None, issue=None)) != []                 # a fix needs its text
    assert claim_docs.validate_claim(s.ship_claim_doc(None, kind="deploy")) != []
    assert claim_docs.validate_claim("not an object") != []
    claim = s.fix_claim_doc(None, admission_value="grant")
    assert claim_docs.validate_outcome(s.outcome(claim, "escalated", escalation={"cause": "decision", "reason": "r"})) == []
    assert claim_docs.validate_outcome(s.outcome(claim, "exploded")) != []
    assert claim_docs.validate_outcome({k: v for k, v in s.outcome(claim).items() if k != "usage"}) != []


def test_an_outcome_copies_claim_id_unit_and_admission_value_from_the_claim_ac_265_3():  # AC-265.3
    import claim_docs
    claim = s.fix_claim_doc(None, admission_value="grant")
    out = claim_docs.outcome_doc(claim, **{k: v for k, v in s.outcome(claim, "done").items() if k not in ("claim_id", "unit", "admission_value", "schema")})
    assert (out["schema"], out["claim_id"], out["unit"], out["admission_value"]) == (1, claim["claim_id"], claim["unit"], "grant")
