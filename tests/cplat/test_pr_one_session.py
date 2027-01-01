"""Unit tests of the one-session PR texts, the gate filter and the benchmark path (spec 292, t9)."""
from pathlib import Path

import evalgate
import onesession_state
import pr_open
import pr_summary
import runs_built

VERIFICATION = """# Verification — x

**Result:** pass

## Changed tests and checks
| Item | Kind | Where | Judgement | Reason |
|---|---|---|---|---|
| C1 | test removed | tests/a.py:3 | allowed | AC-1 |

## Fault check
fault check incomplete: 1 of 3 faults tried
| Fault | Verdict | Reason |
"""


def test_fault_line_is_the_first_line_under_the_heading(tmp_path):
    (tmp_path / "verification.md").write_text(VERIFICATION)
    assert pr_summary.fault_line(tmp_path) == "fault check incomplete: 1 of 3 faults tried"
    assert pr_summary.fault_line(tmp_path / "missing") == ""
    assert pr_summary.fault_line(None) == ""


def test_review_line_names_the_path_and_rounds():
    line = pr_summary._review(None, None, None, [], 2)
    assert line.startswith("one-session build, rounds 2 of 3; ")
    assert "one-session" not in pr_summary._review(None, None, None, [])


def test_runs_built_names_the_path_only_for_a_one_session_record(tmp_path):
    rec = {"run_id": "r1", "kind": "build", "build_path": "one-session", "one_session": {"rounds": 1}}
    assert "Build path: one-session, rounds 1 of 3" in runs_built.render(runs_built.collect(rec, tmp_path))
    plain = {"run_id": "r2", "kind": "build", "build_path": "role-agents"}
    assert "Build path" not in runs_built.render(runs_built.collect(plain, tmp_path))


class Spec:
    id = "007-x"

    def __init__(self, d: Path):
        self.dir = d


def test_body_gets_path_line_and_changes_table_once(tmp_path, monkeypatch):
    (tmp_path / "verification.md").write_text(VERIFICATION)
    monkeypatch.setattr(onesession_state, "rounds", lambda repo, sid: 1)
    body = tmp_path / "b.md"
    body.write_text("## Summary\n\n- [x] Acceptance tests were written from the approved spec before the code\n")
    res = pr_open.Result()
    for _ in range(2):
        pr_open._one_session_body(tmp_path, Spec(tmp_path), body, res)
    text = body.read_text()
    assert res.notes == []
    assert "before the code" not in text
    assert text.count("**Build path:** one-session, rounds 1 of 3 · fault check incomplete") == 1
    assert text.count("## Changed tests and checks") == 1 and "| C1 | test removed" in text


def bench(build_path=None):
    extra = {"build_path": build_path} if build_path else {}
    return {"kind": "benchmark", "outcome": "done", "platform_version": "1.0.1", "run_id": "r",
            "benchmark": {"workflow": "build", "plugins": {"commit": "a" * 40, "dirty": False},
                          "grade": {"passed": 3, "total": 3, "failing": [], "commit": "a" * 40, "error": None}, **extra}}


def test_gate_skips_one_session_records():
    def fails(rec):
        return evalgate.verdict_runs([rec], head_tree="T", tree_of=lambda c: "T", baseline_version="1.0.0",
                                     workflows=("build",))[0]
    assert fails(bench()) == [] or not any("0 of 1 graded runs" in f for f in fails(bench()))
    assert any("0 of 1 graded runs" in f for f in fails(bench("one-session")))
