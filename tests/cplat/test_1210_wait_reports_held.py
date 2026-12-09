"""#1210: `cplat system ship wait` reports a repo the driver held for the person at once, not after the other repos finish.

Journey 33: the api repo escalated and was held at 08:26, but the wait kept answering `WAIT:` until the web repo had
shipped (08:45), so the api sat idle for 19 minutes.
"""
import json
import shlex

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
    assert out[-1].startswith("resume: cplat system ship repo resume shop-api --answer ")
    assert any(ln.startswith("ask: shop-api: ") for ln in out)      # no question: the reason is what to ask about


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
    """A run escalated for another reason (here a stuck driver, `--cause environment`) answers `ESCALATED:`, not `HELD:`."""
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim, alive=False)
    hold(dw)
    app(dw, "escalate", "TIMEOUT: no driver step", "--cause", "environment")
    r = app(dw, "wait")
    assert r.rc == 1 and r.out.startswith("ESCALATED:") and "HELD:" not in r.out


def test_a_run_stopped_on_an_unreported_hold_reports_the_hold(dw, tick, monkeypatch):
    """#1372: the driver escalates the run right after `repo hold` when nothing else can go on; the wait still answers `HELD:`
    with a `resume:` that works, and once the hold is reported, `ESCALATED:` names that resume as well."""
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim, alive=False)
    hold(dw)
    app(dw, "escalate", "git checkout denied in the worktree")
    r = app(dw, "wait")
    assert r.rc == 1 and r.out.startswith("HELD: shop-api: ") and "nothing else can go on until you answer" in r.out
    again = app(dw, "wait")
    assert again.rc == 1 and again.out.startswith("ESCALATED:")
    assert "or: cplat system ship repo resume shop-api --answer " in again.out


def test_the_state_records_the_reported_hold(dw, tick, monkeypatch):
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim)
    hold(dw)
    app(dw, "wait", "--timeout", str(T))
    assert json.loads(dw.state_file.read_text())["repos"]["shop-api"]["held_seen"] is True


def test_a_held_question_carries_its_suggestion_and_the_prefilled_resume(dw, tick, monkeypatch):
    """Journey 39: the web repo sat held 28 min because the coordinator waited on; the block now says what to ask and
    the exact resume command with the suggested answer, so it asks at once."""
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim)
    run_others(dw)
    dw.edit(lambda s: s["repos"]["shop-api"].update(
        questions=[{"text": "Ship the new layout?", "suggested": "Approve and resume"}]))
    hold(dw, reason="the layout needs your OK", cause="code")
    r = app(dw, "wait", "--timeout", str(T))
    out = r.out.splitlines()
    assert r.rc == 1 and tick.slept == 0
    asks = [ln for ln in out if ln.startswith("ask: ")]
    assert len(asks) == 1 and "Ship the new layout?" in asks[0] and "Approve and resume" in asks[0]
    resume = out[-1].removeprefix("resume: ")
    argv = shlex.split(resume)
    assert argv[:6] == ["cplat", "system", "ship", "repo", "resume", "shop-api"]
    assert argv[6] == "--answer" and "Approve and resume" in argv[7]


def test_a_question_without_suggestion_leaves_the_answer_to_fill(dw, tick, monkeypatch):
    sim = Sim(dw, monkeypatch)
    put_driver(dw, sim)
    run_others(dw)
    dw.edit(lambda s: s["repos"]["shop-api"].update(questions=[{"text": "Which port?", "suggested": None}]))
    hold(dw, reason="needs a port", cause="decision")
    out = app(dw, "wait", "--timeout", str(T)).out.splitlines()
    (ask,) = [ln for ln in out if ln.startswith("ask: ")]
    assert "Which port?" in ask and "Recommended" not in ask
    assert out[-1].startswith("resume: ") and "<" in out[-1]
