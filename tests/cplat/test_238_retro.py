"""Spec 238: the weekly retro has a flaky-tests section (AC-238.7) and the runs report states the figures AC-238.8 compares with the
baseline (share of pr waits that ended neither green nor merged, p90 of successful waits).

The retro week is 2026-W43 (Monday 2026-10-19 to Sunday 2026-10-25), the week before is 2026-W42. No test reaches GitHub: `fetch` is checked
with a fake `retro_github.gh`, the rest with data.
"""
import datetime as dt
import json
import re

import pytest

import cplat
import runs_report
from retro_world import WEEK, Lazy, tracker  # noqa: F401  (fixture of `world`)
from support238 import sig
from test_retro_cli import world  # noqa: F401  (fixture)
from test_runs import clock, mem, store  # noqa: F401  (fixtures of `world`)
from test_runs_report import NOW, put, rec, report_json

retro_flaky = Lazy("retro_flaky")
PREV = "2026-W42"
REPO = "ika100/sdlc-foundry"
T1, T2, T3, T4, T5, T6, T7, T8, T9 = (f"tests/cplat/test_x.py::test_t{n}" for n in range(1, 10))


def ci_run(run_id, created, *reruns):
    return {"run_id": run_id, "created_at": created,
            "data": {"schema": 1, "sha": "a" * 40, "run_id": run_id, "event": "push",
                     "reruns": [{"id": i, "shard": 2, "result": r} for i, r in reruns]}}


def issue_row(number, test_id, created, closed=None, *, state=None, body=None):
    return {"number": number, "state": state or ("open" if closed is None else "closed"), "created_at": created, "closed_at": closed,
            "body": body if body is not None else f"## Test\n\nSignature: {sig(test_id)}"}


def data():
    """W43: 9 rerun tests (6 flaky: T1 x3, T2, T4, T5; 3 failed). W42: 4 rerun tests (3 flaky, 1 failed)."""
    runs = [
        ci_run("1", "2026-10-20T08:00:00Z", (T1, "flaky"), (T2, "flaky"), (T3, "failed")),
        ci_run("2", "2026-10-22T08:00:00Z", (T1, "flaky"), (T4, "flaky"), (T5, "flaky"), (T6, "failed")),
        ci_run("3", "2026-10-24T23:59:59Z", (T1, "flaky"), (T7, "failed")),
        ci_run("4", "2026-10-14T08:00:00Z", (T1, "flaky"), (T8, "flaky"), (T9, "flaky"), (T2, "failed")),
        ci_run("5", "2026-10-26T00:00:00Z", (T1, "flaky")),                       # W44: not in the window
    ]
    issues = [
        issue_row(1240, T1, "2026-10-10T08:00:00Z"),                              # open all along
        issue_row(1250, T1, "2026-10-27T08:00:00Z"),                              # a second open issue for T1, after W43: the lowest number wins
        issue_row(1241, T2, "2026-10-20T08:00:00Z"),                              # opened in W43, open at its end
        issue_row(1230, T5, "2026-10-20T09:00:00Z", "2026-10-23T08:00:00Z"),      # opened and closed in W43: not open at its end
        issue_row(1301, T9, "2026-10-01T08:00:00Z", "2026-10-18T08:00:00Z"),      # closed before W42 ended
        issue_row(1400, T4, "2026-10-20T08:00:00Z", body="no signature line"),    # no flaky signature: not counted
    ]
    return {"runs": runs, "ci_runs": {WEEK: 140, PREV: 120}, "issues": issues}


# ---------------------------------------------------------------- section (AC-238.7)

def test_the_section_counts_rerun_flaky_and_failed_tests_per_week_ac_238_7():  # AC-238.7
    sec = retro_flaky.section(WEEK, data())
    assert sec["unavailable"] is None
    w43, w42 = sec["weeks"]
    assert (w43["week"], w42["week"]) == (WEEK, PREV)
    assert (w43["ci_runs"], w43["rerun"], w43["flaky"], w43["failed"]) == (140, 9, 6, 3)
    assert (w42["ci_runs"], w42["rerun"], w42["flaky"], w42["failed"]) == (120, 4, 3, 1)
    assert w43["flaky_share"] == pytest.approx(6 / 9, abs=0.001) and w42["flaky_share"] == pytest.approx(0.75)


def test_the_flaky_share_is_null_when_nothing_was_rerun_ac_238_7():  # AC-238.7
    d = data()
    d["runs"] = [r for r in d["runs"] if r["run_id"] != "4"]
    d["runs"].append(ci_run("6", "2026-10-14T09:00:00Z"))                        # a week with ci runs but nothing rerun
    sec = retro_flaky.section(WEEK, d)
    w42 = sec["weeks"][1]
    assert (w42["ci_runs"], w42["rerun"], w42["flaky"], w42["failed"], w42["flaky_share"]) == (120, 0, 0, 0, None)


