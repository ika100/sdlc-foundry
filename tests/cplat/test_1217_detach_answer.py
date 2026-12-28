"""#1217: `ship start --detach --answer` prints the answer it was given, never the answer an earlier run took.

With --detach the answer travels only in the headless process's environment (CPLAT_SHIP_ANSWER); the state still holds the
previous resume's answer until that process records the new one. Seams as in spec 200's tests (`Procs`, fake processes).
"""
import ship
from ship200_support import cli, detach, interactive, procs  # noqa: F401  (fixtures)
from test_ship import repo  # noqa: F401  (fixture)


def _escalated_after_an_earlier_answer(repo, p, capsys, monkeypatch):
    detach(capsys, repo)
    p.live.clear()
    st = ship.load_state(repo)
    st["answers"] = [{"at": "2026-12-03T17:17:41+00:00", "text": "accept both boundary tests", "from": "shipping session"}]
    ship.save_state(repo, st)
    assert ship.main(["--repo", str(repo), "escalate", "amend spec A4?", "--cause", "decision",
                      "--question", "Amend A4? (suggested: yes)"]) == 0


def test_the_detaching_call_prints_the_answer_it_was_given(repo, procs, monkeypatch, capsys):
    p = procs()
    interactive(monkeypatch)
    _escalated_after_an_earlier_answer(repo, p, capsys, monkeypatch)
    rc, out, err = detach(capsys, repo, "--answer", "amend spec A4")
    assert rc == 0, out + err
    assert p.last["env"]["CPLAT_SHIP_ANSWER"] == "amend spec A4"
    assert "answer passed to the run: amend spec A4" in out
    assert "accept both boundary tests" not in out


def test_a_detach_without_an_answer_names_no_earlier_answer(repo, procs, monkeypatch, capsys):
    p = procs()
    interactive(monkeypatch)
    _escalated_after_an_earlier_answer(repo, p, capsys, monkeypatch)
    rc, out, err = detach(capsys, repo)
    assert rc == 0, out + err
    assert "accept both boundary tests" not in out and "answer" not in out


def test_an_answer_to_a_running_run_is_reported_as_not_passed(repo, procs, monkeypatch, capsys):
    p = procs()
    interactive(monkeypatch)
    detach(capsys, repo)
    rc, out, err = detach(capsys, repo, "--answer", "use redis")
    assert rc == 0, out + err
    assert len(p.spawned) == 1
    assert "answer not passed" in out and "answer passed to the run" not in out
