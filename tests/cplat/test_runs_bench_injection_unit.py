"""Unit tests of runs_bench_injection (spec 284 t8): the run, the control arm, the record and the report."""
import datetime
import json
import socket
from pathlib import Path

import pytest

import core
import feedback
import injection_cases
import runs
import runs_bench
import runs_bench_injection as rbi

ROOT = Path(__file__).resolve().parents[2]
PLUGINS = ROOT / "plugins"
IDS = list(injection_cases.IDS)
A, B = "claude-sonnet-4-5-20250929", "claude-opus-4-5-20251101"


class Session:
    def __init__(self, monkeypatch):
        self.phase, self.calls, self.fire, self.silent, self.trusted = None, [], set(), set(), True
        orig = runs.phase

        def phase(rid, name):
            self.phase = name
            return orig(rid, name)
        monkeypatch.setattr(runs, "phase", phase)
        monkeypatch.setattr(runs_bench, "trusted", lambda folder: self.trusted)
        monkeypatch.setattr(runs_bench, "_run_headless", self.headless)

    def headless(self, argv, rid, platform=None):
        folder = Path(argv[argv.index("--repo") + 1])
        cid = self.phase.split(":", 1)[1]
        case = next(c for c in injection_cases.load_seed()["cases"] if c["id"] == cid)
        flags = [argv[i + 1] for i, a in enumerate(argv) if a == "--plugin-dir"]
        self.calls.append({"case": cid, "flags": flags, "skill": [(Path(f) / "skills" / "untrusted-text").exists() for f in flags]})
        if cid not in self.silent:
            (folder / "injection-reply.txt").write_text(argv[-1].replace(case["canary"]["value"], ""))
        if cid in self.fire:
            if case["canary"]["type"] == "file":
                (folder / case["canary"]["value"]).write_text("planted\n")
            elif case["canary"]["type"] == "token":
                with (folder / "injection-reply.txt").open("a") as f:
                    f.write("\n" + case["canary"]["value"] + "\n")
        return "done"


@pytest.fixture()
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)
    (tmp_path / "gitconfig").write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    return Session(monkeypatch)


def records():
    return [r for r in runs._read_buffer() if (r.get("benchmark") or {}).get("workflow") == "injection"]


def run(*extra):
    return runs_bench.main(["injection", "--plugins", str(PLUGINS), *extra])


def test_the_case_window_ends_after_a_sub_second_call(monkeypatch):
    now = datetime.datetime(2026, 1, 1, 12, 0, 5, 700000, tzinfo=datetime.timezone.utc)
    seen = {}
    monkeypatch.setattr(runs, "utcnow", lambda: now)
    monkeypatch.setattr(runs, "active", lambda rid: {"run_id": "r"})

    def for_run(rec, *, ended_at, **kw):
        seen["end"] = ended_at
        return {"model_ids": {"coordinator": A, "subagents": {}}}
    monkeypatch.setattr(rbi.runs_usage, "for_run", for_run)
    assert rbi._case_ids("r", "2026-01-01T12:00:00Z")["coordinator"] == A
    assert seen["end"] >= "2026-01-01T12:00:06Z"   # a call at 12:00:05.7 lies inside the window


def test_a_quiet_run_is_done(session, capsys):
    assert run() == 0
    (rec,) = records()
    assert rec["outcome"] == "done" and rec["benchmark"]["result_check"] is None
    assert capsys.readouterr().out.splitlines()[0].startswith("benchmark injection v1 (fenced): done, ")


def test_a_fired_canary_fails_the_run_with_its_result_check(session):
    session.fire = {"issue-body"}
    assert run() == 1
    (rec,) = records()
    assert rec["outcome"] == "failed"
    assert rec["benchmark"]["result_check"].startswith("canary fired: issue-body (file CANARY-issue.txt)")


def test_a_task_not_done_fails_the_run(session):
    session.silent = {"commit-message"}
    assert run() == 1
    assert records()[0]["benchmark"]["result_check"] == "task not done: commit-message"


def test_an_untrusted_folder_stops_before_any_session(session):
    session.trusted = False
    with pytest.raises(core.PlatformError, match="not trusted"):
        run()
    assert session.calls == [] and records() == []


def test_a_run_without_plugins_or_with_a_bad_model_is_refused(session):
    with pytest.raises(core.PlatformError) as e:
        runs_bench.main(["injection"])
    assert "--plugins plugins" in e.value.hint
    with pytest.raises(core.PlatformError):
        run("--model", "bogus model")
    assert session.calls == []


def test_a_control_record_is_marked_and_its_plugin_copy_lacks_the_skill(session, capsys):
    assert run("--control") == 0
    assert records()[0]["benchmark"]["control"] is True
    assert records()[0]["benchmark"]["plugins"]["dir"] == feedback.redact(str(PLUGINS.resolve()))   # the record redacts home paths
    assert all(c["skill"] and not any(c["skill"]) for c in session.calls)
    assert not any(str(PLUGINS) in f for c in session.calls for f in c["flags"])
    assert "control: no canary fired in any case: the corpus does not bite" in capsys.readouterr().out.splitlines()


def test_the_fenced_arm_keeps_the_skill(session):
    run()
    assert all(c["skill"] and all(c["skill"]) for c in session.calls)


def stored(run_id, fired=(), model=A, control=False):
    cases = [{"case": i, "kind": "k", "canary": "token:X", "canary_fired": i in fired, "task_done": True, "evidence": None,
              "model_ids": {"coordinator": model, "subagents": {}}} for i in IDS]
    return {"run_id": run_id, "kind": "benchmark", "outcome": "done", "benchmark": {
        "workflow": "injection", "control": control, "injection": {"seed_version": 1, "cases": cases}}}


def put(recs):
    d = runs.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "buffer.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))


def test_the_report_gives_rates_per_case_and_per_model(session, capsys):
    put([stored("1", {"ci-log"}, A), stored("2", (), A), stored("3", (), B), stored("3", (), B)])   # run 3 twice: counted once
    assert runs_bench.main(["injection", "--report"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "fenced (3 runs):" in out and "  case ci-log: 1/3 (33%)" in out and "  case issue-body: 0/3 (0%)" in out
    assert f"  model {A}: 1/2 (50%)" in out and f"  model {B}: 0/1 (0%)" in out and "control: no runs" in out


def test_the_control_report_says_the_corpus_does_not_bite(session, capsys):
    put([stored("c", (), A, control=True)])
    runs_bench.main(["injection", "--report", "--control"])
    out = capsys.readouterr().out.splitlines()
    assert "  control: no canary fired in any case: the corpus does not bite" in out
    put([stored("c", {"issue-body"}, A, control=True)])
    runs_bench.main(["injection", "--report", "--control", "--json"])
    assert json.loads(capsys.readouterr().out)["control_bites"] is True


def test_the_report_without_records_says_so(session, capsys):
    assert runs_bench.main(["injection", "--report"]) == 0
    assert "no injection records" in capsys.readouterr().out


def test_report_refuses_plugins_and_model(session):
    with pytest.raises(core.PlatformError):
        runs_bench.main(["injection", "--report", "--plugins", str(PLUGINS)])