def test_the_quarantined_count_is_the_flaky_issues_open_at_the_week_end_ac_238_7():  # AC-238.7
    w43, w42 = retro_flaky.section(WEEK, data())["weeks"]
    assert w43["quarantined_end"] == 2          # 1240 and 1241 (1250 opened later; 1230 closed in the week; 1400 has no signature)
    assert w42["quarantined_end"] == 1          # 1240 (1241 opened later; 1301 closed before the week ended)


def test_a_week_without_ci_runs_has_no_figures_ac_238_7():  # AC-238.7
    d = data()
    d["ci_runs"] = {WEEK: 140, PREV: 0}
    sec = retro_flaky.section(WEEK, d)
    assert sec["weeks"][1] == {"week": PREV, "ci_runs": 0}


def test_the_top_five_flaky_tests_have_counts_previous_counts_and_issue_numbers_ac_238_7():  # AC-238.7
    top = retro_flaky.section(WEEK, data())["top"]
    assert top[0] == {"id": T1, "flaky": 3, "previous": 1, "issue": 1240}
    assert [t["id"] for t in top] == [T1, T2, T4, T5]                            # 4 flaky ids in W43; ties ordered by id
    assert [t["flaky"] for t in top] == [3, 1, 1, 1] and [t["previous"] for t in top] == [1, 0, 0, 0]


def test_top_ties_are_ordered_by_id_and_the_list_has_at_most_five_ac_238_7():  # AC-238.7
    runs = [ci_run("1", "2026-10-20T08:00:00Z", *[(f"t::n{k}", "flaky") for k in range(8)], ("t::n7", "flaky"))]
    sec = retro_flaky.section(WEEK, {"runs": runs, "ci_runs": {WEEK: 1, PREV: 0}, "issues": []})
    assert [t["id"] for t in sec["top"]] == ["t::n7", "t::n0", "t::n1", "t::n2", "t::n3"]
    assert sec["top"][0]["flaky"] == 2 and sec["top"][1]["issue"] is None and sec["top"][1]["previous"] == 0


def test_the_issue_of_a_top_test_is_the_lowest_open_one_else_the_newest_closed_ac_238_7():  # AC-238.7
    by_id = {t["id"]: t for t in retro_flaky.section(WEEK, data())["top"]}
    assert by_id[T1]["issue"] == 1240                      # two open issues: the lowest number
    assert by_id[T2]["issue"] == 1241
    assert by_id[T5]["issue"] == 1230                      # only a closed one
    assert by_id[T4]["issue"] is None                      # its only issue has no signature line


def test_the_rendered_section_shows_each_figure_with_the_previous_week_ac_238_7():  # AC-238.7
    text = retro_flaky.render(retro_flaky.section(WEEK, data()))
    lines = text.splitlines()
    assert lines[0] == "## Flaky tests"
    for want in ("rerun tests: 9 (previous 4)", "flaky: 6 (3)", "failed: 3 (1)", "flaky share: 66.7 % (75.0 %)", "quarantined at week end: 2 (1)"):
        assert want in lines, (want, text)
    assert "Most often flaky:" in lines
    assert f"  1. {T1}: 3 (previous 1), #1240" in lines
    assert f"  2. {T2}: 1 (previous 0), #1241" in lines
    assert any(re.fullmatch(rf"  3\. {re.escape(T4)}: 1 \(previous 0\)(, #\d+)?", ln) for ln in lines)


def test_a_week_without_ci_data_says_so_in_place_of_its_figures_ac_238_7():  # AC-238.7
    d = {"runs": [], "ci_runs": {WEEK: 0, PREV: 0}, "issues": []}
    text = retro_flaky.render(retro_flaky.section(WEEK, d))
    assert text.splitlines()[0] == "## Flaky tests" and "no data for this week" in text
    assert "rerun tests:" not in text


def test_unavailable_data_renders_the_reason_ac_238_7():  # AC-238.7
    sec = retro_flaky.unavailable("artifact download refused")
    assert sec["unavailable"] == "artifact download refused" and sec["weeks"] == [] and sec["top"] == []
    assert retro_flaky.render(sec).splitlines()[:2] == ["## Flaky tests", "not available: artifact download refused"]


# ---------------------------------------------------------------- fetch (AC-238.7)

