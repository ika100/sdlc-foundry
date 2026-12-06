"""#1210: `cplat system ship wait` reports a repo the driver held for the person at once, not after the other repos finish.

Journey 33: the api repo escalated and was held at 08:26, but the wait kept answering `WAIT:` until the web repo had
shipped (08:45), so the api sat idle for 19 minutes.
"""
import json

import appship_sched
from support216 import API_LIB, Sim, app, dw, sessions, tick  # noqa: F401  (fixtures)
from test_216_wait import put_driver, result_lines

T = 60


def hold(dw, rid="shop-api", reason="git checkout denied in the worktree", cause="platform"):
    dw.edit(lambda s: s["repos"][rid].update(state="escalated", reason=reason, cause=cause))
    assert "held for you" in appship_sched.hold_repo(dw.gitops, rid)


def run_others(dw):
    dw.edit(lambda s: s["repos"]["shop-lib"].update(state="running"))


def test_a_repo_held_during_the_wait_is_reported_at_once(dw, tick, monkeypatch):
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim)
    run_others(dw)
    tick.script = [lambda: None, lambda: hold(dw)]
    r = app(dw, "wait", "--timeout", str(T))
    out = r.out.splitlines()
    assert r.rc == 1 and tick.slept < T
    (line,) = [ln for ln in out if ln.startswith("HELD:")]
    assert line.startswith("HELD: shop-api: git checkout denied in the worktree (cause platform)")
    assert not result_lines(r)                                       # no WAIT:, TIMEOUT: or ESCALATED: besides it
    assert any("shop-lib" in ln and "running" in ln for ln in out)  # the others go on
    assert out[-1].startswith("after the fix or answer: ") and "repo resume shop-api --answer" in out[-1]


def test_a_reported_hold_is_not_returned_again(dw, tick, monkeypatch):
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim)
    run_others(dw)
    hold(dw)
    first = app(dw, "wait", "--timeout", str(T))
    assert first.rc == 1 and first.out.startswith("HELD: shop-api") and tick.slept == 0
    second = app(dw, "wait", "--timeout", str(T))
    assert "HELD:" not in second.out and second.rc in (0, 2) and tick.slept >= T


def test_a_new_hold_of_the_same_repo_is_news_again(dw, tick, monkeypatch):
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim)
    run_others(dw)
    hold(dw)
    assert app(dw, "wait", "--timeout", str(T)).rc == 1
    dw.edit(lambda s: s["repos"]["shop-api"].update(state="running", held=None))
    hold(dw, reason="the second escalation", cause="decision")
    r = app(dw, "wait", "--timeout", str(T))
    assert r.rc == 1 and r.out.startswith("HELD: shop-api: the second escalation (cause decision)")


def test_an_escalated_run_is_still_reported_as_escalated(dw, tick, monkeypatch):
    """Once nothing runs, the driver escalates the run: the wait answers `ESCALATED:` as before, not `HELD:`."""
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim, alive=False)
    hold(dw)
    app(dw, "escalate", "git checkout denied in the worktree")
    r = app(dw, "wait")
    assert r.rc == 1 and r.out.startswith("ESCALATED:") and "HELD:" not in r.out


def test_the_state_records_the_reported_hold(dw, tick, monkeypatch):
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim)
    hold(dw)
    app(dw, "wait", "--timeout", str(T))
    assert json.loads(dw.state_file.read_text())["repos"]["shop-api"]["held_seen"] is True
