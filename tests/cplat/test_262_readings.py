"""Spec 262 acceptance tests: usage readings from headless runs (AC-262.1, AC-262.3).

Contract: design.md "Rate-limit event -> reading", "Headless session stream", "Agent calls". The modules are imported inside the tests,
so only these tests fail while they do not exist. The run output is fixture text printed by a fake `claude`: no subscription, no network.
"""
import datetime as dt
import io
import json

import pytest

from dispatch_world import world  # noqa: F401  (fixture)
from support_210 import M, ts, usage_dir, read_json, put_readings, window, reading
from support_262 import (HEADLESS, event, good_event, headless_point, lines, live_event_text, result_event, stream_claude)

NOW = float(ts(__import__("datetime").datetime(2026, 11, 10, 12, 0)))
H5, D7 = 3 * 3600, 3 * 86400


def _readings(w):
    return read_json(usage_dir(w) / "readings.json")


# ---------------- AC-262.1: the event becomes a reading ----------------

def test_a_rate_limit_event_gives_one_point_per_window_with_percent_reset_and_time_ac_262_1():  # AC-262.1
    import usage_headless
    found = usage_headless.points_of(good_event(NOW), NOW)
    assert set(found) == {"five_hour", "seven_day"}
    assert found["five_hour"] == {"at": NOW, "used": pytest.approx(42.0), "resets_at": NOW + H5, "origin": HEADLESS}
    assert found["seven_day"] == {"at": NOW, "used": pytest.approx(31.0), "resets_at": NOW + D7, "origin": HEADLESS}


def test_an_iso_reset_time_with_an_offset_is_accepted_ac_262_1():  # AC-262.1
    import datetime as dt

    import usage_headless
    resets = dt.datetime.fromtimestamp(NOW + H5, dt.timezone.utc).isoformat()
    found = usage_headless.points_of(event((0.5, resets)), NOW)
    assert found["five_hour"]["resets_at"] == pytest.approx(NOW + H5) and found["five_hour"]["used"] == pytest.approx(50.0)


def test_an_event_with_only_one_window_gives_only_that_point_ac_262_1():  # AC-262.1
    import usage_headless
    found = usage_headless.points_of(event(seven=(0.31, NOW + D7)), NOW)
    assert set(found) == {"seven_day"}


BAD_WINDOWS = [
    pytest.param(True, NOW + H5, id="bool-utilization"),
    pytest.param("0.4", NOW + H5, id="string-utilization"),
    pytest.param(1.5, NOW + H5, id="utilization-above-1"),
    pytest.param(-0.1, NOW + H5, id="utilization-below-0"),
    pytest.param(0.4, NOW - 60, id="reset-in-the-past"),
    pytest.param(0.4, (NOW + H5) * 1000, id="reset-in-milliseconds"),
    pytest.param(0.4, NOW + 6 * 3600 + 120, id="reset-beyond-the-window"),
    pytest.param(0.4, True, id="bool-reset"),
    pytest.param(0.4, "tomorrow", id="reset-not-a-time"),
    pytest.param(0.4, None, id="reset-missing"),
]


@pytest.mark.parametrize("util,resets", BAD_WINDOWS)
def test_a_window_with_a_bad_field_is_skipped_and_the_other_window_stays_ac_262_1_ac_262_3(util, resets):  # AC-262.1  AC-262.3
    import usage_headless
    found = usage_headless.points_of(event((util, resets), (0.31, NOW + D7)), NOW)
    assert set(found) == {"seven_day"}
    assert usage_headless.points_of(event((util, resets)), NOW) == {}


@pytest.mark.parametrize("doc", [None, "text", 7, [], {"type": "rate_limit_event"}, {"type": "rate_limit_event", "rate_limit_info": "x"},
                                 {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": []}},
                                 {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"five_hour": 3}}}])
