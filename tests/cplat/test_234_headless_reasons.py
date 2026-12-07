"""Spec 234 acceptance tests: why a headless run stopped (AC-234.6), reasons without noise (AC-234.7), the classified spend (AC-234.8).

Seams: `runs.finish` / `headless.main` on the spec 087 fixtures (in-memory run store, fake claude), `dispatch_units._classify`,
and `runs_report.aggregate` / `render_text` on fixture records. Contract: design.md, "Escalations of headless runs" and
"`cplat platform runs report`".
"""
import copy
import importlib
import json

import pytest

import dispatch_units as du
import feedback
import headless
import runs
import runs_report
import ship
from test_headless import fake_claude, repo as hl_repo, set_state  # noqa: F401  (fixture)
from test_runs import SECRET, clock, mem, store, stored  # noqa: F401  (fixtures)
from test_runs_report import NOW, rec
from test_runs_report_131 import ENDED, headless as headless_rec


def noise():
    return importlib.import_module("escalation_noise")


# ---------------- AC-234.7: the pure function ----------------

@pytest.mark.parametrize("reason, fallback, want", [
    ("the fix run ended without a pull request: finished", None, "the fix run ended without a pull request"),
    ("x: done: finished", None, "x"),
    ("merge failed: 'OK'.", None, "merge failed"),
    ("tests red: {\"a\": 1}", None, "tests red"),
    ("tests red: [1, 2]", None, "tests red"),
    ("finished", None, "no message"),
    ("Done.", None, "no message"),
    ("  \"quoted text\"", None, "no message"),
    ("{\"status\": \"x\"}", None, "no message"),
    ("see [1]", None, "no message"),
    ("failed: error", None, "no message"),
    ("finished", "tests red", "tests red"),
    ("finished", "stopped", "no message"),
    ("finished", "", "no message"),
    ("tests red", "other", "tests red"),
    ("a: b", None, "a: b"),
    ("the build escalated", None, "the build escalated"),
])
def test_clean_drops_noise_and_keeps_real_reasons_ac_234_7(reason, fallback, want):  # AC-234.7
    assert noise().clean(reason, fallback) == want


@pytest.mark.parametrize("word", ["done", "finished", "complete", "completed", "ok", "success", "escalated", "failed", "error",
                                  "stopped", "FINISHED", "Success!", "'done'", "(ok)"])
def test_every_noise_word_is_noise_in_full_and_as_a_tail_ac_234_7(word):  # AC-234.7
    assert noise().clean(word) == "no message"
    assert noise().clean(f"ran out of room: {word}") == "ran out of room"


def test_last_escalated_picks_the_greatest_end_time_ac_234_6():  # AC-234.6
    kids = [{"run_id": "a", "ended_at": "2026-12-06T10:00:00Z"}, {"run_id": "c", "ended_at": "2026-12-06T12:00:00Z"},
            {"run_id": "b", "ended_at": "2026-12-06T11:00:00Z"}]
    assert noise().last_escalated(kids)["run_id"] == "c"
    assert noise().last_escalated([]) is None


# ---------------- AC-234.7: recorded reasons ----------------

def test_a_recorded_reason_loses_its_trailing_status_word_ac_234_7(store, clock):  # AC-234.7
    rid = runs.start("headless", repo="acme/shop-api")
    runs.finish(rid, "escalated", escalation={"reason": "the fix run ended without a pull request: finished", "cause": "decision"})
    (r,) = stored(store)
    assert r["escalation"]["reason"] == "the fix run ended without a pull request"


def test_a_reason_that_is_noise_in_full_becomes_no_message_ac_234_7(store, clock):  # AC-234.7
    rid = runs.start("headless", repo="acme/shop-api")
    runs.finish(rid, "escalated", escalation={"reason": '{"result": "x"}', "cause": "decision"})
    (r,) = stored(store)
    assert r["escalation"]["reason"] == "no message"


def test_a_reason_that_is_noise_in_full_takes_the_childs_reason_ac_234_7(store, clock, monkeypatch):  # AC-234.7
    parent = runs.start("headless", repo="acme/shop-api")
    monkeypatch.setenv("CPLAT_RUN_PARENT", parent)
    child = runs.start("ship", repo="acme/shop-api")
    runs.finish(child, "escalated", escalation={"reason": "tests red on AC-007.1", "cause": "code"})
    monkeypatch.delenv("CPLAT_RUN_PARENT")
    runs.finish(parent, "escalated", escalation={"reason": "finished", "cause": "unknown"})
    (h,) = [r for r in stored(store) if r["kind"] == "headless"]
    assert h["escalation"]["reason"] == "tests red on AC-007.1"


def test_a_secret_in_a_reason_is_still_redacted_ac_234_7(store, clock):  # AC-234.7
    rid = runs.start("headless", repo="acme/shop-api")
    runs.finish(rid, "escalated", escalation={"reason": f"push failed with {SECRET}: finished", "cause": "environment"})
    (r,) = stored(store)
    assert "ghp_abc123" not in json.dumps(r) and "<redacted>" in r["escalation"]["reason"]
    assert not r["escalation"]["reason"].endswith("finished")


