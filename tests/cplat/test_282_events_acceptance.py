"""Spec 282 acceptance tests: reading the event list with `cplat events` (AC-282.1 to AC-282.5).

Contract: design.md "`cplat events`", "Lines on stdout", "Storage". Seams: `cplat.main(["events", ...])` in this process; the
follow runs on a scripted clock (`waits.now`, `waits.sleep`, see `support_282.Follow`), so a poll takes no real time; one test
starts the real process and watches the clock of the wall. Events are written through `events.emit` (imported inside the tests,
so each test fails for the behaviour that is missing) or, for a list the writers cannot make (another id, pruned events), by hand
in the format of design.md "Storage". The state home of each test is its own.
"""
import json
import os
import re
import select
import subprocess
import sys
import time
from pathlib import Path

import pytest

import support_282 as s
from test_headless import repo  # noqa: F401  (fixture: a git checkout)
from wait202_support import detached_dir
from waiting import budget, wait_for

CPLAT = Path(__file__).resolve().parents[2] / "scripts" / "cplat" / "cplat.py"
OTHER = "cd" * 16


@pytest.fixture()
def follow(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    return s.Follow(monkeypatch)


def three():
    """Three retained events from three writers."""
    s.emit("run-ended", repo="acme/shop-api", ref="run-1", run_kind="ship", outcome="done")
    s.emit("pr-merged", repo="acme/shop-api", ref="7", run_kind=None, outcome="merged")
    s.emit("drained", repo="acme/shop-web", ref=None, run_kind=None, outcome="done")


def no_wait(n, f):
    raise AssertionError("the command waited: it had to end at once")


# ---------------------------------------------------------------- AC-282.1: the follow

def test_a_follow_prints_start_and_then_each_new_event_in_order_within_5_seconds_ac_282_1(follow):  # AC-282.1
    import events
    s.emit(ref="old-1")
    s.emit(ref="old-2")
    lid = s.list_id()
    written = {}

    def hook(n, f):
        if n == 1:
            written[3] = f.t
            s.emit(ref="new-3")
            s.emit(ref="new-4")
            written[4] = f.t
        if n == 3:
            written[5] = f.t
            s.emit(ref="new-5")

    rc = follow.run("--timeout", "20", hook=hook)
    assert rc == 2 and "TIMEOUT:" in follow.err.getvalue()
    first = follow.lines[0]
    assert first["kind"] == "start" and first["position"] == f"{lid}:2"       # the current position
    assert [e["ref"] for e in follow.events] == ["new-3", "new-4", "new-5"]     # no older event; number order
    assert [e["seq"] for e in follow.events] == [3, 4, 5]
    assert events.POLL <= 5
    for seq in (3, 4, 5):
        assert follow.printed_at(seq) - written[seq] <= 5, seq


def test_a_follow_on_a_missing_list_starts_at_zero_and_prints_the_first_event_ac_282_1(follow):  # AC-282.1
    assert not s.list_file().exists()
    rc = follow.run("--timeout", "5", hook=lambda n, f: s.emit(ref="first") if n == 1 else None)
    first = follow.lines[0]
    assert first["kind"] == "start" and re.fullmatch(r"[0-9a-f]{32}:0", first["position"])
    assert [(e["seq"], e["ref"]) for e in follow.events] == [(1, "first")] and rc == 2


def test_the_real_process_prints_start_and_a_new_event_within_5_seconds_ac_282_1(tmp_path):  # AC-282.1
    s.emit(ref="before")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.Popen([sys.executable, str(CPLAT), "events", "--follow", "--timeout", "60"], cwd=tmp_path, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def line(limit):
        ready, _, _ = select.select([p.stdout], [], [], limit)
        assert ready, "no line within the limit"
        return json.loads(p.stdout.readline())

    try:
        start = line(30)
        assert start["kind"] == "start"
        wrote = time.monotonic()
        s.emit(ref="after")
        got = line(5)
        assert got["ref"] == "after" and time.monotonic() - wrote <= 5
        assert got["seq"] == 2
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
        p.stderr.close()


# ---------------------------------------------------------------- AC-282.2: what every line holds

def test_every_event_line_is_one_json_object_with_the_listed_fields_and_no_other_ac_282_2():  # AC-282.2
    s.emit("run-ended", repo="acme/shop-api", ref="run-1", run_kind="ship", outcome="escalated")
    s.emit("pr-merged", repo="acme/shop-api", ref="7", run_kind=None, outcome="merged")
    s.emit("drained", repo="acme/shop-web", ref=None, run_kind=None, outcome="done")
    s.emit("release-finished", repo=None, ref="v1.2.3", run_kind=None, outcome="failed")
    r = s.cli()
    assert r.rc == 0, r
    assert all(ln.strip().startswith("{") for ln in r.out.splitlines())
    events = r.events
    assert [e["seq"] for e in events] == [1, 2, 3, 4]
    for e in events:
        assert set(e) == s.EVENT_KEYS, e
        assert e["schema"] == 1 and type(e["schema"]) is int
        assert type(e["seq"]) is int and re.fullmatch(r"[0-9a-f]{32}", e["list"]) and s.AT.match(e["at"])
        assert e["kind"] in s.KINDS and isinstance(e["position"], str) and isinstance(e["outcome"], str)
        assert e["list"] == events[0]["list"] and e["position"] == f"{e['list']}:{e['seq']}"
    by = {e["kind"]: e for e in events}
    assert (by["run-ended"]["repo"], by["run-ended"]["ref"], by["run-ended"]["run_kind"], by["run-ended"]["outcome"]) == \
        ("acme/shop-api", "run-1", "ship", "escalated")
    assert (by["pr-merged"]["ref"], by["pr-merged"]["run_kind"]) == ("7", None)
    assert (by["drained"]["repo"], by["drained"]["ref"], by["drained"]["run_kind"]) == ("acme/shop-web", None, None)
    assert by["release-finished"]["repo"] is None and by["release-finished"]["ref"] == "v1.2.3"


def test_a_control_line_has_schema_kind_and_position_and_a_gap_has_a_reason_ac_282_2():  # AC-282.2
    three()
    start = s.cli().lines[0]
    assert set(start) == {"schema", "kind", "position"} and start["schema"] == 1 and start["kind"] == "start"
    assert re.fullmatch(r"[0-9a-f]{32}:\d+", start["position"])
    gap = s.cli("--after", f"{OTHER}:1").lines[0]
    assert set(gap) == {"schema", "kind", "position", "reason"} and gap["kind"] == "gap" and gap["schema"] == 1


def test_json_is_accepted_and_changes_nothing_ac_282_2():  # AC-282.2
    three()
    plain, with_json = s.cli(), s.cli("--json")
    assert plain.rc == with_json.rc == 0 and plain.out == with_json.out


# ---------------------------------------------------------------- AC-282.3: positions of two readers

def test_two_readers_each_get_the_events_after_their_own_position_ac_282_3():  # AC-282.3
    for i in range(1, 6):
        s.emit(ref=f"run-{i}")
    printed = s.cli().events
    pos = {e["seq"]: e["position"] for e in printed}
    a, b = pos[2], pos[4]
    first_b = s.cli("--after", b)                       # B reads first; it must not change what A gets
    first_a = s.cli("--after", a)
    again_b = s.cli("--after", b)
    assert first_a.rc == first_b.rc == 0
    assert first_a.lines[0]["kind"] == "start" and first_a.lines[0]["position"] == a
    assert [e["seq"] for e in first_a.events] == [3, 4, 5]
    assert first_b.lines[0]["kind"] == "start" and [e["seq"] for e in first_b.events] == [5]
    assert again_b.out == first_b.out                   # nothing was consumed by reading


def test_events_written_while_no_reader_ran_are_retained_for_a_later_reader_ac_282_3():  # AC-282.3
    s.emit(ref="run-1")
    pos = s.cli().events[0]["position"]
    for i in range(2, 5):
        s.emit(ref=f"run-{i}")
    r = s.cli("--after", pos)
    assert [e["ref"] for e in r.events] == ["run-2", "run-3", "run-4"] and r.rc == 0


def test_without_after_and_without_follow_all_retained_events_are_printed_and_it_exits_0_ac_282_3():  # AC-282.3
    three()
    r = s.cli()
    assert r.rc == 0 and r.lines[0]["kind"] == "start"
    assert [e["seq"] for e in r.events] == [1, 2, 3] and len(r.lines) == 4


def test_after_with_follow_prints_the_retained_events_and_then_goes_on_ac_282_3(follow):  # AC-282.3
    for i in range(1, 5):
        s.emit(ref=f"run-{i}")
    pos = s.cli().events[1]["position"]                  # after event 2

    def hook(n, f):
        if n == 1:
            s.emit(ref="run-5")

    rc = follow.run("--after", pos, "--follow", "--timeout", "5", hook=hook)
    assert follow.lines[0]["kind"] == "start" and follow.lines[0]["position"] == pos
    assert [e["seq"] for e in follow.events] == [3, 4, 5] and rc == 2


def test_the_filters_apply_to_the_retained_events_and_the_start_line_always_prints_ac_282_3():  # AC-282.3
    three()
    r = s.cli("--kind", "pr-merged")
    assert r.lines[0]["kind"] == "start" and [e["kind"] for e in r.events] == ["pr-merged"]
    r = s.cli("--repo", "acme/shop-web")
    assert [e["kind"] for e in r.events] == ["drained"]


# ---------------------------------------------------------------- AC-282.4: gaps

@pytest.mark.parametrize("flags", [(), ("--follow",)])
def test_a_position_of_another_list_is_a_replaced_gap_that_exits_3_at_once_ac_282_4(follow, flags):  # AC-282.4
    three()
    rc = follow.run("--after", f"{OTHER}:1", *flags, hook=no_wait, plain=True)
    first = follow.lines[0]
    assert rc == 3 and follow.calls == 0
    assert first["kind"] == "gap" and first["reason"] == "replaced"
    assert [e["seq"] for e in follow.events] == [1, 2, 3]                 # the retained events are printed


@pytest.mark.parametrize("flags", [(), ("--follow",)])
def test_a_number_above_the_newest_is_a_replaced_gap_ac_282_4(follow, flags):  # AC-282.4
    three()
    pos = f"{s.list_id()}:99"
    rc = follow.run("--after", pos, *flags, hook=no_wait, plain=True)
    assert rc == 3 and follow.calls == 0
    assert follow.lines[0]["kind"] == "gap" and follow.lines[0]["reason"] == "replaced"


@pytest.mark.parametrize("flags", [(), ("--follow",)])
def test_a_position_before_the_pruned_events_is_an_expired_gap_ac_282_4(follow, flags):  # AC-282.4
    s.write_list([s.stored(4), s.stored(5)], pruned_through=3)
    rc = follow.run("--after", f"{s.LIST}:1", *flags, hook=no_wait, plain=True)
    assert rc == 3 and follow.calls == 0
    assert follow.lines[0]["kind"] == "gap" and follow.lines[0]["reason"] == "expired"
    assert [e["seq"] for e in follow.events] == [4, 5]


def test_a_gap_prints_only_the_retained_events_that_match_the_filters_ac_282_4():  # AC-282.4
    s.write_list([s.stored(4, kind="pr-merged", run_kind=None, outcome="merged"), s.stored(5), s.stored(6, repo="acme/other")],
                 pruned_through=3)
    r = s.cli("--after", f"{s.LIST}:0", "--kind", "run-ended", "--repo", "acme/shop-api")
    assert r.rc == 3 and r.lines[0]["kind"] == "gap" and [e["seq"] for e in r.events] == [5]


def test_the_position_just_at_the_pruned_events_is_no_gap_ac_282_4():  # AC-282.4
    s.write_list([s.stored(4), s.stored(5)], pruned_through=3)
    r = s.cli("--after", f"{s.LIST}:3")
    assert r.rc == 0 and r.lines[0]["kind"] == "start" and [e["seq"] for e in r.events] == [4, 5]


def test_events_older_than_30_days_are_removed_by_the_next_writer_and_the_list_keeps_its_id_ac_282_4():  # AC-282.4
    s.write_list([s.stored(1, at=s.ago(days=40)), s.stored(2, at=s.ago(days=31)), s.stored(3, at=s.ago(days=1))])
    assert s.emit(ref="fresh") == 4                                             # numbers go on
    assert [e["seq"] for e in s.retained()] == [3, 4]
    assert s.list_id() == s.LIST
    assert s.cli("--after", f"{s.LIST}:1").lines[0]["reason"] == "expired"
    assert s.cli("--after", f"{s.LIST}:2").lines[0]["kind"] == "start"


def test_a_lost_and_recreated_list_gets_a_new_id_ac_282_4():  # AC-282.4
    three()
    old = s.list_id()
    s.list_file().unlink()
    s.emit(ref="after-loss")
    assert s.list_id() != old
    r = s.cli("--after", f"{old}:3")
    assert r.rc == 3 and r.lines[0]["reason"] == "replaced"


def test_a_list_with_an_unreadable_header_is_moved_aside_and_replaced_ac_282_4():  # AC-282.4
    three()
    old = s.list_id()
    s.list_file().write_text("this is not a header\n")
    assert s.emit(ref="after-damage") == 1
    assert list(s.list_file().parent.glob("events.jsonl.broken-*"))
    assert s.list_id() != old and s.cli("--after", f"{old}:1").lines[0]["reason"] == "replaced"


def test_a_running_follow_whose_list_is_replaced_says_so_within_5_seconds_ac_282_4(follow):  # AC-282.4
    three()
    old = s.list_id()
    wrote = {}

    def hook(n, f):
        if n == 1:
            s.list_file().unlink()
            s.emit(ref="in-new-list")
            wrote["at"] = f.t

    rc = follow.run("--timeout", "60", hook=hook)
    gaps = [ln for ln in follow.lines if ln["kind"] == "gap"]
    assert rc == 3 and len(gaps) == 1 and gaps[0]["reason"] == "replaced"
    assert gaps[0]["position"].split(":")[0] != old
    assert [e["ref"] for e in follow.events] == ["in-new-list"] and follow.events[0]["list"] == gaps[0]["position"].split(":")[0]
    t_gap = next(t for t, ln in follow.seen if ln["kind"] == "gap")
    assert t_gap - wrote["at"] <= 5


# ---------------------------------------------------------------- AC-282.5: filters, --once, timeout, usage errors, headless

def test_a_follow_with_kind_filters_prints_only_the_matching_events_ac_282_5(follow):  # AC-282.5
    def hook(n, f):
        if n == 1:
            s.emit("run-ended", ref="r1")
            s.emit("pr-merged", ref="7", run_kind=None, outcome="merged")
            s.emit("drained", ref=None, run_kind=None, outcome="done")
            s.emit("benchmark-finished", ref="b1", run_kind=None, outcome="done")

    follow.run("--kind", "run-ended", "--kind", "drained", "--timeout", "3", hook=hook)
    assert follow.lines[0]["kind"] == "start"
    assert [e["kind"] for e in follow.events] == ["run-ended", "drained"]


def test_a_follow_with_a_repo_filter_prints_only_that_repo_ac_282_5(follow):  # AC-282.5
    def hook(n, f):
        if n == 1:
            s.emit(repo="acme/shop-api", ref="a")
            s.emit(repo="acme/shop-web", ref="b")
            s.emit(repo=None, ref="c")

    follow.run("--repo", "acme/shop-web", "--timeout", "3", hook=hook)
    assert [e.get("ref") for e in follow.events] == ["b"]


def test_once_exits_0_right_after_the_first_event_a_follow_prints_ac_282_5(follow):  # AC-282.5
    def hook(n, f):
        if n == 1:
            s.emit("pr-merged", ref="7", run_kind=None, outcome="merged")        # no match
            s.emit(ref="first-match")
            s.emit(ref="second-match")

    rc = follow.run("--follow", "--once", "--kind", "run-ended", "--timeout", "30", hook=hook)
    assert rc == 0 and [e["ref"] for e in follow.events] == ["first-match"]


def test_once_without_follow_prints_one_event_and_exits_0_ac_282_5():  # AC-282.5
    three()
    r = s.cli("--once")
    assert r.rc == 0 and len(r.events) == 1 and r.events[0]["seq"] == 1


def test_a_timeout_prints_TIMEOUT_on_stderr_and_exits_2_ac_282_5(follow):  # AC-282.5
    s.emit(ref="old")
    rc = follow.run("--timeout", "7", "--kind", "drained", hook=lambda n, f: s.emit(ref="not-matching") if n == 2 else None)
    assert rc == 2
    assert [ln for ln in follow.err.getvalue().splitlines() if ln.startswith("TIMEOUT:")]
    assert [ln["kind"] for ln in follow.lines] == ["start"]
    assert 7 <= follow.t - 5000.0 <= 7 + 5


def test_the_default_timeout_is_540_seconds_ac_282_5(follow):  # AC-282.5
    rc = follow.run("--follow")
    assert rc == 2 and 540 <= follow.t - 5000.0 <= 545


@pytest.mark.parametrize("argv, allowed", [
    (["--kind", "nonsense"], ["run-ended", "drained", "pr-merged", "release-finished", "benchmark-finished"]),
    (["--after", "garbage"], ["position"]),
    (["--after", f"{OTHER}:x"], ["position"]),
    (["--follow", "--timeout", "0"], ["7200"]),
    (["--follow", "--timeout", "7201"], ["7200"]),
    (["--follow", "--timeout", "soon"], ["7200"]),
])
def test_a_usage_error_exits_1_names_the_allowed_values_and_prints_nothing_on_stdout_ac_282_5(argv, allowed):  # AC-282.5
    three()
    r = s.cli(*argv)
    assert r.rc == 1 and r.out == "", r
    assert all(word in r.err for word in allowed), r.err


def test_the_timeout_limits_1_and_7200_are_allowed_ac_282_5():  # AC-282.5
    three()
    assert s.cli("--timeout", "1").rc == 0 and s.cli("--timeout", "7200").rc == 0


def test_the_follow_is_a_wait_command_only_with_follow_ac_282_5(tmp_path, monkeypatch):  # AC-282.5
    import waitdetach
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CPLAT_HEADLESS", "1")
    assert waitdetach.wanted(["events", "--follow"]) is True
    assert waitdetach.wanted(["events", "--follow", "--kind", "drained", "--once"]) is True
    assert waitdetach.wanted(["events"]) is False
    assert waitdetach.wanted(["events", "--after", f"{OTHER}:1"]) is False
    assert waitdetach.command_of(["events", "--follow", "--kind", "drained"]).startswith("cplat events")


def test_a_follow_of_a_headless_session_outlives_it_and_records_its_result_ac_282_5(repo, monkeypatch):  # AC-282.5
    """The real mechanism of spec 202: under `cplat headless` the follow runs detached, survives the death of its caller and leaves
    its result (exit code and the lines it printed) for the next session."""
    import signal

    for name in ("CLAUDE_CODE_SESSION_ID", "CPLAT_SESSION_ID", "CPLAT_DISPATCH_RESULT", "CPLAT_DISPATCH_UNIT", "CPLAT_WAIT_CHILD"):
        monkeypatch.delenv(name, raising=False)
    env = {**os.environ, "CPLAT_HEADLESS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("CPLAT_WAIT_CHILD", None)
    caller = subprocess.Popen([sys.executable, str(CPLAT), "events", "--follow", "--once", "--timeout", "120"], cwd=repo, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    record = None
    try:
        wait_for(lambda: list(detached_dir(repo).glob("*.json")) if detached_dir(repo).is_dir() else None, budget(20),
                 what="the detached record of the follow")
        (record_file,) = [f for f in detached_dir(repo).glob("*.json") if not f.name.endswith(".result.json")]
        record = json.loads(record_file.read_text())
        assert record["command"].startswith("cplat events") and record["pid"] != caller.pid
        os.killpg(caller.pid, signal.SIGKILL)                      # the session's process group ends
        caller.wait(timeout=budget())
        assert os.getpgid(record["pid"]) == record["pid"]         # the follow leads its own group and still runs
        result_file = detached_dir(repo) / f"{record['id']}.result.json"
        # an event written before the follow has taken its start position is not printed: write until the result is there
        wait_for(lambda: (s.emit(ref="for-the-next-session"), result_file.is_file())[1], budget(30), what="the recorded result")
        result = json.loads(result_file.read_text())
        assert result["code"] == 0 and result["command"].startswith("cplat events")
        assert any("for-the-next-session" in ln for ln in result["tail"])
    finally:
        if caller.poll() is None:
            caller.kill()
        if caller.stdout:
            caller.stdout.close()
        if record:
            try:
                os.killpg(record["pid"], signal.SIGKILL)
            except OSError:
                pass


def test_a_follow_runs_as_a_marked_wait_so_that_the_stop_hook_sees_it_ac_282_5(monkeypatch, tmp_path):  # AC-282.5
    import waits
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.chdir(tmp_path)
    f = s.Follow(monkeypatch)
    live = []
    f.run("--timeout", "3", hook=lambda n, fo: live.append(waits.live(tmp_path)))
    assert live and all("cplat events --follow" in commands for commands in live)
    assert waits.live(tmp_path) == []                                          # the mark is gone with the wait
