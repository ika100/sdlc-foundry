"""Unit tests of the comparison filter in runs_report.parse (spec 291, AC-291.10)."""
import json

import runs_report


def _text(*objs):
    return "\n".join(json.dumps(o) for o in objs)


def test_comparison_ids_follow_the_parent_chain_and_followups():
    records = [{"run_id": "c", "kind": "comparison"}, {"run_id": "a", "parent": "c"}, {"run_id": "b", "parent": "a"},
               {"run_id": "o", "parent": "gone"}, {"run_id": "n"}]
    followups = [{"followup": "comparison-run", "run_id": "gone"}, {"followup": "x", "run_id": "n"}]
    assert runs_report.comparison_ids(records, followups) == {"c", "a", "b", "o", "gone"}


def test_parse_drops_and_keeps_on_request():
    text = _text({"run_id": "c", "kind": "comparison"}, {"run_id": "a", "parent": "c"}, {"run_id": "n", "kind": "ship"},
                 {"followup": "comparison-confirm", "run_id": "c1"}, {"followup": "deferred", "run_id": "n"},
                 {"followup": "deferred", "run_id": "a"})
    records, followups, bad = runs_report.parse([text, "not json"])
    assert [r["run_id"] for r in records] == ["n"] and [f["run_id"] for f in followups] == ["n"] and bad == 1
    records, followups, _ = runs_report.parse([text], comparisons=True)
    assert len(records) == 3 and len(followups) == 3


def test_a_cycle_in_parents_ends():
    records = [{"run_id": "c", "kind": "comparison", "parent": "a"}, {"run_id": "a", "parent": "c"}]
    assert runs_report.comparison_ids(records, []) == {"c", "a"}
