"""Spec 275 acceptance tests: `cplat needs [--json]` shows one escalation need per spec for the stops on refused frozen-test
changes, with one question per refused file (AC-275.5).

Seam: the needs world of spec 122 (`test_needs.world`, a fake `gh`, the real run list) over run records written with the run API
(`runs.start` / `runs.finish` with `deferred_test_refusals` items). Contract: design.md, section `cplat needs`.
"""
import json

import cplat
import runs
from test_needs import SPEC_ID, items, needs_json, world  # noqa: F401  (fixture)

REPO = "acme/shop-api"
A = "tests/test_alerts.py"
B = "tests/test_hooks.py"
STOP = "frozen acceptance test change refused (assertion lines changed)"


def refusal(file, sha, at, proposed="the fixture read the wrong home", diff="+1/-1 lines; assertion lines changed: 1"):
    return {"file": file, "task": "t2", "reason": "assertion lines changed (no answer names this file)", "at": at, "sha256": sha * 64,
            "proposed": proposed, "diff": diff, "spec": SPEC_ID}


def stopped(refusals, *, reason=None, cause="decision", kind="ship"):
    rid = runs.start(kind, repo=REPO, spec=SPEC_ID)
    runs.phase(rid, "build")
    runs.finish(rid, "escalated", escalation={"reason": reason or f"{refusals[0]['file']}: {STOP}", "cause": cause},
                fields={"deferred_test_refusals": refusals} if refusals else None)
    return rid


def spec_need(doc):
    return [i for i in items(doc, "escalation") if i["id"].endswith(":frozen-tests")]


def test_two_runs_of_one_spec_give_one_need_with_a_question_per_file_ac_275_5(world, capsys):  # AC-275.5
    r1 = stopped([refusal(A, "a", "2026-10-22T08:00:00Z"), refusal(B, "b", "2026-10-22T08:01:00Z")])
    r2 = stopped([refusal(A, "a", "2026-10-22T09:00:00Z")])                 # the same file at the same content: a repeat
    doc = needs_json(world, capsys)
    escalations = items(doc, "escalation")
    assert len(escalations) == 1, escalations
    (need,) = escalations
    assert need["id"] == f"escalation:{REPO}:{SPEC_ID}:frozen-tests" and need["kind"] == "escalation" and need["cause"] == "decision"
    assert need["object"]["repo"] == REPO and need["object"]["spec"] == SPEC_ID
    assert set(need["object"]["runs"]) == {r1, r2}
    assert [q["key"] for q in need["questions"]] == [A, B]
    assert all(q["answered"] is False for q in need["questions"])
    assert need["reason"].startswith("2 frozen acceptance test change(s) of 007-price-alerts need your decision")
    assert "ship 007" in need["command"]


def test_each_file_is_asked_once_with_its_newest_refusal_ac_275_5(world, capsys):  # AC-275.5
    r1 = stopped([refusal(A, "a", "2026-10-22T08:00:00Z", proposed="old fix")])
    r2 = stopped([refusal(A, "c", "2026-10-22T09:00:00Z", proposed="new fix")])        # the content changed: the newer one counts
    needs = spec_need(needs_json(world, capsys))
    assert len(needs) == 1
    (need,) = needs
    (q,) = need["questions"]
    assert q["key"] == A and q["sha256"] == "c" * 64 and q["proposed"] == "new fix"
    assert q["since"] == "2026-10-22T09:00:00Z" and r2 in q["runs"]
    assert set(need["object"]["runs"]) == {r1, r2}


def test_an_escalation_of_the_spec_with_another_reason_stays_its_own_need_ac_275_5(world, capsys):  # AC-275.5
    stopped([refusal(A, "a", "2026-10-22T08:00:00Z")])
    stopped([refusal(B, "b", "2026-10-22T08:30:00Z")])
    other = stopped([], reason="3 CI fix rounds without progress", cause="code")
    doc = needs_json(world, capsys)
    assert len(spec_need(doc)) == 1
    (single,) = [i for i in items(doc, "escalation") if not i["id"].endswith(":frozen-tests")]
    assert single["object"]["run_id"] == other and "3 CI fix rounds" in single["reason"]


def test_one_frozen_test_stop_is_also_a_spec_need_ac_275_5(world, capsys):  # AC-275.5
    stopped([refusal(A, "a", "2026-10-22T08:00:00Z")])
    (need,) = items(needs_json(world, capsys), "escalation")
    assert need["id"].endswith(":frozen-tests") and [q["key"] for q in need["questions"]] == [A]


def test_the_text_form_lists_the_questions_ac_275_5(world, capsys):  # AC-275.5
    stopped([refusal(A, "a", "2026-10-22T08:00:00Z"), refusal(B, "b", "2026-10-22T08:01:00Z")])
    stopped([refusal(A, "a", "2026-10-22T09:00:00Z")])
    capsys.readouterr()
    assert cplat.main(["needs", "--repo-dir", str(world.repo)]) == 0
    lines = capsys.readouterr().out.splitlines()
    questions = [ln for ln in lines if ln.startswith("  question ")]
    assert [ln.split(":")[0] for ln in questions] == [f"  question {A}", f"  question {B}"], lines
    assert sum("frozen acceptance test change" in ln and "need your decision" in ln for ln in lines) == 1


def test_the_json_and_the_need_agree_on_the_waiting_runs_ac_275_5(world, capsys):  # AC-275.5
    ids = {stopped([refusal(A, "a", "2026-10-22T08:00:00Z")]), stopped([refusal(A, "a", "2026-10-22T09:00:00Z")]),
           stopped([refusal(B, "b", "2026-10-22T10:00:00Z")])}
    capsys.readouterr()
    assert cplat.main(["needs", "--json", "--repo-dir", str(world.repo)]) == 0
    doc = json.loads(capsys.readouterr().out)
    needs = spec_need(doc)
    assert len(needs) == 1
    (need,) = needs
    assert set(need["object"]["runs"]) == ids and need["object"]["run_id"] in ids