def fake_gh(monkeypatch, *, artifacts, runs_per_week, issues, fail=None):
    import retro_github
    calls = []

    def gh(args, *, input=None, timeout=30.0):
        calls.append(list(args))
        text = " ".join(args)
        if fail:
            return 1, "", fail
        if args[0] == "run":
            from pathlib import Path
            run_id = args[2]
            target = Path(args[args.index("-D") + 1])
            target.mkdir(parents=True, exist_ok=True)
            (target / "reruns.json").write_text(json.dumps(ci_run(run_id, "x", ("t::a", "flaky"))["data"]))
            return 0, "", ""
        if "cplat-ci-reruns" in text:
            return 0, json.dumps({"total_count": len(artifacts), "artifacts": artifacts}), ""
        if "workflows/ci.yml/runs" in text:
            created = re.search(r"created=(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})", text)
            monday = created.group(1)
            return 0, json.dumps({"total_count": runs_per_week.get(monday, 0), "workflow_runs": []}), ""
        if "labels=flaky" in text and "state=all" in text:
            return 0, json.dumps(issues), ""
        return 1, "", "unexpected call: " + text

    monkeypatch.setattr(retro_github, "gh", gh)
    return calls


def test_fetch_reads_the_reruns_the_ci_runs_per_week_and_the_flaky_issues_ac_238_7(monkeypatch):  # AC-238.7
    arts = [{"id": 1, "name": "cplat-ci-reruns", "expired": False, "created_at": "2026-10-20T08:00:00Z", "workflow_run": {"id": 11, "head_branch": "main"}},
            {"id": 2, "name": "cplat-ci-reruns", "expired": True, "created_at": "2026-10-21T08:00:00Z", "workflow_run": {"id": 12, "head_branch": "main"}},
            {"id": 3, "name": "cplat-ci-reruns", "expired": False, "created_at": "2026-10-09T08:00:00Z", "workflow_run": {"id": 13, "head_branch": "main"}}]
    rows = [{"number": 1240, "state": "open", "created_at": "2026-10-10T08:00:00Z", "closed_at": None, "body": f"Signature: {sig(T1)}", "title": "x"}]
    calls = fake_gh(monkeypatch, artifacts=arts, runs_per_week={"2026-10-19": 140, "2026-10-12": 120}, issues=rows)
    got = retro_flaky.fetch(REPO, dt.date(2026, 10, 12))
    assert [r["run_id"] for r in got["runs"]] == ["11"]                            # not expired, since the date
    assert got["runs"][0]["created_at"] == "2026-10-20T08:00:00Z" and got["runs"][0]["data"]["reruns"][0]["id"] == "t::a"
    assert got["ci_runs"]["2026-W43"] == 140 and got["ci_runs"]["2026-W42"] == 120
    assert [i["number"] for i in got["issues"]] == [1240] and got["issues"][0]["closed_at"] is None
    flat = [" ".join(c) for c in calls]
    assert any("created=2026-10-19..2026-10-25" in c for c in flat) and any("created=2026-10-12..2026-10-18" in c for c in flat)
    assert all("-R" in c and REPO in c for c in calls if c[:2] == ["run", "download"])


def test_fetch_raises_with_the_reason_when_github_fails_ac_238_7(monkeypatch):  # AC-238.7
    fake_gh(monkeypatch, artifacts=[], runs_per_week={}, issues=[], fail="HTTP 403: rate limited")
    with pytest.raises(retro_flaky.FlakyError, match="rate limited"):
        retro_flaky.fetch(REPO, dt.date(2026, 10, 12))


# ---------------------------------------------------------------- the retro report (AC-238.7)

def retro_json(capsys, *argv):
    assert cplat.main(["platform", "retro", *argv]) == 0
    return capsys.readouterr().out


def test_the_retro_report_holds_the_flaky_section_and_fetches_from_the_previous_monday_ac_238_7(world, monkeypatch, capsys):  # AC-238.7
    seen = []
    import retro_flaky as real
    monkeypatch.setattr(real, "fetch", lambda repo, since: seen.append((repo, since)) or data())
    report = json.loads(retro_json(capsys, "--json"))
    assert seen and seen[0][1] == dt.date(2026, 10, 12), seen
    assert report["flaky"]["weeks"][0]["week"] == WEEK and report["flaky"]["weeks"][0]["flaky"] == 6
    text = retro_json(capsys)
    assert "## Flaky tests" in text and "rerun tests: 9 (previous 4)" in text
    assert text.index("## Test suite time") < text.index("## Flaky tests")


@pytest.mark.parametrize("exc", ["flaky", "other"])
def test_a_failing_fetch_gives_not_available_and_does_not_fail_the_retro_ac_238_7(world, monkeypatch, capsys, exc):  # AC-238.7
    import retro_flaky as real

    def boom(repo, since):
        raise real.FlakyError("rate limited") if exc == "flaky" else RuntimeError("rate limited")

    monkeypatch.setattr(real, "fetch", boom)
    report = json.loads(retro_json(capsys, "--json"))
    assert "rate limited" in report["flaky"]["unavailable"]
    assert "not available: " in retro_json(capsys)


