"""Spec 262: render the stream-json output of a headless `claude -p` session into the run's log.

The log keeps what `--output-format text` wrote (the final answer as plain text, so the usage-limit detection and the last
message read it unchanged); a `rate_limit_event` line is recorded as a usage reading and is not logged.
"""
from __future__ import annotations

import json
from typing import IO

import usage_headless


class Renderer:
    """`feed(line)` per stdout line; writes to `fh` and flushes after each write. Never raises on a malformed line."""

    def __init__(self, fh: IO[str]) -> None:
        self.fh = fh

    def feed(self, line: str) -> None:
        text = line.rstrip("\r\n")
        obj = self._object(text)
        if obj is None and text.startswith('{"type"'):   # a broken stream event: nothing for the log, nothing to record
            return
        if obj is None:
            self._write(line if line.endswith("\n") else line + "\n")
            return
        kind = obj.get("type")
        if kind == "rate_limit_event":
            try:
                usage_headless.record_event(obj)
            except Exception:   # noqa: BLE001  (a reading never reaches the session: AC-262.3)
                pass
        elif kind == "result":
            result = obj.get("result")
            if isinstance(result, str):
                self._write(result + "\n")


    @staticmethod
    def _object(text: str) -> dict | None:
        """The line as a JSON object with a `type`, else None (written unchanged)."""
        if not text.startswith("{"):
            return None
        try:
            obj = json.loads(text)
        except ValueError:
            return None
        return obj if isinstance(obj, dict) and "type" in obj else None

    def _write(self, text: str) -> None:
        try:
            self.fh.write(text)
            self.fh.flush()
        except (OSError, ValueError):
            pass
