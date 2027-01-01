"""Spec 287: shared data and fakes of the transcript-review acceptance tests (not a test module).

The modules of the spec (`runs_review_select`, `runs_review_session`, `runs_review`, `retro_causes`) are imported on first use
(`Lazy`), so a missing module fails the test that needs it and not the collection.

A fake `claude` (`$CPLAT_CLAUDE`) stands in for the reviewer session: it logs argv, working folder, the environment names and the
files it could see, then answers what the test chose. The run records of the review tests are written straight into the in-memory
run store; the clock is 2026-10-24T12:00:00Z (ISO week 2026-W43).
"""
import json
import subprocess
import sys

import pytest

import cplat
import runs
import runs_store
from retro_world import Lazy, rid
from test_runs_report import rec
from usage_support import call, write_session
from waiting import with_prelude

select_mod = Lazy("runs_review_select")
session_mod = Lazy("runs_review_session")
review_mod = Lazy("runs_review")

SID = "aaaaaaaa-1111-2222-3333-444444444444"
OTHER = "bbbbbbbb-1111-2222-3333-444444444444"
NOW = "2026-10-24T12:00:00Z"
STARTED = "2026-10-24T10:00:00Z"
ENDED = "2026-10-24T11:00:00Z"
PHASE = ("build", "2026-10-24T10:00:00Z", "2026-10-24T10:30:00Z")
CLASSES = ["platform-defect", "agent-behaviour", "wrong-result", "spec-gap", "environment", "external", "slow", "unknown"]


class Reviewer:
    """The fake `claude`: `answer()` / `reply()` choose what it says, `mode` how it ends; `calls` is what it saw."""

    def __init__(self, tmp_path, monkeypatch):
        self.ctl = tmp_path / "reviewer-ctl.json"
        self.log = tmp_path / "reviewer-calls.json"
        self.exe = tmp_path / "reviewer-bin" / "claude"
        self.timeouts: list = []
        self.hang = False
        self.exe.parent.mkdir()
        self.exe.write_text(with_prelude(f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
ctl = json.loads(Path({str(self.ctl)!r}).read_text())
log = Path({str(self.log)!r})
calls = json.loads(log.read_text()) if log.exists() else []
cwd = Path.cwd()
calls.append({{"argv": sys.argv[1:], "cwd": str(cwd), "env": sorted(os.environ),
               "files": sorted(str(p.relative_to(cwd)) for p in cwd.rglob("*") if p.is_file())}})
log.write_text(json.dumps(calls))
if ctl["mode"] == "login":
    print("Not logged in - please run /login", file=sys.stderr)
    sys.exit(1)
if ctl["mode"] == "crash":
    print("boom: internal error", file=sys.stderr)
    sys.exit(2)
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": ctl["result"],
                   "total_cost_usd": 0.02, "usage": {{"input_tokens": 10, "output_tokens": 5}}}}))
"""))
        self.exe.chmod(0o755)
        self.mode = "ok"
        self.answer()
        monkeypatch.delenv("CPLAT_REVIEW", raising=False)          # the suite's `CPLAT_REVIEW=off` is for the other tests
        monkeypatch.setenv("CPLAT_CLAUDE", str(self.exe))
        real = subprocess.run
        me = self

        def run(cmd, *a, **kw):
            if isinstance(cmd, (list, tuple)) and cmd and str(cmd[0]) == str(me.exe):
                me.timeouts.append(kw.get("timeout"))
                if me.hang:
                    raise subprocess.TimeoutExpired(cmd, kw.get("timeout") or 0)
            return real(cmd, *a, **kw)
        monkeypatch.setattr(subprocess, "run", run)

    def _save(self, result):
        self.ctl.write_text(json.dumps({"mode": self.mode, "result": result}))

    def reply(self, text):
        self._save(text)

    def answer(self, *, klass="wrong-result", session=SID, step="unphased", finding="the hidden test failed after a wrong edit", **over):
        obj = {"class": klass, "session": session, "step": step, "finding": finding}
        obj.update(over)
        obj = {k: v for k, v in obj.items() if v is not None}
        self.reply("My review of the run.\n" + json.dumps(obj))

    def fail_with(self, mode):
        self.mode = mode
        self._save("")

    @property
    def calls(self):
        return json.loads(self.log.read_text()) if self.log.exists() else []


@pytest.fixture()
def claude(tmp_path, monkeypatch):
    return Reviewer(tmp_path, monkeypatch)


def bench_rec(name="b1", ended=ENDED, outcome="failed", sessions=(SID,), phases=(PHASE,), **extra):
    """A finished benchmark run record as the run store holds it (no `benchmark.grade` unless given in `extra`)."""
    return rec(rid(name, ended), ended, kind="benchmark", outcome=outcome, repo="ika100/todo-api", phases=list(phases),
               started_at=STARTED, usage={"sessions": list(sessions), "totals": {"cost_usd": 0.5}}, **extra)


def put(store, record):
    store.files[runs_store.record_path(record)] = json.dumps(record) + "\n"
    return record["run_id"]


def seed_transcripts(projects, sid=SID, decoy=OTHER):
    """The transcripts of the run's session (with a subagent) and of a session that is not the run's."""
    write_session(projects, sid, [call("m1", 1, text="the coder read the task"), call("m2", 2)], slug="-work-clone",
                  subagents={"x1": ({"agentType": "coder"}, [call("s1", 3)])})
    write_session(projects, decoy, [call("d1", 1, text="another project entirely")], slug="-other-project")


def review_files(store):
    return {p: json.loads(t) for p, t in sorted(store.files.items()) if ".review." in p}


def run_files(store):
    return {p: json.loads(t) for p, t in sorted(store.files.items()) if ".review." not in p and p.startswith("runs/")}


def cli(*argv):
    return cplat.main(["platform", "runs", *argv])


def text(capsys):
    cap = capsys.readouterr()
    return cap.out + cap.err


def ledger(lines):
    """Seed this machine's ledger of reviewer sessions (design: Local state)."""
    d = runs.state_dir() / "review"
    d.mkdir(parents=True, exist_ok=True)
    (d / "sessions.jsonl").write_text("".join(json.dumps({"run_id": r, "at": at}) + "\n" for r, at in lines))


def finish_run(kind, outcome, *, mode=None, fields=None, escalation=None):
    run_id = runs.start(kind, repo="acme/shop-api", mode=mode)
    runs.finish(run_id, outcome, fields=fields, escalation=escalation)
    return run_id