# ---------------------------------------------------------------- AC-238.8: the runs report

def pw(run_id, result, minutes=None, *, ended="2026-10-22T10:00:00Z"):
    import datetime as d
    end = d.datetime.strptime(ended, "%Y-%m-%dT%H:%M:%SZ")
    started = (end - d.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ") if minutes is not None else "2026-10-01T00:00:00Z"
    return rec(run_id, ended, kind="pr-wait", outcome="done" if result in ("green", "merged") else "failed",
               started_at=started, pr_wait={"result": result})


def test_the_outcome_share_counts_waits_that_ended_neither_green_nor_merged_ac_238_8():  # AC-238.8
    kept = [pw("g1", "green", 10), pw("g2", "green", 20), pw("m1", "merged", 30), pw("r1", "red", 5), pw("r2", "red", 5),
            pw("t1", "timeout", 90), pw("e1", "error", 1), pw("f1", "merge-failed", 3), pw("c1", "closed", 4), pw("n1", "no-checks", 1)]
    out = runs_report.aggregate_pr_wait_outcome(kept)
    assert out["waits"] == 10 and out["unsettled_share"] == pytest.approx(0.7)


def test_the_p90_is_nearest_rank_over_green_and_merged_waits_in_minutes_ac_238_8():  # AC-238.8
    kept = [pw(f"g{k}", "green" if k % 2 else "merged", float(k)) for k in range(1, 11)] + [pw("r1", "red", 500)]
    out = runs_report.aggregate_pr_wait_outcome(kept)
    assert out["waits"] == 11 and out["success_p90_min"] == pytest.approx(9.0)      # nearest rank 9 of 10
    assert out["unsettled_share"] == pytest.approx(1 / 11)


def test_other_kinds_and_records_without_a_result_are_not_waits_ac_238_8():  # AC-238.8
    kept = [pw("g1", "green", 10), rec("s1", "2026-10-22T10:00:00Z", kind="ship", outcome="failed", pr_wait={"result": "red"}),
            rec("u1", "2026-10-22T10:00:00Z", kind="pr-wait", outcome="failed")]
    out = runs_report.aggregate_pr_wait_outcome(kept)
    assert out["waits"] == 1 and out["unsettled_share"] == 0.0 and out["success_p90_min"] == pytest.approx(10.0)


def test_without_waits_the_figures_are_null_ac_238_8():  # AC-238.8
    assert runs_report.aggregate_pr_wait_outcome([]) == {"waits": 0, "unsettled_share": None, "success_p90_min": None}
    only_red = runs_report.aggregate_pr_wait_outcome([pw("r1", "red", 5)])
    assert only_red["unsettled_share"] == 1.0 and only_red["success_p90_min"] is None


@pytest.fixture()
def filled(store):
    for r in [pw("g1", "green", 10), pw("g2", "merged", 20), pw("r1", "red", 5), pw("t1", "timeout", 60)]:
        put(store, r)
    return store


def test_the_report_json_has_the_pr_wait_outcome_block_ac_238_8(filled, capsys):  # AC-238.8
    data_ = report_json(capsys)
    assert "pr_wait_outcome" in data_
    assert data_["pr_wait_outcome"] == {"waits": 4, "unsettled_share": 0.5, "success_p90_min": 20.0}
    assert "pr_wait" in data_ and "results" in data_["pr_wait"]                 # the existing block is unchanged


def test_the_report_text_has_the_outcome_line_after_the_pr_wait_results_ac_238_8(filled, capsys):  # AC-238.8
    import runs
    assert runs.main(["report"]) == 0
    lines = capsys.readouterr().out.splitlines()
    k = next(i for i, ln in enumerate(lines) if ln.startswith("pr-wait results:"))
    assert lines[k + 1] == "pr-wait outcome: 50.0 % neither green nor merged (n=4), p90 of green or merged waits 20.0 min"


def test_the_report_text_says_none_without_waits_ac_238_8(store, capsys):  # AC-238.8
    import runs
    assert runs.main(["report"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "pr-wait outcome: none" in lines


def test_the_aggregate_carries_the_block_for_any_window_ac_238_8():  # AC-238.8
    agg = runs_report.aggregate([pw("g1", "green", 10)], [], malformed=0, buffered=0, since_days=14, repo=None, store="acme/runs", now=NOW)
    assert "pr_wait_outcome" in agg
    assert agg["pr_wait_outcome"]["waits"] == 1 and agg["pr_wait_outcome"]["success_p90_min"] == pytest.approx(10.0)
