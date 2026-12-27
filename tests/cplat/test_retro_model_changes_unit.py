"""Unit tests of the retro `model_changes` section (spec 281, AC-281.6): a week with a change, one without, a family first seen."""
import retro_report
from retro_world import build
from support281 import NEW, OLD, ids
from test_runs_report import rec


def used(run_id, ended, model_ids):
    return rec(run_id, ended, usage={"totals": {}, "model_ids": model_ids})


def test_a_change_is_in_the_report_and_both_renderings():
    rep = build([used("old", "2026-10-14T10:00:00Z", ids(OLD)), used("new", "2026-10-21T10:00:00Z", ids(NEW))])
    assert rep["model_changes"] == [{"family": "sonnet", "old": OLD, "new": NEW, "date": "2026-10-21", "run_id": "new"}]
    line = f"- model change sonnet: {OLD} -> {NEW} on 2026-10-21 (run new)"
    assert line in retro_report.render_text(rep) and line in retro_report.render_public(rep, "")


def test_a_week_without_a_change_renders_none():
    rep = build([used("a", "2026-10-14T10:00:00Z", ids(OLD)), used("b", "2026-10-21T10:00:00Z", ids(OLD))])
    assert rep["model_changes"] == []
    assert retro_report.render_text(rep).split("## Model changes")[1].strip().splitlines()[0] == "none"


def test_a_family_first_seen_in_the_week_is_no_event():
    rep = build([used("new", "2026-10-21T10:00:00Z", ids(NEW))])
    assert rep["model_changes"] == []


def test_a_report_from_before_the_key_skips_the_section():
    rep = build([])
    del rep["model_changes"]
    assert "## Model changes" not in retro_report.render_text(rep)
