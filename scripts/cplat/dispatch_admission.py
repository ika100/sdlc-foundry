"""The admission step of a remote claim (spec 265): an optional command that approves or declines a candidate.

`command` finds it (`--admit` or `$CPLAT_DISPATCH_ADMIT`); `ask` runs it with the request on stdin and turns its one JSON answer
into a `Verdict`, or raises `Failed` with the reason. No command approves every item without a value."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from core import PlatformError

ENV = "CPLAT_DISPATCH_ADMIT"
TIMEOUT = 120
VALUE_LIMIT = 4096


@dataclass(frozen=True)
class Verdict:
    admit: bool
    value: str | None = None
    issue: dict | None = None
    reason: str | None = None


class Failed(PlatformError):
    """The admission step did not give a usable answer."""


def command(flag: str | None) -> list[str] | None:
    text = flag or os.environ.get(ENV)
    parts = shlex.split(text) if text else []
    return parts or None


def run(cmd: list[str], stdin_text: str, cwd: Path, timeout: int) -> tuple[int, str]:
    """Seam: the exit code and stdout of the command; the first stderr line joins a non-zero exit."""
    try:
        done = subprocess.run(cmd, input=stdin_text, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired:
        raise Failed(f"timed out after {timeout} s") from None
    except OSError as exc:
        raise Failed(f"cannot run {cmd[0]}: {exc}") from None
    if done.returncode:
        lines = done.stderr.strip().splitlines()
        raise Failed(f"exit {done.returncode}: {lines[0] if lines else ''}".rstrip(": ").rstrip())
    return done.returncode, done.stdout


def ask(cmd: list[str] | None, request: dict, cwd: Path) -> Verdict:
    if cmd is None:
        return Verdict(True)
    _, out = run(cmd, json.dumps(request), cwd, TIMEOUT)
    try:
        answer = json.loads(out)
    except ValueError:
        raise Failed("answer is not a JSON object") from None
    if not isinstance(answer, dict):
        raise Failed("answer is not a JSON object")
    admit = answer.get("admit")
    if not isinstance(admit, bool):
        raise Failed("admit is not true or false")
    if not admit:
        reason = answer.get("reason")
        return Verdict(False, reason=reason if isinstance(reason, str) else None)
    value = answer.get("value")
    if value is not None and (not isinstance(value, str) or len(value) > VALUE_LIMIT):
        raise Failed(f"value is longer than {VALUE_LIMIT} characters" if isinstance(value, str) else "value is not a string")
    issue = answer.get("issue")
    if issue is not None and not (
        isinstance(issue, dict) and isinstance(issue.get("title"), str) and isinstance(issue.get("body"), str)
    ):
        raise Failed("issue needs a title and a body")
    if issue is not None:
        issue = {"title": issue["title"], "body": issue["body"]}
    return Verdict(True, value=value, issue=issue)