def test_an_event_without_windows_gives_no_point_ac_262_1_ac_262_3(doc):  # AC-262.1  AC-262.3
    import usage_headless
    assert usage_headless.points_of(doc, NOW) == {}


def test_a_recorded_event_is_a_reading_the_next_plan_uses_ac_262_1(world):  # AC-262.1
    import usage_headless
    world.policy(slots=1, budget={"mode": "plan"})
    assert usage_headless.record_event(good_event(NOW), NOW) is True
    doc = _readings(world)
    assert doc["schema"] == 1
    assert doc["five_hour"]["last"] == {"at": NOW, "used": pytest.approx(42.0), "resets_at": NOW + H5, "origin": HEADLESS}
    assert doc["seven_day"]["last"]["used"] == pytest.approx(31.0) and doc["seven_day"]["last"]["origin"] == HEADLESS
    assert doc["five_hour"]["history"] and doc["seven_day"]["history"]
    p = world.plan()["plan"]
    assert p["source"] == "reading" and p["five_hour"]["used"] == pytest.approx(42.0) and p["seven_day"]["used"] == pytest.approx(31.0)


def test_an_event_with_one_window_leaves_the_other_windows_last_reading_ac_262_1(world):  # AC-262.1
    import usage_headless
    at = world.now - 10 * M
    put_readings(world, five=window(reading(at, 10, world.now + dt.timedelta(hours=2))), seven=window(reading(at, 30, world.now + dt.timedelta(days=3))))
    before = _readings(world)["seven_day"]
    assert usage_headless.record_event(event(five=(0.5, NOW + H5)), NOW) is True
    after = _readings(world)
    assert after["five_hour"]["last"]["used"] == pytest.approx(50.0) and after["five_hour"]["last"]["origin"] == HEADLESS
    assert after["seven_day"] == before


def test_a_headless_point_older_than_the_last_one_does_not_replace_it_ac_262_1_ac_262_2(world):  # AC-262.2  AC-262.1
    import usage_readings
    h3, d3 = dt.timedelta(hours=3), dt.timedelta(days=3)
    newer = headless_point(world.now - 1 * M, 20, world.now + h3)
    put_readings(world, five=window(newer), seven=window(headless_point(world.now - 1 * M, 20, world.now + d3)))
    older = {"five_hour": {"at": ts(world.now - 9 * M), "used": 99.0, "resets_at": ts(world.now + h3), "origin": HEADLESS}}
    usage_readings.record_points(older, HEADLESS)
    assert _readings(world)["five_hour"]["last"]["used"] == 20


def test_origin_of_names_the_writer_of_a_point_ac_262_2():  # AC-262.2
    import usage_readings
    assert usage_readings.origin_of({"at": 1, "used": 2, "resets_at": 3, "origin": "headless"}) == "headless"
    assert usage_readings.origin_of({"at": 1, "used": 2, "resets_at": 3}) == "statusline"
    assert usage_readings.origin_of(None) is None


def test_record_stream_reads_every_event_line_of_a_whole_output_ac_262_1(world):  # AC-262.1
    import usage_headless
    text = lines({"type": "system"}, "plain words", good_event(NOW, five=0.1, seven=0.2), result_event("hi"), "{not json",
                 event(five=(0.5, NOW + H5)))
    assert usage_headless.record_stream(text, NOW) == 3                       # 2 windows of the first event, 1 of the second
    assert _readings(world)["five_hour"]["last"]["used"] == pytest.approx(50.0)
    assert _readings(world)["seven_day"]["last"]["used"] == pytest.approx(20.0)


