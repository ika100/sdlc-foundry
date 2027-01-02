"""Spec 296 acceptance tests: `cplat needs [--json]` holds one question per refused frozen file with the text of AC-296.1, its sha256
and its line ranges, however many runs or units are refused on that content (AC-296.2).

Seam: the needs world of spec 122 (`test_needs.world`, a fake `gh`, the real run list) over run records written with the run API
(`runs.start` / `runs.finish` with `deferred_test_refusals` items that carry the keys of spec 296). Contract: design.md, section
`cplat needs`.
"""
import json

import cplat
import runs
from support_296 import SKIPPED, encoded, question, sha, soft
from test_needs import SPEC_ID, items, needs_json, world  # noqa: F401  (fixture)

REPO = "acme/shop-api"
A = "tests/test_alerts.py"
B = "tests/test_hooks.py"
WHY = "adds a skip"
REASON = "the fixture needs the skip"
DIFF = "+1/-0 lines; tests changed: test_hook; assertion lines changed: 0"
STOP = f"frozen acceptance test change refused ({WHY})"


def person_refusal(file, content, at, lines="15"):
    digest = sha(content)
    return {"file": file, "task": "t2", "reason": WHY, "at": at, "sha256": digest, "proposed": REASON, "diff": DIFF, "spec": SPEC_ID,
            "person_only": True, "lines": lines, "question": question(file, WHY, REASON, DIFF, digest, lines), "blob": None,
            "proposal": encoded(content)}


def stopped(refusals, *, kind="ship"):
    rid = runs.start(kind, repo=REPO, spec=SPEC_ID)
    runs.phase(rid, "build")
    runs.finish(rid, "escalated", escalation={"reason": f"{refusals[0]['file']}: {STOP}", "cause": "decision"},
                fields={"deferred_test_refusals": refusals})
    return rid


def spec_need(doc):
    (need,) = [i for i in items(doc, "escalation") if i["id"].endswith(":frozen-tests")]
    return {**need, "questions": soft(need["questions"])}


def test_runs_and_units_refused_on_the_same_content_hold_one_question_ac_296_2(world, capsys):  # AC-296.2
    r1 = stopped([person_refusal(A, SKIPPED, "2026-10-22T08:00:00Z")], kind="dispatch")
    r2 = stopped([person_refusal(A, SKIPPED, "2026-10-22T09:00:00Z")], kind="ship")
    r3 = stopped([person_refusal(A, SKIPPED, "2026-10-22T10:00:00Z")], kind="ship")
    need = spec_need(needs_json(world, capsys))
    (q,) = need["questions"]
    digest = sha(SKIPPED)
    assert q["key"] == A and q["text"] == question(A, WHY, REASON, DIFF, digest, "15")
    assert q["sha256"] == digest and q["lines"] == "15" and q["person_only"] is True and q["answered"] is False
    assert {r1, r2, r3} <= set(q["runs"])


def test_the_question_does_not_carry_the_kept_content_ac_296_2(world, capsys):  # AC-296.2
    stopped([person_refusal(A, SKIPPED, "2026-10-22T08:00:00Z")])
    (q,) = spec_need(needs_json(world, capsys))["questions"]
    assert q["lines"] == "15" and "proposal" not in q


def test_another_content_of_the_file_replaces_the_question_ac_296_2(world, capsys):  # AC-296.2
    other = SKIPPED + "\n# more\n"
    stopped([person_refusal(A, SKIPPED, "2026-10-22T08:00:00Z")])
    r2 = stopped([person_refusal(A, other, "2026-10-22T09:00:00Z", lines="15, 17-18")])
    (q,) = spec_need(needs_json(world, capsys))["questions"]
    assert q["sha256"] == sha(other) and q["lines"] == "15, 17-18" and q["runs"] == [r2]


def test_each_file_has_its_own_question_ac_296_2(world, capsys):  # AC-296.2
    stopped([person_refusal(A, SKIPPED, "2026-10-22T08:00:00Z"), person_refusal(B, SKIPPED, "2026-10-22T08:01:00Z", lines="3")])
    stopped([person_refusal(A, SKIPPED, "2026-10-22T09:00:00Z")])
    qs = spec_need(needs_json(world, capsys))["questions"]
    assert [q["key"] for q in qs] == [A, B] and [q["lines"] for q in qs] == ["15", "3"]


def test_a_refusal_an_answer_settles_keeps_the_text_of_spec_275_ac_296_2(world, capsys):  # AC-296.2
    old = {"file": A, "task": "t2", "reason": "assertion lines changed (no answer names this file)", "at": "2026-10-22T08:00:00Z",
           "sha256": "a" * 64, "proposed": REASON, "diff": DIFF, "spec": SPEC_ID}
    stopped([old])
    (q,) = spec_need(needs_json(world, capsys))["questions"]
    assert q["person_only"] is False and q["lines"] is None and "Approve this change of" not in (q["text"] or "")


def test_the_text_form_prints_the_question_text_ac_296_2(world, capsys):  # AC-296.2
    stopped([person_refusal(A, SKIPPED, "2026-10-22T08:00:00Z")])
    stopped([person_refusal(A, SKIPPED, "2026-10-22T09:00:00Z")])
    capsys.readouterr()
    assert cplat.main(["needs", "--repo-dir", str(world.repo)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [ln for ln in lines if ln.startswith("  question ")] == [f"  question {A}: {question(A, WHY, REASON, DIFF, sha(SKIPPED), '15')}"]


def test_the_json_has_the_sha256_and_the_lines_ac_296_2(world, capsys):  # AC-296.2
    stopped([person_refusal(A, SKIPPED, "2026-10-22T08:00:00Z")])
    stopped([person_refusal(A, SKIPPED, "2026-10-22T09:00:00Z")])
    capsys.readouterr()
    assert cplat.main(["needs", "--json", "--repo-dir", str(world.repo)]) == 0
    doc = json.loads(capsys.readouterr().out)
    (q,) = spec_need(doc)["questions"]
    assert (q["sha256"], q["lines"]) == (sha(SKIPPED), "15")
