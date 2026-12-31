"""Unit tests of onesession_review: the claude call (a fake script), judging and verification.md (spec 292, AC-292.6, AC-292.7)."""
import json
import stat
import sys

import pytest

import onesession_review as rv
from waiting import with_prelude

CRIT = [{"id": "AC-1.1", "verdict": "met", "test": "tests/t.py::test_a", "reason": "asserts"},
        {"id": "AC-1.2", "verdict": "met", "test": "tests/t.py::test_b", "reason": "asserts"}]


class Sp:
    def active_acs(self):
        return ["AC-1.1", "AC-1.2"]


def fake_claude(tmp_path, monkeypatch, reply, code=0):
    exe = tmp_path / "claude"
    call = tmp_path / "call.json"
    exe.write_text(with_prelude(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        f"open({str(call)!r}, 'w').write(json.dumps({{'argv': sys.argv[1:], 'unit': os.environ.get('CPLAT_UNIT')}}))\n"
        f"print(json.dumps({{'type': 'result', 'is_error': False, 'result': {reply!r}, 'total_cost_usd': 0.25,\n"
        "                  'usage': {'input_tokens': 3, 'output_tokens': 4}}))\n"
        f"sys.exit({code})\n"))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CPLAT_CLAUDE", str(exe))
    monkeypatch.setenv("CPLAT_UNIT", "task:t1")
    return call


def inputs():
    return rv.Inputs("SPEC TEXT", "+code", [{"name": "lint", "result": "green"}],
                     [{"id": "F1", "file": "src/a.py", "line": 2, "what": "x", "source": "y = 1", "not_tried_again": False}], [])


def test_the_reviewer_is_read_only_and_gets_no_unit_env(tmp_path, monkeypatch):
    call = fake_claude(tmp_path, monkeypatch, json.dumps({"criteria": CRIT, "survivors": [
        {"id": "F1", "verdict": "not observable", "reason": "r"}], "changes": []}))
    r = rv.review(tmp_path, Sp(), inputs())
    c = json.loads(call.read_text())
    assert c["argv"][c["argv"].index("--tools") + 1] == "Read,Glob,Grep" and c["unit"] is None
    assert r.passed and r.findings == [] and r.tokens == 7 and r.cost_usd == 0.25


def test_a_reply_without_json_fails(tmp_path, monkeypatch):
    fake_claude(tmp_path, monkeypatch, "not json")
    with pytest.raises(rv.ReviewFailed):
        rv.review(tmp_path, Sp(), inputs())


def test_a_failing_process_fails(tmp_path, monkeypatch):
    fake_claude(tmp_path, monkeypatch, "{}", code=3)
    with pytest.raises(rv.ReviewFailed):
        rv.review(tmp_path, Sp(), inputs())


def test_the_last_object_of_the_reply_counts(tmp_path, monkeypatch):
    reply = 'first {"criteria": []} then ' + json.dumps({"criteria": CRIT})
    fake_claude(tmp_path, monkeypatch, reply)
    assert rv.review(tmp_path, Sp(), rv.Inputs("s", "d", [], [], [])).passed


def test_prompt_sections_in_order_and_no_stray_headers():
    p = rv.prompt(inputs())
    assert p.index("## SPEC") < p.index("## DIFF") < p.index("## CHECKS") < p.index("## SURVIVORS") < p.index("## CHANGES")
    assert p.count("CHECKS") == 1 and p.count("SURVIVORS") == 1


def test_judge_findings():
    ok, f = rv.judge({"criteria": [CRIT[0], {"id": "AC-1.2", "verdict": "met"}], "survivors": [], "changes": []},
                     ["AC-1.1", "AC-1.2"], ["F1"], ["C1"], labels={"F1": "F1 a.py:1 x", "C1": "C1 test removed t.py:3"})
    assert not ok
    assert f == ["- AC-1.2: not met — the verdict names no test", "- F1: no verdict",
                 "- C1: no judgement (counts as refused)"]


def test_judge_survivor_and_change_refusals_and_ignored_ids():
    v = {"criteria": CRIT + [{"id": "AC-9", "verdict": "not met"}],
         "survivors": [{"id": "F1", "verdict": "gap", "reason": "no pin"}, {"id": "F2", "verdict": "not observable"}],
         "changes": [{"id": "C1", "verdict": "refused", "reason": "why"}, {"id": "C2", "verdict": "allowed"}]}
    ok, f = rv.judge(v, ["AC-1.1", "AC-1.2"], ["F1", "F2"], ["C1", "C2"],
                     labels={"F1": "F1 a:1 x", "F2": "F2 a:2 y", "C1": "C1 test removed t:3", "C2": "C2 test changed t:4"})
    assert not ok and f[0] == "- F1 a:1 x: gap — no pin" and f[1].startswith("- F2 a:2 y: gap")
    assert f[2] == "- C1 test removed t:3: refused — why" and f[3].startswith("- C2 test changed t:4: refused")


