"""Spec 297 acceptance tests: AC-297.8, an environment stop after a passed probe is recorded (`escalation_rules.refusal`, `runs.finish`) and
counted (`cplat platform runs report`: `probe_missed`)."""
import json

import pytest

import escalation_rules
import runs
from test_runs import clock, mem, one_run, store, stored  # noqa: F401  (fixtures)
from test_runs_report import put, rec, report_json

AT = "2027-01-01T08:00:00Z"
REFUSAL_REASONS = ["Permission to use Bash with command git commit has been denied", "waiting for approval to push the branch"]


def probe_esc(reason, cause="environment"):
    return {"reason": reason, "cause": cause, "probe": "passed", "probe_at": AT}


# ---------------- the rule ----------------

@pytest.mark.parametrize("reason", REFUSAL_REASONS)
def test_a_refusal_reason_is_a_refusal_ac_297_8(reason):  # AC-297.8
    assert escalation_rules.refusal(escalation_rules.resolve("environment", reason), reason) is True
    assert escalation_rules.refusal(escalation_rules.resolve(None, reason), reason) is True


@pytest.mark.parametrize("cause, reason", [("environment", "the disk is full"), ("code", "tests red"), ("decision", "left for review"),
                                           ("environment", "gh auth expired")])
def test_another_stop_is_not_a_refusal_ac_297_8(cause, reason):  # AC-297.8
    assert escalation_rules.refusal(escalation_rules.resolve(cause, reason), reason) is False


def test_a_stated_environment_denial_is_a_refusal_though_it_is_recorded_as_platform_ac_297_8():  # AC-297.8
    reason = "the allowlist denied `git commit`"
    res = escalation_rules.resolve("environment", reason)
    assert res.rule == "permission-denied"
    assert escalation_rules.refusal(res, reason) is True
    assert escalation_rules.refusal(res, None) is True                 # the rule alone decides; a non-string reason is no error


# ---------------- the record ----------------

@pytest.mark.parametrize("reason", REFUSAL_REASONS)
def test_a_refusal_escalation_keeps_probe_passed_and_its_time_ac_297_8(store, reason):  # AC-297.8
    one_run("headless", "escalated", escalation=probe_esc(reason))
    esc = stored(store)[-1]["escalation"]
    assert (esc.get("probe"), esc.get("probe_at")) == ("passed", AT)


@pytest.mark.parametrize("reason, cause", [("the disk is full", "environment"), ("tests red", "code"), ("left for review", "decision")])
def test_an_escalation_that_is_no_refusal_drops_probe_ac_297_8(store, reason, cause):  # AC-297.8
    one_run("headless", "escalated", escalation=probe_esc(REFUSAL_REASONS[1]))          # the same run shape, a refusal: kept
    one_run("headless", "escalated", escalation=probe_esc(reason, cause=cause))
    by = {r["escalation"]["reason"]: r["escalation"] for r in stored(store)}
    assert by[REFUSAL_REASONS[1]].get("probe") == "passed"
    assert "probe" not in by[reason] and "probe_at" not in by[reason]


def test_an_escalation_without_a_probe_has_no_probe_keys_ac_297_8(store):  # AC-297.8
    one_run("headless", "escalated", escalation=probe_esc(REFUSAL_REASONS[0]))
    one_run("headless", "escalated", escalation={"reason": REFUSAL_REASONS[1], "cause": "environment"})
    by = {r["escalation"]["reason"]: r["escalation"] for r in stored(store)}
    assert by[REFUSAL_REASONS[0]].get("probe") == "passed"
    assert "probe" not in by[REFUSAL_REASONS[1]] and "probe_at" not in by[REFUSAL_REASONS[1]]


# ---------------- the report ----------------

@pytest.fixture()
def filled(store):
    put(store, rec("p1", "2026-10-20T10:00:00Z", kind="headless", outcome="escalated", escalation=probe_esc(REFUSAL_REASONS[0])))
    put(store, rec("p2", "2026-10-21T10:00:00Z", kind="headless", outcome="escalated", escalation=probe_esc(REFUSAL_REASONS[1])))
    put(store, rec("n1", "2026-10-22T10:00:00Z", kind="headless", outcome="escalated",
                   escalation={"reason": REFUSAL_REASONS[1], "cause": "environment"}))                         # no probe ran or it did not pass
    put(store, rec("s1", "2026-10-22T11:00:00Z", kind="ship", outcome="escalated", escalation=probe_esc(REFUSAL_REASONS[1])))   # not a headless run
    put(store, rec("d1", "2026-10-23T10:00:00Z", kind="headless", outcome="done"))
    return store


def test_the_json_report_counts_the_stops_after_a_passed_probe_ac_297_8(filled, capsys):  # AC-297.8
    agg = report_json(capsys)
    assert agg.get("probe_missed") == 2 and isinstance(agg.get("probe_missed"), int)
    keys = list(agg)
    assert keys[keys.index("build_paths") + 1:][:1] == ["probe_missed"]


def test_the_count_is_an_integer_zero_without_any_such_stop_ac_297_8(store, capsys):  # AC-297.8
    put(store, rec("d1", "2026-10-23T10:00:00Z", kind="headless", outcome="done"))
    agg = report_json(capsys)
    assert agg.get("probe_missed") == 0 and type(agg.get("probe_missed")) is int


def test_the_text_report_prints_the_line_right_after_the_causes_ac_297_8(filled, capsys):  # AC-297.8
    assert runs.main(["report"]) == 0
    out = capsys.readouterr().out.splitlines()
    cause = next(i for i, ln in enumerate(out) if ln.startswith("Escalations per cause:"))
    assert out[cause + 1] == "environment stops after a passed probe: 2"


def test_the_json_document_stays_one_document_ac_297_8(filled, capsys):  # AC-297.8
    assert runs.main(["report", "--json"]) == 0
    assert json.loads(capsys.readouterr().out).get("probe_missed") == 2
