"""Unit tests of `frozen_need` (spec 275, t3): open refusals, the spec need's fold and the decision fold, on plain dicts."""
import pytest

import answer_records
import corrections
import frozen_need

REPO = "acme/shop"
SPEC = "007-price-alerts"
A = "tests/test_a.py"
B = "tests/test_b.py"
STOP = "frozen acceptance test change refused (assertion lines changed)"


def ref(file, sha, at, **kw):
    return {"file": file, "task": "t2", "reason": "assertion lines changed", "at": at, "sha256": sha * 64,
            "proposed": "the fix", "diff": "+1/-1", "spec": SPEC, **kw}


def record(run_id, refusals=(), approvals=(), cause="decision", reason=None, ended="2026-10-22T10:00:00Z"):
    return {"run_id": run_id, "repo": REPO, "spec": SPEC, "started_at": ended, "ended_at": ended,
            "escalation": {"reason": reason or f"{A}: {STOP}", "cause": cause},
            "deferred_test_refusals": list(refusals), "deferred_test_approvals": list(approvals)}


def row(run_id, refusals=(), parent=None, kind="ship", reason=None, cause="decision", since="2026-10-22T10:00:00Z"):
    return {"run_id": run_id, "kind": kind, "repo": REPO, "spec": SPEC, "parent": parent, "phase": "escalated", "stopped_in": "build",
            "stage": "Build", "level": "component", "pr": {}, "ended_at": since, "started_at": since,
            "escalation": {"reason": reason or f"{A}: {STOP}", "cause": cause}, "frozen_refusals": list(refusals)}


def item(r):
    return {"id": f"escalation:{r['run_id']}", "kind": "escalation", "stage": "Build", "since": r["ended_at"],
            "object": {"type": "run", "repo": REPO, "spec": SPEC, "run_id": r["run_id"], "pr": None, "url": None},
            "reason": r["escalation"]["reason"], "cause": r["escalation"]["cause"], "command": "x"}


@pytest.fixture(autouse=True)
def ledgers(monkeypatch):
    monkeypatch.setattr(answer_records, "answered", lambda repo, spec: {})
    monkeypatch.setattr(corrections, "entries", lambda repo, spec: [])


def refusals(r):
    return frozen_need.open_refusals(r)


def test_items_without_sha256_are_left_out():
    old = {"file": A, "task": "t2", "reason": "r", "at": "2026-10-22T08:00:00Z"}
    assert refusals(record("r", [old])) == []


def test_the_newest_item_per_file_counts_with_all_fields():
    got = refusals(record("r", [ref(A, "a", "2026-10-22T08:00:00Z"), ref(A, "b", "2026-10-22T09:00:00Z"), ref(B, "c", "2026-10-22T08:30:00Z")]))
    assert [(g["file"], g["sha256"]) for g in got] == [(A, "b" * 64), (B, "c" * 64)]
    assert set(got[0]) == {"file", "sha256", "reason", "proposed", "diff", "spec", "task", "at",
                         "person_only", "lines", "question"}


def test_a_refusal_accepted_later_in_the_record_is_not_open():
    approval = {"file": A, "at": "2026-10-22T09:00:00Z"}
    got = refusals(record("r", [ref(A, "a", "2026-10-22T08:00:00Z"), ref(B, "b", "2026-10-22T08:00:00Z")], [approval]))
    assert [g["file"] for g in got] == [B]
    assert refusals(record("r", [ref(A, "a", "2026-10-22T10:00:00Z")], [approval]))[0]["file"] == A     # refused again after it


def test_is_frozen_stop_for_records_and_rows():
    assert frozen_need.is_frozen_stop(record("r"))
    assert not frozen_need.is_frozen_stop(record("r", reason="3 CI rounds"))
    assert not frozen_need.is_frozen_stop(row("r", cause="code"))
    assert frozen_need.is_frozen_stop(row("r"))


def test_two_runs_fold_to_one_item_with_a_question_per_file_and_a_repeat_adds_nothing():
    r1 = row("r1", [ref(A, "a", "2026-10-22T08:00:00Z"), ref(B, "b", "2026-10-22T08:01:00Z")])
    r2 = row("r2", [ref(A, "a", "2026-10-22T09:00:00Z")], since="2026-10-22T09:00:00Z")
    (need,) = frozen_need.group([item(r1), item(r2)], [r1, r2])
    assert need["id"] == f"escalation:{REPO}:{SPEC}:frozen-tests"
    assert [q["key"] for q in need["questions"]] == [A, B]
    assert need["object"]["runs"] == ["r1", "r2"] and need["since"] == "2026-10-22T09:00:00Z"      # the oldest since
    assert need["reason"].startswith("2 frozen acceptance test change(s) of 007-price-alerts need your decision (2 run(s) wait)")
    assert need["questions"][0]["runs"] == ["r1", "r2"] and need["command"] == "/component:ship 007"


