"""The shared UNKNOWN verdict (spec 236, AC-236.1): a source that cannot be read is not a statement about the thing.

`gh_json` separates "the read failed" (`Unreadable`, after its retries: UNKNOWN, exit 3) from "the read worked and the thing
does not exist" (`NotFound`)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import ship
from core import PlatformError

UNKNOWN_EXIT = 3
SOURCE_TRIES = 3
NOT_FOUND = re.compile(r"HTTP 404|No commit found|HTTP 422|\b422\b")


class Unreadable(PlatformError):
    """A read that failed after its retries."""

    def __init__(self, what: str, reason: str):
        reason = (reason or "").strip().splitlines()[-1].strip() if (reason or "").strip() else "no answer"
        super().__init__(f"{what}: {reason}")
        self.what = what
        self.reason = reason


class NotFound(PlatformError):
    """The read worked and the thing does not exist."""


@dataclass(frozen=True)
class Unknown:
    what: str
    reason: str
    recheck: str

    def lines(self) -> list[str]:
        return [f"UNKNOWN: {self.what}: {self.reason}", f"Re-check: {self.recheck}"]

    def data(self) -> dict:
        return {"verdict": "unknown", "what": self.what, "reason": self.reason, "recheck": self.recheck}


def gh_json(args: list[str], *, cwd: Path, what: str) -> object:
    """The JSON answer of `gh <args>`; `NotFound` for a missing thing, `Unreadable` for any other failure."""
    key = " ".join(args[:2])
    ship.GH_ERRORS.pop(key, None)
    out = ship.gh(args, cwd=cwd, check=False)
    err = ship.GH_ERRORS.get(key, "")
    if err and NOT_FOUND.search(err):
        raise NotFound(f"{what}: {err.splitlines()[-1]}")
    if err:
        raise Unreadable(what, err)
    if not (out or "").strip():
        raise Unreadable(what, "empty answer")
    try:
        return json.loads(out)
    except ValueError as exc:
        raise Unreadable(what, f"the answer is not JSON ({exc})") from exc
