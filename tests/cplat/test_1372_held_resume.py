"""#1372: the `resume:` line of a `HELD:` result works, also when the driver escalated the run right after `repo hold`.

The reported sequence: the detached driver held a repo (`repo hold` -> `next` -> `escalate`), `cplat system ship wait` answered
`HELD: ... the other repos go on` with `resume: cplat system ship repo resume <repo> --answer '...'`, and that command was refused
with "the run of <spec> is escalated", so the answer never reached the repo's session. The world is spec 097's, the driver's
seams are `support216.Sim`, the repo sessions `sessions` (it records the answer each one got).
"""
import os
import shlex

import pytest

from support216 import (API_LIB, API_WORKER, Sim, app, dw, escalate_repo_ship, finish_repo, progress,  # noqa: F401
                        sessions, tick)  # noqa: F401  (fixtures)

REASON = "GITOPS_TOKEN is not set on shop-api"


def driver_holds_api(dw, tick, sim, plan=API_LIB):
    """`/system:ship` with a detached driver: shop-api escalates without a suggestion (cause environment) and is held."""
    dw.started(plan, phase="repos")
    assert app(dw, "drive").rc == 0 and len(sim.spawned) == 1
    tick.script = [lambda: escalate_repo_ship(dw, "shop-api", REASON, "environment")]
    assert sim.run() == 0
    sim.live.discard(os.getpid())                      # the driver process has ended


def test_the_printed_resume_of_a_held_repo_reaches_its_session_and_the_run_goes_on(dw, tick, sessions, monkeypatch):
    sim = Sim(dw, monkeypatch)
    driver_holds_api(dw, tick, sim)
    assert sim.steps[-3:] == [("repo", "hold", "shop-api"), ("next",), ("escalate", dw.state()["repos"]["shop-api"]["reason"])]
    st = dw.state()
    assert st["escalated"] and st["held_stop"] and st["repos"]["shop-api"]["held"]

    held = app(dw, "wait")
    assert held.rc == 1 and held.out.startswith("HELD: shop-api: ")
    (resume,) = [ln for ln in held.out.splitlines() if ln.startswith("resume: ")]
    argv = shlex.split(resume.removeprefix("resume: cplat system ship "))
    argv[argv.index("--answer") + 1] = "fixed: the secret is set"

    r = app(dw, *argv)
    assert r.rc == 0, r.out
    assert sessions[-1]["clone"] == "shop-api" and sessions[-1]["answer"] == "fixed: the secret is set"
    st = dw.state()
    assert not st.get("escalated") and not st.get("held_stop") and st["repos"]["shop-api"]["state"] == "running"
    assert st["repos"]["shop-api"]["answers"][-1]["text"] == "fixed: the secret is set"
    assert len(sim.spawned) == 2 and sim.spawned[-1][2] == 1 and "next: cplat system ship wait" in r.out   # the driver again

    sim.steps.clear()
    tick.script = [lambda: finish_repo(dw, "shop-api"), lambda: finish_repo(dw, "shop-lib")]
    sim.can("complete", results=[(0, "## Shipped\n")])
    sim.can("finish", results=[(0, "product ship ended; state archived to /archive/x.json\n")])
    assert sim.run() == 0
    assert ("repo", "start", "shop-lib") in sim.steps and progress(dw)["end"]["kind"] == "done"


def test_a_held_repo_lets_an_independent_repo_start(dw, tick, sessions, monkeypatch):
    """`HELD: ... the other repos go on`: with room for one repo, shop-worker starts once shop-api is held."""
    sim = Sim(dw, monkeypatch)
    dw.started(API_WORKER, phase="repos", max=1)
    tick.script = [lambda: escalate_repo_ship(dw, "shop-api", REASON, "environment"), lambda: finish_repo(dw, "shop-worker")]
    assert sim.run() == 0
    steps = sim.steps
    assert steps.index(("repo", "hold", "shop-api")) < steps.index(("repo", "start", "shop-worker"))
    st = dw.state()
    assert st["repos"]["shop-worker"]["state"] == "passed" and st["held_stop"]   # escalated only once nothing else can go on


@pytest.mark.parametrize("cause", ["environment", "code"])
def test_a_run_escalated_for_another_reason_still_refuses_the_resume(dw, tick, sessions, monkeypatch, cause):
    sim = Sim(dw, monkeypatch)
    driver_holds_api(dw, tick, sim)
    assert app(dw, "escalate", "TIMEOUT: stuck", "--cause", cause).rc == 0
    started = len(sessions)
    r = app(dw, "repo", "resume", "shop-api", "--answer", "x")
    assert r.rc == 1 and "is escalated: resume it with /system:ship" in r.out and len(sessions) == started
