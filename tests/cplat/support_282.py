"""Spec 282 support: what the acceptance tests of the local events share.

Everything here uses the public surface of the design: `cplat events` (through `cplat.main`), `events.emit` (imported inside
the functions, so a missing module fails the test that needs it and nothing else) and, where the design names it as the storage
contract ("Storage (internal, for the tests)"), the event list file under `$XDG_STATE_HOME/sdlc-foundry/events/`.

The state home of every test is its own (conftest `isolated_state_home`): the real state is never touched.

`Follow` runs `cplat events --follow` in this process on a scripted clock: `waits.now` and `waits.sleep` are the seams of the
poll, so a poll of one second takes no real time. Each poll calls the test's `hook(n, follow)` first, where a test writes events,
replaces the list or ends the run; the lines the command printed are collected at every poll with the fake time of the poll.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import os
import re
import shutil
from pathlib import Path

LIST = "ab" * 16
AT = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
KINDS = ("run-ended", "drained", "pr-merged", "release-finished", "benchmark-finished")
EVENT_KEYS = {"schema", "kind", "position", "list", "seq", "at", "repo", "ref", "run_kind", "outcome"}
CONTROL = ("start", "gap")
POLL_LIMIT = 400


def state_root() -> Path:
    return Path(os.environ["XDG_STATE_HOME"]) / "sdlc-foundry"


def list_file() -> Path:
    return state_root() / "events" / "events.jsonl"


def iso(when: dt.datetime) -> str:
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ago(**delta) -> str:
    return iso(dt.datetime.now(dt.timezone.utc) - dt.timedelta(**delta))


def stored(seq: int, *, list_id: str = LIST, kind: str = "run-ended", at: str | None = None, repo: str | None = "acme/shop-api",
           ref: str | None = None, run_kind: str | None = "ship", outcome: str = "done") -> dict:
    """An event as the design stores it (every printed key except `position`)."""
    return {"schema": 1, "kind": kind, "list": list_id, "seq": seq, "at": at or ago(hours=1), "repo": repo,
            "ref": ref if ref is not None else f"run-{seq}", "run_kind": run_kind, "outcome": outcome}


def write_list(events=(), *, list_id: str = LIST, pruned_through: int = 0) -> None:
    """Write the event list by hand, in the format of design.md "Storage"."""
    header = {"schema": 1, "list": list_id, "created": ago(days=1), "pruned_through": pruned_through, "pruned_at": None}
    f = list_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(x) + "\n" for x in [header, *events]))


def block_events() -> None:
    """Make the event list unwritable (a file stands where its directory belongs): also true for a process that may write anywhere."""
    d = state_root() / "events"
    d.parent.mkdir(parents=True, exist_ok=True)
    if d.is_dir():                                  # a run before it may have written its event already
        shutil.rmtree(d)
    d.write_text("in the way\n")


NOTE = "note: event not written: "


def parse(line: str) -> dict:
    """One printed line as an object; a line that is no JSON object is kept as `{"kind": "unparsed"}`, so that the assertion
    on the lines names the missing behaviour (a usage text where JSON lines belong) and no decoding error hides it."""
    try:
        doc = json.loads(line)
    except ValueError:
        doc = None
    return doc if isinstance(doc, dict) and "kind" in doc else {"kind": "unparsed", "text": line}


def notes(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.startswith(NOTE)]


class Out:
    def __init__(self, rc: int, out: str, err: str):
        self.rc, self.out, self.err = rc, out, err

    @property
    def lines(self) -> list[dict]:
        return [parse(ln) for ln in self.out.splitlines()]

    @property
    def events(self) -> list[dict]:
        return [ln for ln in self.lines if ln["kind"] not in CONTROL]

    def __repr__(self):
        return f"rc={self.rc}\n--- stdout\n{self.out}\n--- stderr\n{self.err}"


def cli(*argv: str) -> Out:
    """`cplat events <argv>` in this process; the follow needs `Follow`."""
    import cplat
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cplat.main(["events", *argv])
    return Out(rc, out.getvalue(), err.getvalue())


def retained() -> list[dict]:
    """Every retained event, read through the command."""
    r = cli()
    assert r.rc == 0, r
    return r.events


def list_id() -> str:
    first = cli().lines[0]
    return first["position"].split(":")[0]


def emit(kind: str = "run-ended", *, repo: str | None = "acme/shop-api", ref: str | None = "run-1", run_kind: str | None = "ship",
         outcome: str = "done") -> int | None:
    import events
    return events.emit(kind, repo=repo, ref=ref, run_kind=run_kind, outcome=outcome)


def where(kind: str, **match) -> list[dict]:
    """Retained events of `kind` whose fields equal `match`."""
    return [e for e in retained() if e["kind"] == kind and all(e.get(k) == v for k, v in match.items())]


class Follow:
    """`cplat events --follow ...` on a scripted clock (see the module text)."""

    def __init__(self, monkeypatch):
        import waits
        self.t = 5000.0
        self.calls = 0
        self.hook = None
        self.seen: list[tuple[float, dict]] = []
        self.out, self.err = io.StringIO(), io.StringIO()
        self._read = 0
        monkeypatch.setattr(waits, "now", lambda: self.t)
        monkeypatch.setattr(waits, "sleep", self._sleep)

    def _collect(self) -> None:
        text = self.out.getvalue()
        for ln in text[self._read:].splitlines():
            self.seen.append((self.t, parse(ln)))
        self._read = len(text)

    def _sleep(self, seconds: float) -> None:
        self.calls += 1
        self._collect()
        assert self.calls <= POLL_LIMIT, "the follow never ended"
        if self.hook:
            self.hook(self.calls, self)
        self.t += seconds

    def run(self, *argv: str, hook=None, plain: bool = False) -> int:
        """`cplat events --follow <argv>`; with `plain` the argv is passed as it is (the caller says whether it follows)."""
        import cplat
        self.hook = hook
        if not plain and "--follow" not in argv:
            argv = ("--follow", *argv)
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            rc = cplat.main(["events", *argv])
        self._collect()
        return rc

    @property
    def lines(self) -> list[dict]:
        return [ln for _, ln in self.seen]

    @property
    def events(self) -> list[dict]:
        return [ln for ln in self.lines if ln["kind"] not in CONTROL]

    def printed_at(self, seq: int) -> float:
        return next(t for t, ln in self.seen if ln.get("seq") == seq)
