"""Spec 265 (AC-265.6): the usage-limit end mode of `usagelimit.Pauser` and `headless.stop_of`."""
import datetime as dt

import headless
import usagelimit

NOW = dt.datetime(2026, 12, 22, 10, 0, 0)


def test_end_mode_ends_on_first_hit_with_reset(monkeypatch):
    monkeypatch.setenv(usagelimit.END_ENV, "1")
    reset = NOW + dt.timedelta(hours=2)
    pause = usagelimit.Pauser().pause(usagelimit.Hit(reset=reset), NOW)
    assert pause.seconds == 0 and pause.line == ""
    assert pause.stop == usagelimit.END_PREFIX + reset.astimezone().isoformat(timespec="seconds")


def test_end_mode_unknown_reset(monkeypatch):
    monkeypatch.setenv(usagelimit.END_ENV, "1")
    assert usagelimit.Pauser().pause(usagelimit.Hit(reset=None), NOW).stop == usagelimit.END_PREFIX + "unknown"


def test_without_the_variable_it_pauses(monkeypatch):
    monkeypatch.delenv(usagelimit.END_ENV, raising=False)
    pause = usagelimit.Pauser().pause(usagelimit.Hit(reset=NOW + dt.timedelta(hours=1)), NOW)
    assert pause.stop is None and pause.seconds > 0


def test_stop_of_maps_the_end_line():
    assert headless.stop_of("usage limit: resets at unknown", 1) == ("usage-limit", "abandoned")
    assert headless.stop_of("environment pause: usage limit resets at 2026-12-22 12:00", 1) == ("escalated", "escalated")
