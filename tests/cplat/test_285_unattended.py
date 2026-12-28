"""Spec 285 acceptance tests: an unattended run whose session was refused a publish escalates (AC-285.7).

The fake `claude` of spec 131 does the unit's work; a thin wrapper around it plays the hook of a session that read a secret and
was refused: it writes `<git common dir>/cplat-taint/<session-id>.refused.json`, the file the real hook leaves (design.md, Records).
"""
import json
import stat
import sys

import pytest

import ship
from waiting import with_prelude
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)
from units131_support import SPEC_ID, World

COMMAND = "gh issue create"
REASON = f"secret read, publish refused: {COMMAND}"

WRAPPER = '''#!%(py)s
import json, os, pathlib, subprocess, sys
W = pathlib.Path(%(world)r)
unit = os.environ.get("CPLAT_UNIT", "")
if "--session-id" in sys.argv and unit == (W / "refuse-unit.txt").read_text():
    sid = sys.argv[sys.argv.index("--session-id") + 1]
    common = pathlib.Path(subprocess.check_output(["git", "rev-parse", "--git-common-dir"], text=True).strip())
    d = (common if common.is_absolute() else pathlib.Path.cwd() / common) / "cplat-taint"
    d.mkdir(parents=True, exist_ok=True)
    (d / (sid + ".json")).write_text(json.dumps({"session_id": sid, "taints": [
        {"at": "2026-12-28T10:30:05", "kind": "file read", "tool": "Read", "pattern": ".env*"}]}))
    (d / (sid + ".refused.json")).write_text(json.dumps({"session_id": sid, "at": "2026-12-28T10:31:00",
                                                         "command": %(command)r, "pattern": ".env*"}))
os.execv(%(real)r, [%(real)r] + sys.argv[1:])
'''


def refusing(w, monkeypatch, unit):
    """Every session of `unit` ends refused a publishing call, after it did its work."""
    (w.dir / "refuse-unit.txt").write_text(unit)
    wrap = w.dir / "claude-refused"
    wrap.write_text(with_prelude(WRAPPER % {"py": sys.executable, "world": str(w.dir), "command": COMMAND,
                                            "real": str(w.dir / "claude")}))
    wrap.chmod(wrap.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CPLAT_CLAUDE", str(wrap))
    return w


@pytest.fixture(autouse=True)
def one_task_per_unit(monkeypatch):
    """As in test_supervisor_131.py: one unit per task (batch units are tested in test_159_batch_units.py)."""
    monkeypatch.setenv("CPLAT_PARALLEL_TASKS", "1")


@pytest.fixture()
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch, plan=False)


def test_a_ship_whose_session_was_refused_a_publish_escalates_with_cause_decision_ac_285_7(w, monkeypatch, store, capsys):  # AC-285.7
    refusing(w, monkeypatch, "task:t2")
    assert w.run() == 1
    assert REASON in capsys.readouterr().out
    st = ship.load_state(w.repo)
    assert st["escalated"].startswith(REASON) and st["cause"] == "decision"
    rec = stored(store)[-1]
    assert rec["outcome"] == "escalated"
    assert rec["escalation"]["reason"] == REASON and rec["escalation"]["cause"] == "decision"


def test_no_further_session_starts_for_the_step_or_after_it_ac_285_7(w, monkeypatch):  # AC-285.7
    refusing(w, monkeypatch, "task:t2")
    w.run()
    units = w.units_run()
    assert units == ["plan", "red-tests", "task:t1", "task:t2"]       # the t2 session did its work: no second session, no t3
    assert units.count("task:t2") == 1


def test_the_reason_never_holds_the_arguments_of_the_refused_call_ac_285_7(w, monkeypatch, store):  # AC-285.7
    refusing(w, monkeypatch, "task:t2")
    w.run()
    assert (stored(store)[-1].get("escalation") or {}).get("reason") == REASON
    assert ship.load_state(w.repo).get("escalated") == REASON


def test_the_summary_log_names_the_escalation_ac_285_7(w, monkeypatch):  # AC-285.7
    refusing(w, monkeypatch, "task:t2")
    w.run()
    assert any(f"escalated: {REASON}" in ln for ln in w.summary())


def test_a_refusal_in_the_first_session_stops_before_any_other_ac_285_7(w, monkeypatch):  # AC-285.7
    refusing(w, monkeypatch, "plan")
    assert w.run() == 1
    assert w.units_run() == ["plan"]


def test_a_non_unit_unattended_run_escalates_the_same_way_ac_285_7(w, monkeypatch, store, capsys):  # AC-285.7
    refusing(w, monkeypatch, "")
    assert w.run(prompt="/component:fix the price is wrong") == 1
    assert len(w.sessions()) == 1
    assert REASON in capsys.readouterr().out
    rec = stored(store)[-1]
    assert rec["outcome"] == "escalated" and rec["escalation"]["reason"] == REASON and rec["escalation"]["cause"] == "decision"


def test_a_system_ship_escalates_through_its_own_state_with_cause_decision_ac_285_7(w, monkeypatch, store, capsys):  # AC-285.7
    import appship_state
    refusing(w, monkeypatch, "")
    f = appship_state.state_path(w.repo)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"spec": SPEC_ID, "phase": "publish", "max": 5, "context": None, "recorded": False,
                             "started": "2026-12-28T10:00:00", "escalated": None, "cause": None, "ships": [], "waiting": [],
                             "gitops_merged": [], "repos": {"api": {"state": "escalated", "cause": "code"}}}))
    assert w.run("--max-runs", "3", prompt="/system:ship 7") == 1
    assert len(w.sessions()) == 1                                    # no second session, no further publishing attempt
    st = appship_state.load_state(w.repo)
    assert st["escalated"] == REASON and st["cause"] == "decision"   # keep_cause: not the cause "code" of the escalated repo
    assert REASON in capsys.readouterr().out


def test_a_run_without_a_refusal_is_not_escalated_ac_285_7(w, monkeypatch):  # AC-285.7
    import taint
    refusing(w, monkeypatch, "no-such-unit")
    assert taint.refusal(w.repo, "any-session") is None
    assert w.run() == 0
    assert len(w.units_run()) == 7
