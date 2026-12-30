"""Unit tests for the one-session branches of `ship` (spec 292, task t8): merge refusals, land outcomes, the report line.

No git, `gh` or network: the state helpers of `onesession_state` are replaced where a branch needs a verdict.
"""
import pytest

import onesession_state
import ship
import ship_report
from core import PlatformError

ST = {"spec": "007-price-alerts", "pr": "https://github.com/acme/work/pull/1", "phase": "land", "build_path": "one-session",
      "merge": True}


@pytest.fixture(autouse=True)
def _fakes(monkeypatch, tmp_path):
    monkeypatch.setattr(ship, "_number", lambda repo, spec_id: "007")
    monkeypatch.setattr(ship, "_head7", lambda repo: "abc1234")
    saved = []
    monkeypatch.setattr(ship, "save_state", lambda repo, st: saved.append(dict(st)))
    import land_merge
    monkeypatch.setattr(land_merge, "settle", lambda *a, **kw: land_merge.Settled(status="merged"))   # the catch-up is tested in test_292_ship_runs
    return saved


def _green(repo, st, lines):
    return ship._one_session_green(repo, st, ST["pr"], lines, None, 0, 0, None)


def test_a_state_key_marks_the_run_and_a_set_merge_never_merges(tmp_path):
    assert ship.one_session(tmp_path, ST)
    assert ship._merges(tmp_path, ST) is False


def test_a_run_without_the_path_still_merges(tmp_path, monkeypatch):
    monkeypatch.setattr(onesession_state, "is_one_session", lambda repo, spec_id: False)
    st = {"spec": "007-price-alerts", "merge": True}
    assert not ship.one_session(tmp_path, st)
    assert ship._merges(tmp_path, st) is True


def test_merge_is_refused_with_the_flag_whatever_the_state(tmp_path):
    assert ship.merge_refused(tmp_path, "7", True) is True


def test_green_with_a_current_review_ends_ready_and_done(monkeypatch, tmp_path, _fakes):
    monkeypatch.setattr(onesession_state, "review_current", lambda repo, spec_id: True)
    ok, lines = _green(tmp_path, dict(ST), ["GREEN: all 3 check(s) passed"])
    assert ok is True
    assert lines[-1] == f"ready: {ST['pr']} passed CI and the review; a person merges it, then /component:ship 007 waits for dev"
    assert _fakes[-1]["phase"] == "done"


def test_green_with_a_stale_review_goes_back_to_the_build(monkeypatch, tmp_path, _fakes):
    monkeypatch.setattr(onesession_state, "review_current", lambda repo, spec_id: False)
    with pytest.raises(ship.BackToBuild) as e:
        _green(tmp_path, dict(ST), [])
    assert e.value.lines[-1] == "back to build: changed after the review (abc1234); submit again"
    assert _fakes[-1]["phase"] == "build"


def test_red_ci_with_a_round_left_goes_back_to_the_build(monkeypatch, tmp_path, _fakes):
    monkeypatch.setattr(onesession_state, "add_round", lambda repo, spec_id, cause: True)
    with pytest.raises(ship.BackToBuild) as e:
        ship._one_session_red(tmp_path, dict(ST), ST["pr"], ["red: lint"])
    assert e.value.lines[0] == "red: lint"
    assert e.value.lines[-1] == f"back to build: red CI on {ST['pr']}; fix in the building session and submit again"


def test_red_ci_after_the_last_round_escalates_with_cause_code_and_stops(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(onesession_state, "add_round", lambda repo, spec_id, cause: False)
    monkeypatch.setattr(ship, "escalate", lambda repo, reason, cause=None, **kw: calls.append((reason, cause)))
    with pytest.raises(ship.LandStopped) as e:
        ship._one_session_red(tmp_path, dict(ST), ST["pr"], [])
    assert "not ready" in e.value.reason and "stays open" in e.value.reason
    assert calls == [(e.value.reason, "code")]


@pytest.mark.parametrize("conflict", [ship.PlatformError("x")], ids=["any-error"])
def test_a_conflict_on_the_path_escalates_with_cause_decision(monkeypatch, tmp_path, conflict):
    calls = []
    monkeypatch.setattr(ship, "escalate", lambda repo, reason, cause=None, **kw: calls.append((reason, cause)))
    with pytest.raises(ship.LandStopped) as e:
        ship._one_session_conflict(tmp_path, dict(ST), conflict)
    assert e.value.reason == "conflict with main: a person resolves it (a one-session build is not re-planned)"
    assert calls == [(e.value.reason, "decision")]


def test_a_conflict_off_the_path_is_left_to_the_replan(monkeypatch, tmp_path):
    monkeypatch.setattr(onesession_state, "is_one_session", lambda repo, spec_id: False)
    ship._one_session_conflict(tmp_path, {"spec": "007-price-alerts"}, PlatformError("x"))   # raises nothing


def test_the_report_names_the_path_instead_of_the_plan():
    d = {"path": "one-session", "rounds": 1, "cap": 3, "fault_line": "fault check: 2 of 2 faults tried, 2 caught", "plan_tasks": 0,
         "criteria_total": 2, "verification": "pass", "pr": "p", "merged": False, "ci_rounds": 1, "merge_sha": None,
         "deployed": None, "deploy_lines": [], "smoke_dev": None, "promotion_staging": None, "smoke_staging": None,
         "dependency_patches": [], "human_steps": []}
    lines = ship_report.lines(d)
    assert "  path: one-session, rounds 1 of 3, fault check: 2 of 2 faults tried, 2 caught" in lines
    assert not any("plan:" in ln for ln in lines)