def test_judge_allowed_with_a_reason_or_criterion_passes():
    v = {"criteria": CRIT, "survivors": [], "changes": [{"id": "C1", "verdict": "allowed", "criterion": "AC-1.1"},
                                                          {"id": "C2", "verdict": "allowed", "reason": "same checks"}]}
    assert rv.judge(v, ["AC-1.1", "AC-1.2"], [], ["C1", "C2"]) == (True, [])


def test_render_verification_format():
    chg = [{"id": "C1", "kind": "test removed", "file": "t.py", "line": 3, "detail": "test_x"}]
    v = {"criteria": CRIT, "survivors": [{"id": "F1", "verdict": "not observable", "reason": "r"}],
         "changes": [{"id": "C1", "verdict": "allowed", "criterion": "AC-1.1"}]}
    text = rv.render_verification("007-x", v, True, rounds=1, sha="abcdef1234", active_ids=["AC-1.1", "AC-1.2"],
                                  survivors=[{"id": "F1", "file": "a.py", "line": 2, "what": "x", "source": "y = 1",
                                              "not_tried_again": False}],
                                  changes=chg, checks=[{"name": "lint", "result": "green"}],
                                  fault_line="fault check: 2 of 2 faults tried, 1 caught")
    assert "**Result:** pass" in text and "rounds 1 of 3 · reviewed abcdef1" in text
    assert "| C1 | test removed | t.py:3 | allowed | criterion AC-1.1 |" in text
    assert "fault check: 2 of 2 faults tried, 1 caught" in text and "| F1 a.py:2 x | not observable | r |" in text
    assert "| lint | green |" in text
    none = rv.render_verification("007-x", v, False, rounds=0, sha="abc", active_ids=[], survivors=[], changes=[], checks=[],
                                  fault_line="l")
    assert "**Result:** fail" in none and "None listed." in none


def surv(file, line, what, source="x = 1", again=False):
    return {"file": file, "line": line, "what": what, "source": source, "not_tried_again": again}


def test_forty_survivors_all_in_prompt_and_verification_in_order():
    rows = rv.survivor_rows([surv(f"src/f{i % 4}.py", 40 - i, f"w{i}") for i in range(40)])
    assert [r["id"] for r in rows] == [f"F{i}" for i in range(1, 41)]
    assert rows == sorted(rows, key=lambda r: (r["file"], r["line"]))
    p = rv.prompt(rv.Inputs("s", "d", [], rows, []))
    text = rv.render_verification("007-x", {}, False, rounds=1, sha="abc", active_ids=[], survivors=rows, changes=[],
                                  checks=[], fault_line="l")
    for src in (p, text):
        pos = [src.index(f"F{i} ") for i in range(1, 41)]
        assert pos == sorted(pos)
    assert all(f"| {r['id']} {r['fault']} | no verdict |" in text for r in rows)


def test_two_survivors_of_one_line_stand_under_one_source_line():
    rows = rv.survivor_rows([surv("a.py", 12, "Lt → GtE", "if a < b:"), surv("a.py", 12, "return value → None", "if a < b:", True),
                             surv("b.py", 3, "True → False", "return True")])
    p = rv.prompt(rv.Inputs("s", "d", [], rows, []))
    assert "a.py:12  if a < b:\n  F1 Lt → GtE\n  F2 return value → None (not tried again)\nb.py:3  return True\n  F3 True → False" in p
    assert p.count("if a < b:") == 1


def test_no_survivors_say_none():
    assert rv.prompt(rv.Inputs("s", "d", [], [], [])).endswith("## SURVIVORS\nnone\n\n## CHANGES\nnone")


def test_prompt_carries_the_not_observable_rule():
    assert "no input, output, stored data or error could show the fault" in rv.RULES
    assert "Give each id its own verdict" in rv.RULES


def test_a_missing_verdict_for_one_survivor_of_a_line_is_a_finding():
    ok, f = rv.judge({"criteria": CRIT, "survivors": [{"id": "F1", "verdict": "not observable", "reason": "r"}], "changes": []},
                     ["AC-1.1", "AC-1.2"], ["F1", "F2"], [], labels={"F2": "F2 a.py:12 Lt → GtE"})
    assert not ok and f == ["- F2: no verdict"]


def test_review_labels_name_the_fault(tmp_path, monkeypatch):
    fake_claude(tmp_path, monkeypatch, json.dumps({"criteria": CRIT, "survivors": [
        {"id": "F1", "verdict": "gap", "reason": "pin it"}], "changes": []}))
    r = rv.review(tmp_path, Sp(), inputs())
    assert r.findings == ["- F1 src/a.py:2 x: gap — pin it"]


def test_model_of_reads_the_reviewer_front_matter(tmp_path):
    f = tmp_path / "r.md"
    f.write_text("---\nname: reviewer\nmodel: sonnet\n---\nbody\n")
    assert rv.model_of(f) == "sonnet" and rv.model_of(tmp_path / "none.md") == rv.DEFAULT_MODEL
    assert rv.model_of() == "opus"
