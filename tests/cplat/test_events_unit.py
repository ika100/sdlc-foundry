"""Unit tests of `events` (spec 282, t1): numbering under many writers, a failed write, pruning and a partial last line."""
from __future__ import annotations

import json
import multiprocessing
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import events


def _writer(home: str, n: int) -> None:
    os.environ["XDG_STATE_HOME"] = home
    for i in range(50):
        events.emit("run-ended", repo="o/r", ref=f"w{n}-{i}", run_kind="ship", outcome="done")


def _lines() -> list[dict]:
    return [json.loads(ln) for ln in events.path().read_text().splitlines()]


def _put(head_extra: dict, rows: list[dict]) -> None:
    head = {"schema": 1, "list": "ab" * 16, "created": "2026-01-01T00:00:00Z", "pruned_through": 0, "pruned_at": None, **head_extra}
    events.path().parent.mkdir(parents=True, exist_ok=True)
    events.path().write_text("".join(json.dumps(x) + "\n" for x in [head, *rows]))


def _row(seq: int, at: str) -> dict:
    return {"schema": 1, "kind": "run-ended", "list": "ab" * 16, "seq": seq, "at": at, "repo": "o/r", "ref": f"r{seq}",
            "run_kind": "ship", "outcome": "done"}


def test_20_processes_writing_50_events_leave_1000_consecutive_numbers():
    home = os.environ["XDG_STATE_HOME"]
    ctx = multiprocessing.get_context("spawn")
    procs = [ctx.Process(target=_writer, args=(home, n)) for n in range(20)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=300)
        assert p.exitcode == 0
    assert [e["seq"] for e in events.iter_after(0)] == list(range(1, 1001))


def test_a_read_only_events_dir_is_one_note_and_none(capsys):
    events.emit("run-ended", repo="o/r", ref="a", outcome="done")
    d = events.path().parent
    d.chmod(0o500)
    events.path().chmod(0o400)
    try:
        if os.access(events.path(), os.W_OK):
            pytest.skip("this process may write anywhere")
        capsys.readouterr()
        assert events.emit("run-ended", repo="o/r", ref="b", outcome="done") is None
        err = capsys.readouterr().err
        assert err.startswith("note: event not written: ") and len(err.strip().splitlines()) == 1
    finally:
        events.path().chmod(0o600)
        d.chmod(0o750)


def test_prune_keeps_the_id_and_sets_pruned_through(monkeypatch):
    old = (datetime.now(timezone.utc) - timedelta(days=events.KEEP_DAYS + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    new = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _put({}, [_row(1, old), _row(2, old), _row(3, new)])
    assert events.emit("run-ended", repo="o/r", ref="x", outcome="done") == 4
    head, *rows = _lines()
    assert head["list"] == "ab" * 16 and head["pruned_through"] == 2 and head["pruned_at"]
    assert [r["seq"] for r in rows] == [3, 4]
    list_id, newest, pruned, _ = events.snapshot()
    assert (list_id, newest, pruned) == ("ab" * 16, 4, 2)
    start, frm = events.start(f"{'ab' * 16}:1", follow=False)
    assert start["kind"] == "gap" and start["reason"] == "expired" and frm == 2


def test_prune_runs_at_most_once_an_hour():
    old = (datetime.now(timezone.utc) - timedelta(days=events.KEEP_DAYS + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _put({"pruned_at": now}, [_row(1, old)])
    assert events.emit("run-ended", repo="o/r", ref="x", outcome="done") == 2
    assert [r["seq"] for r in _lines()[1:]] == [1, 2]


def test_a_partial_last_line_is_not_read_and_is_cut_by_the_next_writer():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _put({}, [_row(1, now)])
    with open(events.path(), "a") as fh:
        fh.write('{"schema": 1, "kind": "run-ended", "li')
    assert [e["seq"] for e in events.iter_after(0)] == [1]
    assert events.snapshot()[1] == 1
    assert events.emit("run-ended", repo="o/r", ref="x", outcome="done") == 2
    assert [e["seq"] for e in events.iter_after(0)] == [1, 2]


def test_a_broken_header_moves_the_file_aside_and_starts_a_new_list():
    events.path().parent.mkdir(parents=True)
    events.path().write_text("not json\n")
    assert events.emit("run-ended", repo="o/r", ref="x", outcome="done") == 1
    assert list(events.path().parent.glob("events.jsonl.broken-*"))
    assert events.snapshot()[0] != "ab" * 16


def test_positions():
    assert events.parse_position(events.position("ab" * 16, 7)) == ("ab" * 16, 7)
    for bad in ("", "x:1", "ab" * 16, f"{'AB' * 16}:1", f"{'ab' * 16}:-1"):
        with pytest.raises(ValueError):
            events.parse_position(bad)


def test_start_decides_from_and_gaps():
    events.emit("run-ended", repo="o/r", ref="a", outcome="done")
    events.emit("run-ended", repo="o/r", ref="b", outcome="done")
    lid = events.snapshot()[0]
    assert events.start(None, follow=True) == ({"schema": 1, "kind": "start", "position": f"{lid}:2"}, 2)
    assert events.start(None, follow=False)[1] == 0
    assert events.start(f"{lid}:1", follow=True)[1] == 1
    other = events.start(f"{'cd' * 16}:1", follow=True)[0]
    assert (other["kind"], other["reason"]) == ("gap", "replaced")
    assert events.start(f"{lid}:9", follow=True)[0]["reason"] == "replaced"
    with pytest.raises(ValueError):
        events.start("bad", follow=True)


def test_merged_takes_the_repo_of_the_url_and_the_number(capsys):
    events.merged(Path("."), "https://github.com/acme/shop/pull/42")
    [e] = events.iter_after(0)
    assert (e["kind"], e["repo"], e["ref"], e["outcome"]) == ("pr-merged", "acme/shop", "42", "merged")
    events.merged(Path("."), "no number here")
    assert capsys.readouterr().err.startswith("note: event not written: ")
