"""#1505: a person's answer given with `cplat dispatch answer` reaches `cplat spec test-diff --defer` of the resumed unit.

The chain: the unit stops on a refused frozen-test fix → `cplat dispatch answer` → the next start of the unit runs its ship with the
answer (CPLAT_SHIP_ANSWER) → the resumed ship records it in `resumed_from` → the defer check accepts the file the stop named, and
still refuses a file it did not name."""
import ship
import testdiff_defer
from dispatch_world import world  # noqa: F401  (fixture)
from support_239 import CHANGED_VALUE, FILE, OTHER
from support_239 import world as defer_world  # noqa: F401  (fixture)
from test_ship import repo  # noqa: F401  (fixture)

STOP = f"frozen test fix for t3 ({FILE}:12) refused: assertion lines changed"
ANSWER = "yes, apply the fix to test_alert"
FROM = "person (cplat dispatch answer)"


def answered_restart(world, reason=STOP):
    world.policy(sources=["specs", "issues"], slots=1)
    world.spec(7, "price-alerts", tracks=(42,))
    world.issue(42, title="alerts", labels=["triaged"])
    world.behave("spec-007.1", mode="now", then="escalate", reason=reason, phase="build", start2={"mode": "now", "then": "done"})
    assert world.run("start", "--once").rc == 0
    world.wait_ended("spec-007.1")
    assert world.run("start", "--once").rc == 0
    r = world.run("answer", "spec-7", "--answer", ANSWER)
    assert r.rc == 0, r
    r = world.run("start", "--once")
    assert r.rc == 0 and [ln for ln in r.lines if ln.startswith("started spec-007.2 ")], r
    [first] = world.calls_of("spec-007.1")
    [second] = world.calls_of("spec-007.2")
    return first, second


def resumed_ship(repo, monkeypatch, call, stop):
    """The resumed ship of the unit, run with the answer environment the dispatcher gave the unit's process."""
    monkeypatch.setattr(ship, "say", lambda line: None)
    for env, key in (("CPLAT_SHIP_ANSWER", "ship_answer"), ("CPLAT_SHIP_ANSWER_FROM", "ship_answer_from")):
        monkeypatch.delenv(env, raising=False)
        if call[key]:
            monkeypatch.setenv(env, call[key])
    ship.start(repo, "7", True)
    ship.escalate(repo, stop, "decision")
    return ship.start(repo, "7", True)


def test_the_answered_unit_runs_its_ship_with_the_persons_answer(world, monkeypatch):
    monkeypatch.setenv("CPLAT_SHIP_ANSWER", "an answer the dispatcher's own environment holds")
    first, second = answered_restart(world)
    assert first["ship_answer"] is None and first["ship_answer_from"] is None      # never an inherited answer
    assert second["ship_answer"] == ANSWER and second["ship_answer_from"] == FROM


def test_a_dispatched_answer_lets_the_resumed_ship_defer_the_named_file(world, repo, monkeypatch):
    _, second = answered_restart(world)
    st = resumed_ship(repo, monkeypatch, second, STOP)
    assert st["resumed_from"]["answer"] == ANSWER
    assert st["answers"][-1] == {"at": st["answers"][-1]["at"], "text": ANSWER, "from": FROM}
    assert testdiff_defer.answer_for(repo, FILE) == ANSWER
    assert testdiff_defer.answer_for(repo, OTHER) is None                      # the stop did not name this file


def test_a_dispatched_answer_to_a_stop_about_another_file_still_refuses(world, repo, monkeypatch):
    stop = f"frozen test fix refused: {OTHER}:3"
    _, second = answered_restart(world, reason=stop)
    resumed_ship(repo, monkeypatch, second, stop)
    assert testdiff_defer.answer_for(repo, FILE) is None


def test_the_defer_command_accepts_the_file_with_the_dispatched_answer(defer_world, monkeypatch):
    """`cplat spec test-diff --defer` itself, in a ship resumed with the environment a dispatched unit gets."""
    defer_world.unattended()
    st = resumed_ship(defer_world.root, monkeypatch, {"ship_answer": ANSWER, "ship_answer_from": FROM}, STOP)
    assert st["resumed_from"]["answer"] == ANSWER
    defer_world.write(CHANGED_VALUE)
    rc, out, err = defer_world.defer(FILE)
    assert rc == 0 and out.splitlines() == [f"{FILE}: deferred approval recorded (rule: answer)"], out + err
    assert defer_world.entry()["answer"] == ANSWER
