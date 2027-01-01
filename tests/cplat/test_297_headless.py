"""Spec 297 acceptance tests at the level of `cplat headless`: AC-297.2 (`--add-dir` reaches the sessions and the probe), AC-297.7 (the
outcome of a failed probe: exit 1, escalated with cause environment, the dispatch result, no invocation and no cost) and AC-297.8
(`probe: passed` on a later refusal stop).

The world is the one of spec 131; the probe session is the seam `preflight_session.run`, the model call and the waits are
`pf207_support.Seams`.
"""
import json

import pytest

from pf207_support import Seams, mod, override_all
from probe_support import prompt_of, plan_of, stream
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)
from units131_support import World

DENIED = "Permission to use Bash with command git add src/x.py has been denied."


@pytest.fixture(autouse=True)
def one_task_per_unit(monkeypatch):
    monkeypatch.setenv("CPLAT_PARALLEL_TASKS", "1")


@pytest.fixture()
def w(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, plan=False)
    override_all(world.repo, "haiku")
    return world


@pytest.fixture()
def seams(w, tmp_path, monkeypatch):
    return Seams(tmp_path, monkeypatch)


class Session:
    """The fake probe session of the world: a passing stream, or one refusal."""

    def __init__(self, monkeypatch, **answer):
        self.answer, self.calls = answer, []
        monkeypatch.setattr(mod("preflight_session"), "run", self.run)

    def run(self, argv, cwd, env):
        self.calls.append(list(argv))
        ps = mod("preflight_session")
        return ps.Outcome(lines=stream(plan_of(prompt_of(argv)), **self.answer), stderr="", returncode=0, timed_out=False)


def go(w, seams, *args, prompt=None, runs="1"):
    seams.install()
    return w.run("--max-runs", runs, *args, prompt=prompt)


def run_of(store, before=()):
    """The record of the run that ended after the ids in `before` were stored: picked by its id, because a frozen clock
    gives two runs the same end time and the order of the stored records then says nothing."""
    (rec,) = [r for r in stored(store) if r["run_id"] not in before]
    return rec


def ids_of(store):
    return {r["run_id"] for r in stored(store)}


def refusing(monkeypatch):
    return Session(monkeypatch, refuse_by_denial={("coder", "git add src/x.py"): DENIED})


# ---------------- AC-297.7: a failed probe ----------------

def test_a_refused_command_stops_the_run_before_any_session_ac_297_7(w, seams, store, monkeypatch, capsys):  # AC-297.7
    refusing(monkeypatch)
    assert go(w, seams) == 1
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.startswith("preflight failed: ")]
    assert len(lines) == 1 and lines[0].startswith("preflight failed: subagent-probe: coder was refused \"git add src/x.py\" in ")
    assert "HEADLESS shop-api: preflight failed: subagent-probe" in out
    assert w.sessions() == []
    rec = stored(store)[-1]
    assert rec["outcome"] == "escalated" and rec["stop_reason"] == "preflight"
    assert {k: rec["escalation"].get(k) for k in ("reason", "cause")} == {"reason": "preflight failed: subagent-probe", "cause": "environment"}


def test_a_failed_probe_costs_no_invocation_and_no_budget_ac_297_7(w, seams, store, monkeypatch):  # AC-297.7
    Session(monkeypatch, refuse_by_denial={("coder", "git add src/x.py"): DENIED}, cost=0.20)
    assert go(w, seams) == 1
    rec = stored(store)[-1]
    assert rec["budget"]["used"]["invocations"] == 0 and rec["budget"]["used"]["cost"] == 0
    (ledger,) = w.ledgers()
    assert ledger["used"]["invocations"] == 0 and ledger["carried"]["invocations"] == 0
    assert rec["preflight"]["probe"]["cost_usd"] == 0.20 and rec["preflight"]["probe"]["state"] == "refused"