def test_a_secret_is_redacted_in_the_parents_active_record_ac_234_7(store, clock, monkeypatch):  # AC-234.7
    parent = runs.start("headless", repo="acme/shop-api")
    monkeypatch.setenv("CPLAT_RUN_PARENT", parent)
    child = runs.start("ship", repo="acme/shop-api")
    runs.finish(child, "escalated", escalation={"reason": f"push failed with {SECRET}", "cause": "environment"})
    active = json.dumps(runs._read_active(parent))
    assert "ghp_abc123" not in active and "<redacted>" in active


def test_the_dispatcher_fix_unit_reason_has_no_noise_tail_ac_234_7(monkeypatch):  # AC-234.7
    ended = {"ended_at": "2026-12-06T10:00:00", "outcome": "done", "result": "finished", "message": "finished", "stop_reason": "done"}
    monkeypatch.setattr(du.ds, "read_result", lambda wt: ended)
    monkeypatch.setattr(du, "unit_pr", lambda repo, branch: None)
    obs = du._classify(None, {"kind": "fix", "unit": "u1", "worktree": "/nowhere", "branch": "fix/x"})
    assert obs.reason == "the fix run ended without a pull request"


# ---------------- AC-234.6: the headless record takes the last escalated child ----------------

def children(monkeypatch, clock, *kids):
    """Each (end time, reason, cause) is a ship run that escalates under the headless run during its first session."""
    orig = headless.run_once

    def fake(cmd, repo, log, minutes, run_id=None, *a, **kw):
        monkeypatch.setenv("CPLAT_RUN_PARENT", run_id)
        for at, reason, cause in kids:
            clock.set(at)
            cid = runs.start("ship", repo="acme/shop-api")
            runs.finish(cid, "escalated", escalation={"reason": reason, "cause": cause})
        return orig(cmd, repo, log, minutes, run_id, *a, **kw)

    monkeypatch.setattr(headless, "run_once", fake)


def test_an_escalated_invocation_takes_the_last_escalated_childs_reason_and_cause_ac_234_6(hl_repo, tmp_path, monkeypatch, store, clock):  # AC-234.6
    ship.start(hl_repo, "7", True)
    set_state(hl_repo, phase="land", escalated="merge conflict in alerts.go")
    fake_claude(tmp_path, monkeypatch, "true")
    children(monkeypatch, clock, ("2026-10-24T08:10:00Z", "tests red on AC-007.1", "code"),
             ("2026-10-24T08:30:00Z", "the registry refuses the push", "environment"),
             ("2026-10-24T08:20:00Z", "an earlier stop", "decision"))
    headless.main(["/svc:ship 7", "--repo", str(hl_repo)])
    (h,) = [r for r in stored(store) if r["kind"] == "headless"]
    kids = {r["escalation"]["reason"]: r for r in stored(store) if r["kind"] == "ship"}
    assert h["outcome"] == "escalated" and h["escalation"], h
    assert h["escalation"]["reason"] == "the registry refuses the push" and h["escalation"]["cause"] == "environment"
    assert h["escalation"]["run"] == kids["the registry refuses the push"]["run_id"]


def test_an_escalated_invocation_without_an_escalated_child_has_cause_unknown_ac_234_6(hl_repo, tmp_path, monkeypatch, store):  # AC-234.6
    ship.start(hl_repo, "7", True)
    set_state(hl_repo, phase="land", escalated="merge conflict in alerts.go")
    fake_claude(tmp_path, monkeypatch, "true")
    headless.main(["/svc:ship 7", "--repo", str(hl_repo)])
    (h,) = [r for r in stored(store) if r["kind"] == "headless"]
    assert h["outcome"] == "escalated" and h["escalation"], h
    assert h["escalation"]["cause"] == "unknown"
    assert h["escalation"]["reason"] == "needs you: 007-price-alerts escalated in phase land: merge conflict in alerts.go", h["escalation"]   # the headless stop reason


# ---------------- AC-234.6, AC-234.7, AC-234.8: the report ----------------

def share(agg):
    return agg.get("classified_spend_share", "key missing")


def agg_of(records):
    return runs_report.aggregate(records, [], malformed=0, buffered=0, since_days=30, repo=None, store="acme/runs", now=NOW)


def old_headless(rid, cost, ships=(), **kw):
    r = headless_rec(rid, "escalated", cost, **kw)
    r["escalation"] = None
    r["ships"] = list(ships)
    return r


def child_ship(rid, reason, cause, ended, parent=None):
    r = rec(rid, ended, kind="ship", outcome="escalated",
            escalation={"reason": reason, "cause": cause, "cause_source": "given"})
    if parent:
        r["parent"] = parent
    return r


