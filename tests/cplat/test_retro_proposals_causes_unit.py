"""Unit tests of failure-cause proposals (AC-287.8) on a hand-made report, without the retro world."""
from __future__ import annotations

import retro_proposals

import pytest

import retro_report

FINDING = "the grader counted the rows of the wrong table after the migration"


@pytest.fixture(autouse=True)
def no_previous_index(monkeypatch):
    monkeypatch.setattr(retro_report, "previous_index", lambda rep: {})


def report(counts: dict[str, int], findings: dict[str, list[str]] | None = None) -> dict:
    evidence = {f"failure_causes.{k}": n for k, n in counts.items() if k != "unknown" and n >= 3}
    runs = {k: [{"run_id": f"r{i}", "evidence": "e", "finding": f} for i, f in enumerate(v)] for k, v in (findings or {}).items()}
    return {"evidence": evidence, "failure_causes": {"runs": runs}}


def spec(title="Explain the count", klass="wrong-result", n=3, **over) -> dict:
    p = {"title": title, "problem": "Runs ended with a wrong result.", "priority": "P1", "spec_line": "Explain the count",
         "evidence": [{"ref": f"failure_causes.{klass}", "value": n}]}
    p.update(over)
    return p


def check(rep, specs):
    return retro_proposals.validate({"specs": specs}, rep)


def test_three_runs_are_accepted_and_shown_as_class_n_runs():
    c = check(report({"wrong-result": 3}), [spec()])
    assert c.refused == [] and len(c.specs) == 1
    assert "Evidence: wrong-result: 3 runs" in retro_proposals.render_public_section(c)


def test_two_runs_and_unknown_give_no_evidence():
    c = check(report({"wrong-result": 2, "unknown": 4}), [spec(n=2), spec("U", klass="unknown", n=4)])
    assert c.specs == [] and all(r.endswith("no evidence from this report") for r in c.refused) and len(c.refused) == 2


def test_a_quoted_finding_is_refused_even_after_case_and_spacing():
    rep = report({"wrong-result": 3}, {"wrong-result": [FINDING]})
    c = check(rep, [spec(problem=FINDING.upper().replace(" ", "   ")), spec("Own words", problem="The grader mixed up tables.")])
    assert c.refused == ['refused spec proposal 1 "Explain the count": quotes a review finding']
    assert [p["title"] for p in c.specs] == ["Own words"]


def test_the_limit_of_5_includes_failure_cause_proposals():
    c = check(report({"wrong-result": 3}), [spec(), *[spec(f"T{i}") for i in range(5)]])
    assert len(c.specs) == 5 and len(c.refused) == 1 and "over the limit of 5" in c.refused[0]
