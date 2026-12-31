"""Spec 292 (AC-292.12): the per-path block of `runs report`, and the path on a `runs begin` record."""
import runs_report
from test_runs_report import NOW, build, rec


def agg(records):
    return runs_report.aggregate(records, [], malformed=0, buffered=0, since_days=30, repo=None, store="s", now=NOW)


def usage(usd, complete=True):
    return {"usage": {"totals": {"cost_usd": usd, "cost_complete": complete}}}


def test_records_without_the_field_read_as_role_agents_and_other_kinds_are_left_out():
    paths = agg([rec("a", "2026-10-20T10:00:00Z", kind="build", phases=[build(600)]),
                 rec("b", "2026-10-21T10:00:00Z", kind="ship", build_path="role-agents", phases=[build(1200)]),
                 rec("c", "2026-10-21T11:00:00Z", kind="pr-wait")])["build_paths"]
    assert paths["role-agents"]["runs"] == 2 and paths["one-session"]["runs"] == 0
    assert paths["role-agents"]["minutes_median"] == 15
    assert paths["one-session"]["minutes_median"] is None and paths["one-session"]["fix_rounds_avg"] is None


def test_unknown_cost_stays_out_of_the_total_and_the_median():
    paths = agg([rec("a", "2026-10-20T10:00:00Z", kind="build", **usage(2.0)),
                 rec("b", "2026-10-21T10:00:00Z", kind="build", **usage(9.0, complete=False)),
                 rec("c", "2026-10-22T10:00:00Z", kind="build")])["build_paths"]["role-agents"]
    assert paths["runs"] == 3 and paths["cost_usd"] == 2.0 and paths["cost_median_usd"] == 2.0


def test_a_stopped_one_session_run_and_an_escalated_run_count_as_stops():
    paths = agg([rec("a", "2026-10-20T10:00:00Z", kind="build", build_path="one-session", one_session={"rounds": 3, "outcome": "stopped"}),
                 rec("b", "2026-10-21T10:00:00Z", kind="build", build_path="one-session", one_session={"rounds": 0, "outcome": "passed"}),
                 rec("c", "2026-10-22T10:00:00Z", kind="build", outcome="escalated")])["build_paths"]
    assert paths["one-session"]["stops"] == 1 and paths["one-session"]["fix_rounds_avg"] == 1.5
    assert paths["role-agents"]["stops"] == 1


def test_the_text_has_one_line_per_path():
    text = runs_report.render_text(agg([rec("a", "2026-10-20T10:00:00Z", kind="build", **usage(2.0))]))
    assert "Build paths:" in text
    assert "  role-agents: runs 1, cost USD 2 (median 2), minutes median 0, fix rounds 0 per run, stops 0" in text
    assert "  one-session: runs 0, cost USD 0 (median none)" in text
