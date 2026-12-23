"""Spec 184: tell from a finished session whether it hit the usage limit, when it resets and how long the run waits.

  detect(output, seconds, ended) -> Hit | None   the last non-empty line is the limit message, or the session was silent and short
  Pauser().pause(hit, now) -> Pause              the wait before the next session, or `stop` once the pauses would pass the cap
  Pauser().resumed()                             a session that was no pause: the backoff starts again at 5 minutes

End mode (spec 265): with CPLAT_USAGE_LIMIT_END=1 the first hit ends the run (`stop` = `usage limit: resets at <time>`), so a
remote slot hands the unit back instead of waiting.

No sleeping here: the drivers (headless, ship) print the line and sleep. record(hit, ended) is the one writer
(spec 210): it hands a hit that carries a message to usage_readings, so the dispatcher holds starts until the reset.
"""
from __future__ import annotations

import datetime
import os
import re
import zoneinfo
from dataclasses import dataclass

QUICK_SECONDS = 60
BACKOFF_MINUTES = (5, 10, 20, 40, 60)
CAP_MINUTES = 360
GRACE_SECONDS = 60
STOP_PREFIX = "environment pause: usage limit resets at "
END_ENV = "CPLAT_USAGE_LIMIT_END"
END_PREFIX = "usage limit: resets at "

_TIME_FORMAT = "%Y-%m-%d %H:%M"
_MESSAGE = re.compile(r"usage limit|limit reached|hit your .*limit", re.IGNORECASE)
_UNIX = re.compile(r"\|\s*(\d{9,11})\s*$")
_RESETS = re.compile(
    r"resets\s+(?:at\s+)?(?:([A-Za-z]{3})[A-Za-z]*\.?\s+(\d{1,2}),?\s+(?:at\s+)?)?"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([^)]+)\))?",
    re.IGNORECASE,
)
_WEEKDAY = re.compile(
    r"resets\s+(?:at\s+)?(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+(?:at\s+)?"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([^)]+)\))?",
    re.IGNORECASE,
)
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


@dataclass(frozen=True)
class Hit:
    reset: datetime.datetime | None
    message: str | None = None


@dataclass(frozen=True)
class Pause:
    seconds: float
    line: str
    stop: str | None


def _zone(name: str | None) -> zoneinfo.ZoneInfo | None:
    if not name:
        return None
    try:
        return zoneinfo.ZoneInfo(name.strip())
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        return None


def _resets(match: re.Match[str], ended: datetime.datetime) -> datetime.datetime | None:
    month, day, hour_text, minute_text, meridiem, zone_name = match.groups()
    hour, minute = int(hour_text), int(minute_text or 0)
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem.lower() == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    zone = _zone(zone_name)
    if zone is not None:
        base = ended.astimezone().astimezone(zone).replace(tzinfo=None)
    else:
        base = ended
    try:
        if month:
            if month.lower() not in _MONTHS:
                return None
            number = _MONTHS.index(month.lower()) + 1
            moment = datetime.datetime(base.year, number, int(day), hour, minute)
            if moment < base:
                moment = moment.replace(year=base.year + 1)
        else:
            moment = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if moment < base:
                moment += datetime.timedelta(days=1)
    except ValueError:
        return None
    if zone is not None:
        return moment.replace(tzinfo=zone).astimezone().replace(tzinfo=None)
    return moment


def _weekday_resets(match: re.Match[str], ended: datetime.datetime) -> datetime.datetime | None:
    """`resets Mon 12:00am`: the next such weekday and time after `ended`."""
    day, hour_text, minute_text, meridiem, zone_name = match.groups()
    hour, minute = int(hour_text), int(minute_text or 0)
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem.lower() == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    zone = _zone(zone_name)
    base = ended.astimezone().astimezone(zone).replace(tzinfo=None) if zone is not None else ended
    ahead = (_WEEKDAYS.index(day.lower()) - base.weekday()) % 7
    moment = (base + datetime.timedelta(days=ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    if moment <= base:
        moment += datetime.timedelta(days=7)
    return moment.replace(tzinfo=zone).astimezone().replace(tzinfo=None) if zone is not None else moment


def detect(output: str, seconds: float, ended: datetime.datetime) -> Hit | None:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return Hit(reset=None) if seconds < QUICK_SECONDS else None
    last = lines[-1]
    if not _MESSAGE.search(last):
        return None
    unix = _UNIX.search(last)
    if unix:
        try:
            return Hit(reset=datetime.datetime.fromtimestamp(int(unix.group(1))), message=last)
        except (OverflowError, OSError, ValueError):
            return Hit(reset=None, message=last)
    weekday = _WEEKDAY.search(last)
    if weekday:
        return Hit(reset=_weekday_resets(weekday, ended), message=last)
    match = _RESETS.search(last)
    return Hit(reset=_resets(match, ended) if match else None, message=last)


def record(hit: Hit, ended: datetime.datetime) -> None:
    """Spec 210: write the hit to usage/limit.json; a silent short session has no message and records nothing. Never raises."""
    if not hit.message:
        return
    try:
        import usage_readings
        until = (hit.reset if hit.reset is not None else ended + datetime.timedelta(minutes=60)).timestamp()
        usage_readings.record_limit(until=until, reset_known=hit.reset is not None, message=hit.message[:300],
                                    at=ended.timestamp())
    except Exception:   # noqa: BLE001
        pass


class Pauser:
    """One per run: the pauses so far and the backoff position."""

    def __init__(self) -> None:
        self.total_seconds: float = 0.0
        self._tries = 0
        self._end = os.environ.get(END_ENV) == "1"

    def pause(self, hit: Hit, now: datetime.datetime) -> Pause:
        if self._end:
            when = hit.reset.astimezone().isoformat(timespec="seconds") if hit.reset is not None else "unknown"
            return Pause(seconds=0, line="", stop=END_PREFIX + when)
        if hit.reset is not None:
            wait = max(0.0, (hit.reset - now).total_seconds() + GRACE_SECONDS)
        else:
            wait = float(BACKOFF_MINUTES[min(self._tries, len(BACKOFF_MINUTES) - 1)] * 60)
        if self.total_seconds + wait > CAP_MINUTES * 60:
            when = hit.reset.strftime(_TIME_FORMAT) if hit.reset is not None else "unknown"
            return Pause(seconds=0, line="", stop=STOP_PREFIX + when)
        self.total_seconds += wait
        resume = now + datetime.timedelta(seconds=wait)
        if hit.reset is not None:
            line = f"paused: usage limit, resumes at {(hit.reset + datetime.timedelta(seconds=GRACE_SECONDS)):{_TIME_FORMAT}}"
        else:
            self._tries += 1
            line = f"paused: usage limit, next try at {resume:{_TIME_FORMAT}}"
        return Pause(seconds=wait, line=line, stop=None)

    def resumed(self) -> None:
        self._tries = 0
