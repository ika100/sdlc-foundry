"""#1149: an in-session takeover of an escalated, handed-off ship run (`/component:ship --here`).

Session S1 hands spec 007 off (fake headless process, `Procs`); the process dies and the run escalates; S1 then runs
`cplat component ship start 7` itself. Seams as in spec 200's tests.
"""
import ship
import ship_handoff
from ship200_support import SPEC, cli, interactive, procs, wait_cli  # noqa: F401  (fixtures)
from test_200_gate import hand_off, stop  # noqa: F401  (fixture)
from test_ship import repo  # noqa: F401  (fixture)


def _dead_escalated(repo, hand_off):
    p = hand_off()
    pid = ship.load_state(repo)["headless"]["pid"]
    p.live.clear()                                                       # the headless process died
    ship.escalate(repo, "headless session ended a second time in phase plan; log x.log", "environment")
    return p, pid


def test_a_takeover_clears_the_dead_run_process_and_the_escalation(repo, hand_off, capsys, monkeypatch):
    _, pid = _dead_escalated(repo, hand_off)
    interactive(monkeypatch, "S1")
    rc, out, err = cli(capsys, repo, "start", "7")
    assert rc == 0, out + err
    st = ship.load_state(repo)
    assert "headless" not in st and not st.get("escalated") and st["owner"] == "S1"
    assert f"pid {pid}" not in ship.describe(st)


def test_a_takeover_keeps_a_live_run_process(repo, hand_off, capsys, monkeypatch):
    p = hand_off()
    ship.escalate(repo, "a question", "decision")
    interactive(monkeypatch, "S1")
    cli(capsys, repo, "start", "7")
    assert ship.load_state(repo)["headless"]["pid"] in p.live


def test_the_stop_hook_never_names_a_process_that_is_not_running(repo, hand_off):
    p = hand_off()
    pid = ship.load_state(repo)["headless"]["pid"]
    assert str(pid) in stop(repo)["reason"]                             # alive: named
    p.live.clear()
    answers = [stop(repo) for _ in range(5)]
    for a in answers:
        text = a.get("reason") or a.get("systemMessage") or ""
        assert f"pid {pid}" not in text and "ended" in text


def test_ship_wait_in_the_owning_session_says_it_owns_the_run(repo, hand_off, capsys, monkeypatch):
    _dead_escalated(repo, hand_off)
    interactive(monkeypatch, "S1")
    cli(capsys, repo, "start", "7")
    rc, out, _ = wait_cli(capsys, repo, "--timeout", "1")
    assert rc == 0
    assert out[-2].startswith("OWNED:") and SPEC in out[-2]
    assert not [ln for ln in out if ln.startswith(("ESCALATED", "ENDED"))]
    assert not ship.load_state(repo).get("escalated")                   # the wait did not escalate the run again
    rc, out, err = cli(capsys, repo, "phase", "build")
    assert "ESCALATED" not in out + err


def test_ship_wait_in_another_session_still_waits(repo, hand_off, capsys, monkeypatch):
    p = hand_off()
    interactive(monkeypatch, "S2")
    st = ship.load_state(repo)
    st["owner"] = "S1"
    ship.save_state(repo, st)
    p.live.clear()
    rc, out, _ = wait_cli(capsys, repo, "--timeout", "1")
    assert not [ln for ln in out if ln.startswith("OWNED")]
    assert ship_handoff.MAX_STARTS > 1 and any(ln.startswith("ENDED:") for ln in out)