def test_the_share_counts_old_empty_escalations_through_their_children_ac_234_8(capsys):  # AC-234.6, AC-234.8
    records = [
        old_headless("h1", 6.0, ships=["c1"]),
        child_ship("c1", "tests red on AC-007.1", "code", "2026-10-23T09:00:00Z"),
        old_headless("h2", 4.0),                                                                  # no child: unknown
        headless_rec("h3", "escalated", 10.0, reason="needs a decision on rate limits"),        # stored cause: decision
        headless_rec("h4", "escalated", 5.0, reason="who knows", complete=False),               # cost not known: left out
        headless_rec("h5", "done", 7.0),                                                          # not escalated
    ]
    agg = agg_of(records)
    assert share(agg) == pytest.approx(0.8, abs=0.001)
    text = runs_report.render_text(agg)
    assert "classified escalated headless spend: 80.0 %" in text.splitlines()
    assert text.index("Unclassified escalations:") < text.index("classified escalated headless spend:")


def test_the_last_child_by_end_time_decides_the_cause_ac_234_6(capsys):  # AC-234.6
    records = [
        old_headless("h1", 5.0, ships=["early", "late"]),
        child_ship("early", "tests red on AC-007.1", "code", "2026-10-23T09:00:00Z"),
        child_ship("late", "who knows what", "unknown", "2026-10-23T11:00:00Z"),
    ]
    assert share(agg_of(records)) == 0.0


def test_children_named_by_parent_are_found_too_ac_234_6():  # AC-234.6
    records = [old_headless("h1", 5.0), child_ship("c1", "tests red on AC-007.1", "code", "2026-10-23T09:00:00Z", parent="h1")]
    assert share(agg_of(records)) == 1.0


def test_an_empty_reason_counts_as_empty_ac_234_6():  # AC-234.6
    r = old_headless("h1", 5.0, ships=["c1"])
    r["escalation"] = {"reason": "", "cause": "unknown"}
    records = [r, child_ship("c1", "tests red on AC-007.1", "code", "2026-10-23T09:00:00Z")]
    assert share(agg_of(records)) == 1.0


def test_the_report_leaves_stored_records_unchanged_ac_234_6():  # AC-234.6
    records = [old_headless("h1", 6.0, ships=["c1"]), child_ship("c1", "tests red on AC-007.1", "code", "2026-10-23T09:00:00Z")]
    before = copy.deepcopy(records)
    assert share(agg_of(records)) == 1.0                                  # the child fills the empty escalation in memory
    assert records == before


def test_the_filled_cause_feeds_the_cause_table_ac_234_6():  # AC-234.6
    records = [old_headless("h1", 6.0, ships=["c1"]), child_ship("c1", "tests red on AC-007.1", "code", "2026-10-23T09:00:00Z")]
    assert agg_of(records)["causes"].get("code") == 2                    # the child and the headless record that it ended


def test_no_escalated_headless_cost_is_null_and_none_ac_234_8():  # AC-234.8
    agg = agg_of([headless_rec("h1", "done", 3.0), headless_rec("h2", "escalated", 2.0, reason="x", complete=False)])
    assert share(agg) is None
    assert "classified escalated headless spend: none" in runs_report.render_text(agg).splitlines()


def test_the_json_report_carries_the_share_ac_234_8(store, capsys):  # AC-234.8
    from test_runs_report import put
    put(store, headless_rec("h1", "escalated", 3.0, reason="needs a decision"))
    assert runs.main(["report", "--json", "--since", "7"]) == 0
    assert share(json.loads(capsys.readouterr().out)) == 1.0


def test_top_reasons_count_without_noise_ac_234_7():  # AC-234.7
    records = [
        rec("a", ENDED, outcome="escalated", escalation={"reason": "the fix run ended without a pull request: finished", "cause": "decision"}),
        rec("b", ENDED, outcome="escalated", escalation={"reason": "the fix run ended without a pull request: done", "cause": "decision"}),
        rec("c", ENDED, outcome="escalated", escalation={"reason": "failed", "cause": "decision"}),
    ]
    top = {e["reason"]: e["count"] for e in agg_of(records)["escalations"]}
    assert top == {"the fix run ended without a pull request": 2, "no message": 1}


def test_a_reason_that_is_noise_in_full_counts_as_its_childs_reason_ac_234_7():  # AC-234.7
    h = old_headless("h1", 3.0, ships=["c1"])
    h["escalation"] = {"reason": "finished", "cause": "decision", "cause_source": "given"}
    records = [h, child_ship("c1", "tests red on AC-007.1", "code", "2026-10-23T09:00:00Z")]
    top = {e["reason"]: e["count"] for e in agg_of(records)["escalations"]}
    assert top == {"tests red on AC-007.1": 2}                           # the child's own record and the headless record


def test_a_redacted_reason_stays_redacted_in_the_report_ac_234_7():  # AC-234.7
    records = [rec("a", ENDED, outcome="escalated", escalation={"reason": f"push failed {feedback.redact(SECRET)}: done", "cause": "environment"})]
    (e,) = agg_of(records)["escalations"]
    assert "ghp_abc123" not in e["reason"] and not e["reason"].endswith("done")