def test_a_changed_sha256_replaces_the_question():
    r1 = row("r1", [ref(A, "a", "2026-10-22T08:00:00Z", proposed="old")])
    r2 = row("r2", [ref(A, "c", "2026-10-22T09:00:00Z", proposed="new")])
    (need,) = frozen_need.group([item(r1), item(r2)], [r1, r2])
    (q,) = need["questions"]
    assert q["sha256"] == "c" * 64 and q["proposed"] == "new" and q["runs"] == ["r2"]


def test_another_reason_stays_its_own_item_and_items_without_open_refusals_stay():
    r1 = row("r1", [ref(A, "a", "2026-10-22T08:00:00Z")])
    other = row("r2", reason="3 CI rounds", cause="code")
    bare = row("r3")        # a frozen-test stop with no sha256 item
    got = frozen_need.group([item(other), item(r1), item(bare)], [r1, other, bare])
    assert [g["id"] for g in got] == ["escalation:r2", f"escalation:{REPO}:{SPEC}:frozen-tests", "escalation:r3"]


def test_the_refusals_of_a_child_run_count_for_the_parent():
    parent = row("p", kind="dispatch")
    child = row("c", [ref(A, "a", "2026-10-22T08:00:00Z")], parent="p")
    (need,) = frozen_need.group([item(parent)], [parent, child])
    assert need["questions"][0]["runs"] == ["c"] and need["object"]["dispatch_item"] == "spec-007"
    assert need["command"].startswith(f"cplat dispatch answer spec-007 --question {A} --answer")


def test_an_answered_question_is_marked_and_not_counted(monkeypatch):
    monkeypatch.setattr(answer_records, "answered", lambda repo, spec: {A: [{"sha256": "a" * 64}]})
    r1 = row("r1", [ref(A, "a", "2026-10-22T08:00:00Z"), ref(B, "b", "2026-10-22T08:00:00Z")])
    (need,) = frozen_need.group([item(r1)], [r1])
    assert [q["answered"] for q in need["questions"]] == [True, False]
    assert need["reason"].startswith("1 frozen acceptance test change(s)")


def test_a_corrections_ledger_entry_drops_the_question_and_an_empty_item(monkeypatch):
    monkeypatch.setattr(corrections, "entries", lambda repo, spec: [{"file": A, "at": "2026-10-22T08:30:00Z"}])
    r1 = row("r1", [ref(A, "a", "2026-10-22T08:00:00Z"), ref(B, "b", "2026-10-22T08:00:00Z")])
    (need,) = frozen_need.group([item(r1)], [r1])
    assert [q["key"] for q in need["questions"]] == [B]
    r2 = row("r2", [ref(A, "a", "2026-10-22T08:00:00Z")])
    assert frozen_need.group([item(r2)], [r2]) == []
    monkeypatch.setattr(corrections, "entries", lambda repo, spec: [{"file": A, "at": "2026-10-22T07:00:00Z"}])     # older: asked again
    assert len(frozen_need.group([item(r2)], [r2])) == 1


def test_spec_questions_match_the_need():
    r1 = row("r1", [ref(A, "a", "2026-10-22T08:00:00Z")])
    r2 = row("r2", [ref(B, "b", "2026-10-22T08:00:00Z")])
    assert [q["key"] for q in frozen_need.spec_questions([r1, r2], REPO, SPEC)] == [A, B]
    assert frozen_need.spec_questions([r1], REPO, "008-other") == []


def test_fold_counts_over_records():
    groups = [[record("a1", [ref(A, "a", "t")], ended="2026-10-22T08:00:00Z")],
              [record("a2", [ref(A, "a", "t")], ended="2026-10-22T09:00:00Z")],
              [record("b1", [ref(B, "b", "t")], ended="2026-10-22T10:00:00Z")],
              [record("z", ended="2026-10-22T11:00:00Z")]]
    got = frozen_need.fold(groups)
    assert (got["decisions"], got["specs"], got["repeats_folded"], got["folded"]) == (2, 1, 1, {1})


def test_fold_takes_time_order_not_list_order():
    late = [record("a2", [ref(A, "a", "t")], ended="2026-10-22T09:00:00Z")]
    early = [record("a1", [ref(A, "a", "t")], ended="2026-10-22T08:00:00Z")]
    assert frozen_need.fold([late, early])["folded"] == {0}


def test_fold_over_multi_record_groups():
    g1 = [record("a1", [ref(A, "a", "t")]), record("b1", [ref(B, "b", "t")])]
    g2 = [record("a2", [ref(A, "a", "t")], ended="2026-10-22T11:00:00Z")]       # a subset of g1's keys: a repeat
    g3 = [record("a3", [ref(A, "a", "t")], ended="2026-10-22T12:00:00Z"), record("c", [ref(B, "c", "t")], ended="2026-10-22T12:00:00Z")]
    got = frozen_need.fold([g1, g2, g3])
    assert (got["decisions"], got["repeats_folded"], got["folded"]) == (3, 1, {1})


def test_fold_ignores_other_causes():
    got = frozen_need.fold([[record("a", [ref(A, "a", "t")], cause="code")]])
    assert (got["decisions"], got["specs"], got["repeats_folded"]) == (0, 0, 0)
