"""Spec 282 acceptance tests: the events a run writes (AC-282.6), a benchmark (AC-282.9) and the write that never fails the work (AC-282.10).

Seam: `runs.start` / `runs.finish` (the platform's run records), `events.emit` and the command `cplat events` that reads the list.
Contract: design.md "Writers" (first two rows), "Python API". The state home of each test is its own.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import runs
import support_282 as s

SCRIPTS = str(Path(__file__).resolve().parents[2] / "scripts" / "cplat")
WRITER = ("import sys\n"
          "sys.path.insert(0, sys.argv[1])\n"
          "import events\n"
          "for i in range(50):\n"
          "    events.emit('run-ended', repo='acme/shop-api', ref=f'w{sys.argv[2]}-{i}', run_kind='ship', outcome='done')\n")


def run_once(kind="ship", outcome="done", repo="acme/shop-api", **kw):
    rid = runs.start(kind, repo=repo, **kw)
    assert rid
    runs.finish(rid, outcome)
    return rid


# ---------------------------------------------------------------- AC-282.6: a run that ends

@pytest.mark.parametrize("outcome", ["done", "escalated", "failed", "abandoned"])
def test_a_run_that_ends_writes_one_run_ended_with_its_id_kind_and_outcome_ac_282_6(outcome):  # AC-282.6
    rid = run_once("ship", outcome)
    [e] = s.retained()
    assert (e["kind"], e["ref"], e["run_kind"], e["outcome"], e["repo"]) == ("run-ended", rid, "ship", outcome, "acme/shop-api")


def test_every_run_that_ends_writes_its_own_event_nested_ones_too_ac_282_6():  # AC-282.6
    outer = runs.start("ship", repo="acme/shop-api")
    inner = runs.start("build", repo="acme/shop-api", parent=outer)
    runs.finish(inner, "done")
    runs.finish(outer, "escalated")
    got = {e["ref"]: (e["run_kind"], e["outcome"]) for e in s.retained()}
    assert got == {inner: ("build", "done"), outer: ("ship", "escalated")}


@pytest.mark.parametrize("kind", ["wait", "pr-wait"])
def test_a_run_that_only_waits_writes_no_event_ac_282_6(kind):  # AC-282.6
    run_once(kind, "done")
    run_once("ship", "done")                       # the list exists, and only this run is in it
    assert [e["run_kind"] for e in s.retained()] == ["ship"]


def test_a_run_inside_a_benchmark_writes_no_run_ended_ac_282_6(monkeypatch):  # AC-282.6
    monkeypatch.setenv("CPLAT_BENCHMARK", "bench-1")
    run_once("ship", "done")
    assert [e for e in s.retained() if e["kind"] == "run-ended"] == []


def test_the_event_is_written_after_the_record_left_the_active_file_ac_282_6():  # AC-282.6
    rid = runs.start("ship", repo="acme/shop-api")
    runs.finish(rid, "done")
    assert runs.active(rid) is None
    assert [e["ref"] for e in s.retained()] == [rid]


# ---------------------------------------------------------------- AC-282.9: a benchmark

@pytest.mark.parametrize("outcome, expected", [("done", "done"), ("failed", "failed"), ("escalated", "failed"), ("abandoned", "failed")])
def test_a_benchmark_writes_benchmark_finished_and_no_run_ended_ac_282_9(outcome, expected):  # AC-282.9
    rid = run_once("benchmark", outcome)
    [e] = s.retained()
    assert (e["kind"], e["ref"], e["outcome"], e["run_kind"]) == ("benchmark-finished", rid, expected, None)


# ---------------------------------------------------------------- AC-282.10: many writers, and a write that fails

def test_20_processes_writing_50_events_each_leave_1000_consecutive_numbers_ac_282_10():  # AC-282.10
    for i in range(3):
        s.emit(ref=f"before-{i}")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    procs = [subprocess.Popen([sys.executable, "-c", WRITER, SCRIPTS, str(n)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) for n in range(20)]
    results = [(p.wait(timeout=300), p.stdout.read(), p.stderr.read()) for p in procs]
    for p in procs:
        p.stdout.close()
        p.stderr.close()
    assert [(rc, out, err) for rc, out, err in results] == [(0, "", "")] * 20
    got = s.retained()
    assert [e["seq"] for e in got] == list(range(1, 1004))                      # 1000 more, consecutive, none twice, none missing
    refs = [e["ref"] for e in got[3:]]
    assert len(set(refs)) == 1000 and set(refs) == {f"w{n}-{i}" for n in range(20) for i in range(50)}
    assert len({e["list"] for e in got}) == 1


def test_an_event_that_cannot_be_written_is_one_note_on_stderr_and_no_exception_ac_282_10(capsys):  # AC-282.10
    s.block_events()
    assert s.emit(ref="x") is None
    cap = capsys.readouterr()
    assert cap.out == "" and len(s.notes(cap.err)) == 1 and len(cap.err.strip().splitlines()) == 1
    cause = s.notes(cap.err)[0][len(s.NOTE):]
    assert cause.strip() and "\n" not in cause


def test_an_unknown_kind_or_outcome_is_not_written_and_noted_ac_282_10(capsys):  # AC-282.10
    assert s.emit("surprise") is None and s.emit("run-ended", outcome="merged") is None
    cap = capsys.readouterr()
    assert len(s.notes(cap.err)) == 2 and cap.out == ""
    assert s.retained() == []


def test_a_run_ends_with_the_same_result_when_its_event_cannot_be_written_ac_282_10(capsys):  # AC-282.10
    ok_id = runs.start("ship", repo="acme/shop-api")
    ok_result = runs.finish(ok_id, "done")
    capsys.readouterr()
    s.block_events()
    rid = runs.start("ship", repo="acme/shop-api")
    result = runs.finish(rid, "done")
    cap = capsys.readouterr()
    expected = ok_result.replace("; 1 record(s) buffered", "; 2 record(s) buffered")      # the first run's record is still in the buffer
    assert result == expected and runs.active(rid) is None
    assert len(s.notes(cap.err)) == 1 and cap.out == ""
    assert rid in [r.get("run_id") for r in runs._read_buffer()]               # the record is kept as without events
