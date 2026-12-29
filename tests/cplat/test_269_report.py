"""Spec 269 acceptance tests: `cplat platform runs report` and the weekly retro count spec corrections by kind (AC-269.10).

Seams: `runs_report.aggregate` / `runs_report.render_text` on run records as the run store holds them (`spec_corrections` items,
`paths_renamed_on_main` items, `spec-correction` follow-up lines) and `retro_report.build` / `retro_report.render_text` for one
week. Contract: design.md, section Report and retro.
"""
import retro_report
import runs_report
from retro_world import RID, WEEK, build as retro_build, records as retro_records
from test_239_report import ENDED, OLD_ENDED, agg
from test_runs_report import rec

LINE = "spec corrections: 4 (design 1, existing 1, main moved 1; approved 1, rejected 1, pending 2; paths renamed on main 2)"
ZERO = "spec corrections: 0 (design 0, existing 0, main moved 0; approved 0, rejected 0, pending 0; paths renamed on main 0)"
COUNTS = {"total": 4, "design": 1, "existing": 1, "main_moved": 1, "follows": 1, "approved": 1, "rejected": 1, "pending": 2,
          "paths_renamed_on_main": 2}


def item(cid, kind, status="pending", file="tests/test_a.py"):
    return {"id": cid, "file": file, "kind": kind, "old": ["assert 1"], "new": ["assert 2"], "reason": "r", "follows": None,
            "finding": "AC-1.1: wrong", "task": "t2", "status": status, "at": "2026-10-22T09:00:00Z"}


def renamed(file, old="templates/a", new="templates/b"):
    return {"file": file, "old": old, "new": new}


def follow(run_id, cid, status, at):
    return {"schema": 1, "followup": "spec-correction", "signature": f"correction:{cid}", "run_id": run_id, "at": at, "id": cid,
            "status": status, "reason": "r"}


def dataset():
    records = [
        rec("a1", ENDED, spec_corrections=[item("C1", "design"), item("C2", "existing")],
            paths_renamed_on_main=[renamed("tests/test_a.py"), renamed("tests/test_a.py")]),            # a duplicate counts once
        rec("b1", ENDED, spec_corrections=[item("C1", "main-moved"), item("C2", "follows", file="docs/specs/113-x/spec.md")],
            paths_renamed_on_main=[renamed("tests/test_b.py", "x/old", "x/new")]),
        rec("old", OLD_ENDED, spec_corrections=[item("C1", "design")], paths_renamed_on_main=[renamed("tests/test_old.py")]),
        rec("none", ENDED),
    ]
    followups = [follow("a1", "C1", "approved", "2026-10-22T11:00:00Z"),
                 follow("a1", "C2", "approved", "2026-10-22T11:00:00Z"), follow("a1", "C2", "rejected", "2026-10-22T12:00:00Z")]
    return records, followups


def test_the_counts_follow_the_newest_status_kind_and_window_ac_269_10():  # AC-269.10
    assert agg(*dataset()).get("spec_corrections") == COUNTS


def test_the_text_line_has_the_counts_ac_269_10():  # AC-269.10
    assert LINE in runs_report.render_text(agg(*dataset())).splitlines()


def test_without_corrections_the_counts_are_zero_ac_269_10():  # AC-269.10
    out = agg([rec("r1", ENDED)])
    assert out.get("spec_corrections") == dict.fromkeys(COUNTS, 0)
    assert ZERO in runs_report.render_text(out).splitlines()


def test_the_key_follows_the_deferred_approvals_ac_269_10():  # AC-269.10
    keys = list(agg(*dataset()))
    assert "spec_corrections" in keys
    assert keys[keys.index("deferred_test_approvals") + 1] == "spec_corrections"
    assert "validation" not in keys or keys.index("validation") > keys.index("spec_corrections")


def test_the_corrections_line_is_one_function_of_the_counts_ac_269_10():  # AC-269.10
    assert runs_report.corrections_line(COUNTS) == LINE


def week_records():
    recs = retro_records()
    for r in recs:
        if r["run_id"] == RID("c1"):
            r["spec_corrections"] = [item("C1", "design", "approved"), item("C2", "existing"), item("C3", "main-moved")]
            r["paths_renamed_on_main"] = [renamed("tests/test_a.py")]
        if r["run_id"] == RID("p1"):                                         # the week before: not counted
            r["spec_corrections"] = [item("C1", "design")]
    return recs


def test_the_weekly_retro_counts_its_own_week_ac_269_10():  # AC-269.10
    report = retro_build(week_records(), week=WEEK)
    assert report.get("spec_corrections") == {"total": 3, "design": 1, "existing": 1, "main_moved": 1, "follows": 0, "approved": 1,
                                          "rejected": 0, "pending": 2, "paths_renamed_on_main": 1}


def test_the_weekly_retro_text_shows_the_same_line_ac_269_10():  # AC-269.10
    report = retro_build(week_records(), week=WEEK)
    line = ("spec corrections: 3 (design 1, existing 1, main moved 1; approved 1, rejected 0, pending 2; paths renamed on main 1)")
    assert line in retro_report.render_text(report).splitlines()
