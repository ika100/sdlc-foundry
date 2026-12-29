"""Spec 271 unit tests: the `watchdog:` policy keys, range checks and exact error lines."""
import pytest

import dispatch_policy as dp
from core import PlatformError

BASE = "budget:\n  tokens_per_day: 100\n"


def load(tmp_path, extra):
    (tmp_path / ".platform").mkdir(exist_ok=True)
    (tmp_path / ".platform" / "dispatch.yml").write_text(BASE + extra)
    return dp.load(tmp_path)


def test_defaults_and_defaulted_keys(tmp_path):
    pol = load(tmp_path, "")
    assert pol.values["watchdog"] == {"remind_after": "2h", "idle_after": "30m", "slow_factor": 2}
    assert {"watchdog.remind_after", "watchdog.idle_after", "watchdog.slow_factor"} <= set(dp.DEFAULTED_KEYS)
    assert {"watchdog.remind_after", "watchdog.idle_after", "watchdog.slow_factor"} <= set(pol.defaulted)


def test_a_valid_file_keeps_the_values_as_written_and_defaults_the_rest(tmp_path):
    pol = load(tmp_path, "watchdog:\n  remind_after: 90m\n  slow_factor: 3\n")
    assert pol.values["watchdog"] == {"remind_after": "90m", "idle_after": "30m", "slow_factor": 3}
    assert "watchdog.remind_after" not in pol.defaulted and "watchdog.idle_after" in pol.defaulted


@pytest.mark.parametrize("extra, line", [
    ("remind_after: 20m", "watchdog.remind_after: 20m is not allowed (allowed: a duration of at least 30m, like 2h or 90m)"),
    ("remind_after: 120", "watchdog.remind_after: 120 is not allowed (allowed: a duration of at least 30m, like 2h or 90m)"),
    ("idle_after: 5m", "watchdog.idle_after: 5m is not allowed (allowed: a duration of at least 10m, like 30m or 1h)"),
    ("slow_factor: 1.4", "watchdog.slow_factor: 1.4 is not allowed (allowed: a number >= 1.5)"),
    ("slow_factor: true", "watchdog.slow_factor: True is not allowed (allowed: a number >= 1.5)"),
    ("bogus: 1", "watchdog.bogus: unknown key (allowed: remind_after, idle_after, slow_factor)"),
])
def test_error_lines(tmp_path, extra, line):
    with pytest.raises(PlatformError) as e:
        load(tmp_path, "watchdog:\n  " + extra + "\n")
    assert str(e.value) == f".platform/dispatch.yml: {line}"
