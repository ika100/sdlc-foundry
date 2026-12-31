"""Unit tests of onesession_drive (spec 292, t10): submit, wait and the stops of drive, with the fakes of support_292."""
import os

import onesession_drive as od
import onesession_state as st
import runs
import ship
from support_292 import SID, World, build_commit, git, make_repo, mark


def world(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    w = World(tmp_path, monkeypatch, repo)
    mark(repo)
    build_commit(repo)
    return repo, w


def test_submit_on_a_dirty_tree_exits_2_and_starts_nothing(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    (repo / "src" / "app.py").write_text("changed = 1\n")
    rc, out, err = w.run(capsys, "submit", SID)
    assert rc == 2 and out.strip() == "commit your work first: 1 changed files"
    assert "drive" not in st.load(repo, SID)


def test_submit_starts_the_driver_in_its_own_group_and_records_it(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    seen = {}

    class Proc:
        pid = 4242

    def fake_spawn(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return Proc()

    monkeypatch.setattr(od, "spawn", fake_spawn)
    rc, out, err = w.run(capsys, "submit", SID)
    assert rc == 0, out + err
    assert seen["start_new_session"] is True and seen["cmd"][seen["cmd"].index("--commit") + 1] == git(repo, "rev-parse", "HEAD")
    assert "drive" in seen["cmd"] and out.splitlines()[1] == f"next: cplat component build one-session wait {SID.split('-')[0]}"
    rec = st.load(repo, SID)["drive"]
    assert rec["pid"] == 4242 and rec["commit"] == git(repo, "rev-parse", "HEAD") and rec["step"] == "checks"


def test_submit_reports_a_running_driver_and_does_not_start_another(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    st.update(repo, SID, lambda d: d.__setitem__("drive", {"commit": "x", "step": "fault", "started": "T", "pid": os.getpid()}))
    monkeypatch.setattr(od, "spawn", lambda *a, **k: (_ for _ in ()).throw(AssertionError("started a second driver")))
    rc, out, err = w.run(capsys, "submit", SID)
    assert rc == 0 and out.strip() == "running: fault since T"


def test_wait_times_out_with_exit_2_while_the_driver_runs(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    st.update(repo, SID, lambda d: d.__setitem__("drive", {"commit": "x", "step": "review", "started": "T", "pid": os.getpid()}))
    ticks = iter(range(0, 10_000, 100))
    monkeypatch.setattr(od, "clock", lambda: next(ticks))
    monkeypatch.setattr(od, "sleep", lambda s: None)
    rc, out, err = w.run(capsys, "wait", SID, "--timeout", "250")
    assert rc == 2
    lines = out.splitlines()
    assert any(ln.startswith("WAIT: review (") for ln in lines)
    assert lines[-1] == "TIMEOUT: review still running; run the wait again"


def test_wait_reports_a_driver_that_died_without_a_result(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    st.update(repo, SID, lambda d: d.__setitem__("drive", {"commit": "abcdef0123", "step": "checks", "started": "T", "pid": 2**22 + 7}))
    rc, out, err = w.run(capsys, "wait", SID, "--timeout", "5")
    assert rc == 1 and "ended without a result: submit again" in out
    assert "drive" not in st.load(repo, SID)


def test_a_tree_that_changes_during_the_checks_is_no_round(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    sha = git(repo, "rev-parse", "HEAD")
    build_commit(repo, 2)                                    # HEAD is not the commit the driver was started for
    rc, out, err = w.drive(capsys, sha)
    assert rc == 1 and "changed during the checks: submit again" in out
    assert st.rounds(repo, SID) == 0 and w.reviews() == [] and w.devbox_runs() == []


def test_the_checks_stop_at_the_first_red_one_and_keep_the_runner(tmp_path, monkeypatch, capsys):
    import onesession_checks
    original = onesession_checks.RUNNER
    repo, w = world(tmp_path, monkeypatch)
    w.red("typecheck", "test")
    rc, out, err = w.drive(capsys)
    assert rc == 1 and [ln for ln in out.splitlines() if ln.startswith("- ")] == [
        next(ln for ln in out.splitlines() if ln.startswith("- typecheck: red — "))]
    assert [ln.split()[1] for ln in w.devbox_runs()] == ["lint", "typecheck"]
    assert onesession_checks.RUNNER is original


def test_a_failed_review_is_a_stop_without_a_round_and_a_build_run_ends_escalated(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    finished = []
    monkeypatch.setattr(runs, "current_run", lambda r: "run-1")
    monkeypatch.setattr(runs, "active", lambda rid: {"kind": "build"})
    monkeypatch.setattr(runs, "finish", lambda rid, outcome, **kw: finished.append((rid, outcome, kw)))
    w.reply("not json")
    rc, out, err = w.drive(capsys)
    assert rc == 4 and out.splitlines()[0].startswith("STOPPED: review failed: ")
    assert finished[0][1] == "escalated" and finished[0][2]["escalation"]["cause"] == "environment"
    assert st.rounds(repo, SID) == 0


def test_a_stop_in_a_ship_run_escalates_with_the_cause_of_the_design(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    calls = []
    monkeypatch.setattr(od, "_ship_state", lambda r, s: {"spec": SID, "build_path": "one-session", "pr": "https://x/pull/3"})
    monkeypatch.setattr(ship, "escalate", lambda repo_, reason, cause=None, **kw: calls.append((reason, cause)))
    w.red("lint")
    for _ in range(3):
        w.drive(capsys)
        build_commit(repo, 5 + _)
    rc, out, err = w.drive(capsys)
    assert rc == 4 and "https://x/pull/3 stays open and is not ready" in out
    assert calls == [("after 3 rounds: 1 open findings", "code")]


def test_the_run_record_gets_the_one_session_section_and_the_reviewer_is_counted(tmp_path, monkeypatch, capsys):
    repo, w = world(tmp_path, monkeypatch)
    sections, spawned = [], []
    monkeypatch.setattr(runs, "current_run", lambda r: "run-1")
    monkeypatch.setattr(runs, "set_section", lambda rid, name, value: sections.append((name, value)))
    monkeypatch.setattr(od.runs_agents, "spawned", lambda rid, r, role, **kw: spawned.append(role))
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    name, value = sections[-1]
    assert name == "one_session" and value["outcome"] == "passed" and value["reviews"] == 1 and value["rounds"] == 0
    assert value["fault"] == {"status": "done", "selected": 2, "tried": 2, "caught": 2, "carried": 0} and spawned == ["reviewer"]