@pytest.mark.parametrize("doc", [None, "x", {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": 9}}}}])
def test_a_useless_event_writes_nothing_prints_nothing_and_raises_nothing_ac_262_1_ac_262_3(world, capsys, doc):  # AC-262.1  AC-262.3
    import usage_headless
    assert usage_headless.record_event(doc, NOW) is False
    assert usage_headless.record_stream("{broken\n" + lines(doc), NOW) == 0
    assert not (usage_dir(world) / "readings.json").exists()
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_an_unwritable_readings_file_is_no_error_ac_262_1_ac_262_3(world, capsys):  # AC-262.1  AC-262.3
    import usage_headless
    usage_dir(world).parent.mkdir(parents=True, exist_ok=True)
    usage_dir(world).write_text("a file where the folder should be")
    assert usage_headless.record_event(good_event(NOW), NOW) is False
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_the_sensor_clock_seam_dates_the_point_ac_262_1(world, monkeypatch):  # AC-262.1
    import usage_headless
    monkeypatch.setenv("CPLAT_SENSOR_NOW", str(NOW))
    assert usage_headless.record_event(good_event(NOW)) is True
    assert _readings(world)["five_hour"]["last"]["at"] == NOW


# ---------------- AC-262.1: the headless stream renderer ----------------

def _feed(*raw):
    import headless_stream
    log = io.StringIO()
    r = headless_stream.Renderer(log)
    for line in raw:
        r.feed(line if line.endswith("\n") else line + "\n")
    return log.getvalue()


def test_the_result_event_is_what_the_text_format_printed_ac_262_1():  # AC-262.1
    assert _feed(json.dumps(result_event("All done."))) == "All done.\n"


def test_other_events_are_dropped_and_non_events_pass_unchanged_ac_262_1():  # AC-262.1
    out = _feed(json.dumps({"type": "system", "subtype": "init"}), json.dumps({"type": "assistant", "message": {}}),
                "plain line", json.dumps([1, 2]), json.dumps({"no": "type"}), json.dumps({"type": "result", "result": None}),
                json.dumps(result_event("end")))
    assert out == 'plain line\n[1, 2]\n{"no": "type"}\nend\n'


def test_a_rate_limit_event_is_a_reading_and_not_in_the_log_ac_262_1(world, monkeypatch):  # AC-262.1
    monkeypatch.setenv("CPLAT_SENSOR_NOW", str(NOW))
    out = _feed(json.dumps(good_event(NOW)), json.dumps(result_event("ok")))
    assert out == "ok\n"
    assert _readings(world)["five_hour"]["last"]["used"] == pytest.approx(42.0)


def test_a_session_run_by_run_once_logs_text_and_records_the_reading_ac_262_1(world, tmp_path):  # AC-262.1
    import headless
    cmd = headless.claude_cmd("do it", None)
    assert cmd[cmd.index("--output-format") + 1] == "stream-json" and "--verbose" in cmd
    exe = stream_claude(tmp_path / "claude-stream", live_event_text() + lines({"type": "system"}, result_event("Shipped it.")),
                        live_events=True)
    log = tmp_path / "run.log"
    rc = headless.run_once([str(exe), "-p", "do it"], world.repo, log, 1)
    assert rc == 0
    text = log.read_text()
    assert "Shipped it.\n" in text and "rate_limit_event" not in text and '"type"' not in text
    doc = _readings(world)
    assert doc["five_hour"]["last"]["origin"] == HEADLESS and doc["five_hour"]["last"]["used"] == pytest.approx(42.0)
    assert doc["seven_day"]["last"]["used"] == pytest.approx(31.0)


def test_an_agent_call_records_the_reading_and_answers_from_the_result_event_ac_262_1(world, tmp_path, monkeypatch):  # AC-262.1
    import dispatch_agent
    exe = stream_claude(tmp_path / "claude-agent", live_event_text(five=0.6, seven=0.2)
                        + lines({"type": "system"}, result_event('{"verdict": "ok"}')), live_events=True)
    monkeypatch.setenv("CPLAT_CLAUDE", str(exe))
    text, tokens, cost, _model = dispatch_agent.ask("question", world.repo)
    assert text == '{"verdict": "ok"}' and tokens == 7 and cost == pytest.approx(0.01)
    doc = _readings(world)
    assert doc["five_hour"]["last"]["used"] == pytest.approx(60.0) and doc["five_hour"]["last"]["origin"] == HEADLESS


def test_an_agent_call_without_a_result_line_falls_back_to_one_json_document_ac_262_3(world, tmp_path, monkeypatch):  # AC-262.3
    import dispatch_agent
    argv = tmp_path / "argv.txt"
    exe = stream_claude(tmp_path / "claude-json", json.dumps(result_event("plain answer"), indent=2) + "\n", argv_log=argv)
    monkeypatch.setenv("CPLAT_CLAUDE", str(exe))
    assert dispatch_agent.ask("question", world.repo)[0] == "plain answer"
    assert not (usage_dir(world) / "readings.json").exists()


def test_an_agent_call_asks_for_the_stream_and_still_reads_a_document_ac_262_1(world, tmp_path, monkeypatch):  # AC-262.1
    import dispatch_agent
    argv = tmp_path / "argv.txt"
    exe = stream_claude(tmp_path / "claude-json", json.dumps(result_event("plain answer"), indent=2) + "\n", argv_log=argv)
    monkeypatch.setenv("CPLAT_CLAUDE", str(exe))
    assert dispatch_agent.ask("question", world.repo)[0] == "plain answer"
    assert "stream-json" in argv.read_text() and "--verbose" in argv.read_text()          # asked for the stream, still read the document


@pytest.mark.parametrize("stream", [
    pytest.param(lines({"type": "system"}, result_event("Shipped it.")), id="no-event"),
    pytest.param(lines(event((9, NOW + H5), (-1, NOW + D7)), result_event("Shipped it.")), id="out-of-range"),
    pytest.param(lines({"type": "rate_limit_event", "rate_limit_info": "x"}, "{broken", result_event("Shipped it.")), id="malformed"),
])
def test_a_stream_without_a_usable_event_ends_as_without_the_spec_ac_262_3(world, tmp_path, capsys, stream):  # AC-262.3
    import headless
    exe = stream_claude(tmp_path / "claude-stream", stream)
    log = tmp_path / "run.log"
    rc = headless.run_once([str(exe), "-p", "do it"], world.repo, log, 1)
    assert rc == 0
    assert not (usage_dir(world) / "readings.json").exists()
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


@pytest.mark.parametrize("stream", [
    pytest.param(lines({"type": "system"}, result_event("Shipped it.")), id="no-event"),
    pytest.param(lines(event((9, NOW + H5), (-1, NOW + D7)), result_event("Shipped it.")), id="out-of-range"),
    pytest.param(lines({"type": "rate_limit_event", "rate_limit_info": "x"}, "{broken", result_event("Shipped it.")), id="malformed"),
])
def test_a_stream_without_a_usable_event_logs_only_the_result_text_ac_262_1(world, tmp_path, stream):  # AC-262.1
    import headless
    exe = stream_claude(tmp_path / "claude-stream", stream)
    log = tmp_path / "run.log"
    assert headless.run_once([str(exe), "-p", "do it"], world.repo, log, 1) == 0
    text = log.read_text()
    assert "Shipped it.\n" in text and '"type"' not in text and "rate_limit_event" not in text


# ---------------- AC-262.3: no event, or a broken one, changes nothing (guard) ----------------

def test_a_run_whose_output_has_no_event_logs_it_unchanged_and_records_nothing_ac_262_3(world, tmp_path, capsys):  # AC-262.3
    import headless
    exe = stream_claude(tmp_path / "claude-text", "Shipped it.\nSecond line\n")
    log = tmp_path / "run.log"
    rc = headless.run_once([str(exe), "-p", "do it"], world.repo, log, 1)
    assert rc == 0 and log.read_text().endswith("Shipped it.\nSecond line\n")
    assert not (usage_dir(world) / "readings.json").exists()
    out = capsys.readouterr()
    assert "rate" not in out.out.lower() and "warn" not in (out.out + out.err).lower()