def test_the_dispatch_result_carries_the_cause_environment_ac_297_7(w, seams, tmp_path, monkeypatch):  # AC-297.7
    result = tmp_path / "result.json"
    monkeypatch.setenv("CPLAT_DISPATCH_RESULT", str(result))
    refusing(monkeypatch)
    assert go(w, seams) == 1
    data = json.loads(result.read_text())
    assert data["cause"] == "environment" and data["result"] == "preflight failed: subagent-probe"
    assert data["stop_reason"] == "preflight" and data["outcome"] == "escalated"


def test_no_probe_starts_when_an_earlier_check_fails_ac_297_7(w, seams, monkeypatch, capsys):  # AC-297.7
    session = Session(monkeypatch)
    w.user_settings.write_text(json.dumps({"permissions": {"deny": ["Bash(git add:*)"]}}))
    assert go(w, seams) == 1
    assert "preflight failed: subagent-tools: " in capsys.readouterr().out and session.calls == []


# ---------------- AC-297.2: --add-dir ----------------

def test_an_added_folder_reaches_every_session_and_the_probe_ac_297_2(w, seams, tmp_path, monkeypatch):  # AC-297.2
    extra = tmp_path / "extra-folder"
    extra.mkdir()
    session = Session(monkeypatch)
    w.behave({"*": ["nothing"]})
    go(w, seams, "--add-dir", str(extra))
    assert session.calls and w.sessions()
    for argv in [session.calls[0], *(s["argv"] for s in w.sessions())]:
        dirs = [argv[i + 1] for i, a in enumerate(argv) if a == "--add-dir"]
        assert str(extra.resolve()) in dirs
    probe = session.calls[0]
    run_argv = w.sessions()[0]["argv"]
    assert probe[probe.index("--permission-mode") + 1] == run_argv[run_argv.index("--permission-mode") + 1]
    def without_session_id(argv):
        tail = argv[argv.index("--allowedTools"):]
        return [a for i, a in enumerate(tail) if a != "--session-id" and (i == 0 or tail[i - 1] != "--session-id")]

    assert without_session_id(probe) == without_session_id(run_argv)


# ---------------- AC-297.8: a stop after a passed probe ----------------

def test_a_refusal_stop_after_a_passed_probe_carries_probe_passed_and_its_time_ac_297_8(w, seams, store, monkeypatch):  # AC-297.8
    Session(monkeypatch)
    w.behave({"*": ["say-approval", "say-approval"]})       # two sessions without a commit: "no progress", cause environment
    go(w, seams, runs="2")
    rec = run_of(store)
    assert rec["outcome"] == "escalated" and rec["escalation"]["cause"] == "environment"
    assert rec["escalation"]["probe"] == "passed"
    assert rec["escalation"]["probe_at"] == rec["preflight"]["probe"]["at"]


def test_a_cached_pass_counts_as_a_passed_probe_ac_297_8(w, seams, store, monkeypatch):  # AC-297.8
    session = Session(monkeypatch)
    w.behave({"*": ["say-approval", "say-approval", "say-approval", "say-approval"]})
    go(w, seams)
    first = ids_of(store)
    go(w, seams)
    assert len(session.calls) == 1
    rec = run_of(store, first)
    assert rec["preflight"]["probe"]["state"] == "cached-passed" and rec["escalation"]["probe"] == "passed"


def test_a_stop_after_a_skipped_probe_does_not_say_probe_passed_ac_297_8(w, seams, store, monkeypatch):  # AC-297.8
    Session(monkeypatch)
    w.behave({"*": ["say-approval", "say-approval", "say-approval", "say-approval"]})
    go(w, seams)
    first = ids_of(store)
    w.user_settings.write_text(json.dumps({"env": {"CHANGED": "1"}}))       # another input: the second run is not probed
    go(w, seams)
    rec = run_of(store, first)
    assert rec["preflight"]["probe"]["state"] == "skipped"
    assert "probe" not in rec["escalation"] and "probe_at" not in rec["escalation"]
