"""Run records (spec 087, ADR-032): every run of the platform ends in one JSON line in a private run store.

Public API for the callers (ship, pr wait, headless, doctor) and for later specs (088-097):

  start(kind, repo=, spec=, mode=, resumes=, parent=) -> run_id     an in-progress record, local only
  phase / ci_round / rerun / event / set_section / add_to / filed    change it in place (never raise, print nothing)
  finish(run_id, outcome, escalation=, fields=)                      redact, buffer, flush; at most one stderr line
  followup(run_id, kind, data) -> warning | None                     a follow-up line of a finished run (spec 181)
  import_records(records) -> warning | None                          the records of a remote slot into this buffer (spec 265)
  person_answer(shown_at=, answered_at=, option=, refs=, minutes_total=)  one `person` follow-up per item answered (spec 192)
  dispatch_wait(repo, item, spec, reason, start, end)                one `dispatch-wait` follow-up, run_id `wait-<12 hex>` (spec 270)
  flush(budget=, strict=) -> FlushResult                           buffer (and pending filings) -> store
  store_status() / buffered_count() / pending_count()                for `cplat platform doctor`
  attach_point(repo) / link_parent(run_id)                           nested runs and headless parents
  current(repo_dir) -> run_id | None                                 the recorded run a command in repo_dir runs inside
  init(slug)                                                         create the private store repo

A run is only ever written once, at `finish`; the store is `$CPLAT_RUNS_REPO` (owner/name), reached through
`open_store()` (transport: runs_store). Without a reachable private store the line waits in a local buffer
(1000 records). Recording never raises into a caller and never changes an exit code or stdout. After a timeout or network
error a marker skips the store for 3 minutes, in this process and the next commands (#848); `runs flush` always tries.

  mutate(run_id, change) -> "ok"|"none"|"error" / current_run(repo) / mark_incomplete(run_id, section, problem)
                                                                     hooks for agent metrics (spec 089, runs_agents)

  cplat platform runs init <owner/name> | flush | report [--json] [--since DAYS] [--repo R]
              [--agents [--by-version] [--agent NAME] [--shape SHAPE] | --benchmarks] | report --pr <run-id> [--dir D]
  cplat platform runs begin <kind> [--spec S] [--budget KEY=VALUE] | phase <name> | gate <acceptance|security> <passed|failed> | end --outcome O
  cplat platform runs agent <event> ...                                       agent metrics of the current run (spec 089)
  cplat platform runs usage <run_id> | --session <id> [--json]                tokens and estimated cost per run (spec 099)
  cplat platform runs benchmark <quick-task|build|ship|spec-environments> [--reset-first] [--plugins DIR] fixed task on the sample repo (spec 099)
  cplat platform runs compare [--trial T | --confirm T | --check-reference | --report [ID]] --model M   plain, light and full setups on graded tasks (spec 291)
  cplat platform runs journey begin|stage|wait|pr|round|show|end ...         the stages of a journey run (spec 136)
  cplat platform runs review <run_id> [--again] [--model M] | --pending      transcript review of a failed run (spec 287)

Usage (spec 099, ADR-035): `start` registers the Claude Code session as a claim, `finish` adds the `usage` section
from the local transcripts (runs_usage) and fills missing `gates` of ship / build runs with "not run".
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import fcntl
import importlib
import json
import os
import re
import secrets
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

import core
import escalation_noise
import escalation_rules
import feedback
import runs_report
import runs_store
from core import PlatformError

SCHEMA = 1
KINDS = ("ship", "build", "headless", "pr-wait", "fleet", "retro", "product-ship", "fix")   # documentation; any valid kind works
OUTCOMES = ("done", "escalated", "failed", "abandoned")
CAUSES = ("platform", "code", "decision", "environment", "unknown")
GATES = ("acceptance", "security")
GATE_RESULTS = ("passed", "failed")
RERUN_REASONS = ("stale", "stuck", "transient")
FILED_RESULTS = ("new", "+1", "suppressed", "pending")
BUILD_MARKERS = ("build:tests", "build:implement", "build:qa", "build:verify", "build:docs", "build:image", "build:close", "build:pr")
UNIT_MARKERS = {"red-tests": "build:tests", "batch": "build:implement", "task": "build:implement"}
BUFFER_CAP = 1000
BUDGET_SECONDS = 20.0
SKIP_SECONDS = 180            # #848: after a timeout or network error the store is skipped this long, not waited on per record
BATCH = 200
MAX_TEXT = 500
RESERVED = {"schema", "run_id", "kind", "repo", "spec", "platform_version", "mode", "started_at", "ended_at", "phases",
            "ci_rounds", "reruns", "escalation", "filed", "outcome", "resumes", "parent", "usage", "gates"}
_FOLLOWUP_KEY = {"comparison-confirm": "task"}   # follow-up kind -> the data field that tells two lines of that kind apart (spec 291)
FILERS: dict[str, Callable[[dict, float], tuple[str, str]]] = {}   # name -> retry(entry, timeout) -> (url, result)

_KIND_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_SLUG_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
_MODULE_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_OFFLINE_RE = re.compile(r"timeout|timed out|internet connection|dial tcp|no such host|connection (refused|reset)|network",
                         re.IGNORECASE)
_announced: set[str] = set()   # skip markers this process has warned about: one warning per skip, not one per record
_IDENTIFIERS = {"run_id", "resumes", "parent", "repo", "spec", "platform_version", "started_at", "ended_at",
                "benchmark_of"}


def utcnow() -> datetime.datetime:   # tests replace this
    return datetime.datetime.now(datetime.timezone.utc)


def monotonic() -> float:            # tests replace this; shares runs_store's clock so call timeouts and budget agree
    return runs_store.monotonic()


def _iso(when: datetime.datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def state_dir() -> Path:
    env = os.environ.get("CPLAT_RUNS_DIR")
    if env:
        return Path(env)
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "sdlc-foundry" / "runs"


def configured_repo() -> str | None:
    slug = os.environ.get("CPLAT_RUNS_REPO", "").strip()
    return slug if _SLUG_RE.match(slug) else None


def open_store(slug: str) -> runs_store.Store:   # tests replace this
    return runs_store.GitHubStore(slug, cache_dir=state_dir() / "store-cache")   # #1225: unchanged days are not fetched again


def repo_slug(repo_dir: Path) -> str | None:
    """owner/name of origin, else the directory name. Never raises."""
    try:
        url = core.run(["git", "remote", "get-url", "origin"], cwd=repo_dir, check=False).stdout.strip()
        found = core.parse_remote(url)    # any GitHub host (#1348)
        if found:
            return found[1]
        return Path(repo_dir).resolve().name or None
    except Exception:  # noqa: BLE001
        return None


# ---------------- local state ----------------

@contextlib.contextmanager
def _locked() -> Iterator[None]:
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ".lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def _active_path(run_id: str) -> Path:
    return state_dir() / "active" / f"{run_id}.json"


def _read_active(run_id: str | None) -> dict | None:
    if not run_id or not re.fullmatch(r"[\w.-]+", run_id):
        return None
    try:
        return json.loads(_active_path(run_id).read_text())
    except (OSError, ValueError):
        return None


def _write_active(rec: dict) -> None:
    _atomic_write(_active_path(rec["run_id"]), json.dumps(rec, ensure_ascii=False))


def _skip_path() -> Path:
    return state_dir() / "store-skip.json"


def _skip_store(why: str) -> str:
    """Skip the store for SKIP_SECONDS after a timeout / network error `why`; returns the note for the warning. Never raises."""
    until = _iso(utcnow() + datetime.timedelta(seconds=SKIP_SECONDS))
    try:
        _atomic_write(_skip_path(), _dump({"until": until, "why": why}) + "\n")
    except Exception:  # noqa: BLE001
        pass
    _announced.add(f"{_skip_path()}|{until}")       # this record's warning already says it
    return f"{why}; skipping the store until {until[11:16]} UTC"


def _skipped() -> dict | None:
    """The active skip marker {"until", "why"}, else None (an expired or unreadable one counts as none)."""
    try:
        mark = json.loads(_skip_path().read_text())
        return mark if str(mark["until"]) > _iso(utcnow()) else None
    except Exception:  # noqa: BLE001
        return None


def _clear_skip() -> None:
    with contextlib.suppress(Exception):
        _skip_path().unlink(missing_ok=True)


def _announce(problem: str | None) -> bool:
    """False when the store is skipped and this process has already warned about that skip."""
    if problem != "skipped":
        return True
    key = f"{_skip_path()}|{(_skipped() or {}).get('until')}"
    if key in _announced:
        return False
    _announced.add(key)
    return True


def _read_lines(name: str) -> list[dict]:
    try:
        text = (state_dir() / name).read_text()
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _dump(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _key(item: dict) -> str:
    return item["run_id"] + "/" + item["signature"] if item.get("followup") else item["run_id"]


def _when(item: dict) -> str:
    return str(item.get("at") if item.get("followup") else item.get("ended_at") or "")


def _read_buffer() -> list[dict]:
    return [i for i in _read_lines("buffer.jsonl") if "run_id" in i and (not i.get("followup") or "signature" in i)]


def _write_buffer(items: list[dict]) -> None:
    _atomic_write(state_dir() / "buffer.jsonl", "".join(_dump(i) + "\n" for i in items))


def _buffer_add(item: dict) -> int:
    """Add (or replace by key) under the lock held by the caller; returns how many oldest lines the cap dropped."""
    items = [i for i in _read_buffer() if _key(i) != _key(item)] + [item]
    dropped = 0
    if len(items) > BUFFER_CAP:
        dropped = len(items) - BUFFER_CAP
        victims = {id(i) for i in sorted(items, key=_when)[:dropped]}
        items = [i for i in items if id(i) not in victims]
    _write_buffer(items)
    return dropped


def buffered_count() -> int:
    try:
        return len(_read_buffer())
    except Exception:  # noqa: BLE001
        return 0


_AUDIT_PLAIN = {"schema", "event_id", "at", "kind", "system", "environment", "component", "type", "id", "name", "repo", "number",
                "url", "run_id", "version", "previous", "signal", "level", "effective", "commit", "store", "hash", "undoes", "pr"}
_AUDIT_REQUIRED = ("event_id", "at", "kind", "actor")


def _scrub_audit(value, key: str = ""):
    if isinstance(value, dict):
        return {k: _scrub_audit(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_audit(v, key) for v in value]
    if isinstance(value, str) and key not in _AUDIT_PLAIN:
        return feedback.redact(value)
    return value


def _read_audit_buffer() -> list[dict]:
    return [i for i in _read_lines("audit-buffer.jsonl") if "event_id" in i and "at" in i]


def _write_audit_buffer(items: list[dict]) -> None:
    _atomic_write(state_dir() / "audit-buffer.jsonl", "".join(_dump(i) + "\n" for i in items))


def _flush_audit(store: runs_store.Store, deadline: float) -> None:
    """Write the buffered audit events (one commit per batch) and drop what was written; raises StoreError."""
    items = sorted(_read_audit_buffer(), key=lambda e: str(e["at"]))
    for i in range(0, len(items), BATCH):
        batch = items[i:i + BATCH]
        store.put({runs_store.audit_path(e): _dump(e) + "\n" for e in batch}, f"audit: {len(batch)} event(s)", deadline=deadline)
        ids = {e["event_id"] for e in batch}
        with _locked():
            _write_audit_buffer([x for x in _read_audit_buffer() if x["event_id"] not in ids])


def record_audit(event: dict) -> str | None:
    """Write an audit event to the run store at once; on any failure keep it in the local buffer.

    Returns None when it is in the store, else the reason it is only buffered. Never raises, never prints."""
    try:
        if not all(event.get(k) for k in _AUDIT_REQUIRED):
            return "audit event is incomplete"
        runs_store.audit_path(event)
        item = _scrub_audit(event)
        with _locked():
            _write_audit_buffer([x for x in _read_audit_buffer() if x["event_id"] != item["event_id"]] + [item])
        slug = configured_repo()
        if slug is None:
            return "no run store: CPLAT_RUNS_REPO is not set"
        if skip := _skipped():
            return f"audit event buffered locally: run store {slug} skipped until {skip['until'][11:16]} UTC after: {skip['why']}"
        deadline = monotonic() + BUDGET_SECONDS
        store = open_store(slug)
        if store.visibility(deadline=deadline) != "private":
            return f"run store {slug} is public"
        _clear_skip()
        _flush_audit(store, deadline)
        return None
    except runs_store.StoreUnreachable as e:
        return f"audit event buffered locally: {_skip_store(str(e)) if _OFFLINE_RE.search(str(e)) else e}"
    except Exception as e:  # noqa: BLE001  (recording never changes an exit code)
        return f"audit event buffered locally: {e}"


def _read_filings() -> list[dict]:
    return [e for e in _read_lines("filings.jsonl") if "run_id" in e and "signature" in e]


def _write_filings(entries: list[dict]) -> None:
    _atomic_write(state_dir() / "filings.jsonl", "".join(_dump(e) + "\n" for e in entries))


def pending_count() -> int:
    try:
        return len(_read_filings())
    except Exception:  # noqa: BLE001
        return 0


# ---------------- lifecycle ----------------

def start(kind: str, *, repo: str | None = None, spec: str | None = None, mode: str | None = None,
          resumes: str | None = None, parent: str | None = None, run_id: str | None = None,
          started_at: str | None = None, shape: str | None = None) -> str | None:
    """Create <dir>/active/<run_id>.json and return the run_id (None only if even that failed).

    mode defaults to "headless" when $CPLAT_HEADLESS is set, else "interactive"; parent defaults to $CPLAT_RUN_PARENT.
    run_id/started_at re-create the active record of a run the caller already knows. Calls link_parent(run_id)."""
    try:
        if not _KIND_RE.match(str(kind)):
            return None
        now = utcnow()
        run_id = run_id or f"{now:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"
        rec = {
            "schema": SCHEMA, "run_id": run_id, "kind": kind, "repo": repo, "spec": spec,
            "platform_version": core.platform_version(),
            "mode": mode or ("headless" if os.environ.get("CPLAT_HEADLESS") else "interactive"),
            "started_at": started_at or _iso(now), "ended_at": None, "phases": [], "ci_rounds": 0, "reruns": [],
            "escalation": None, "filed": [], "outcome": None, "resumes": resumes,
            "parent": parent or os.environ.get("CPLAT_RUN_PARENT") or None,
        }
        shape = shape or _cwd_shape()
        if shape:
            rec["shape"] = shape
        if os.environ.get("CPLAT_BENCHMARK"):
            rec["benchmark_of"] = os.environ["CPLAT_BENCHMARK"]
        with _locked():
            if _read_active(run_id) is None:
                _write_active(rec)
    except Exception:  # noqa: BLE001  (recording never changes a run)
        return None
    link_parent(run_id)
    _register_claim(kind, run_id, rec["started_at"])
    return run_id


def _cwd_shape() -> str | None:
    """The shape of the repo the current directory is in; None when unknown."""
    try:
        import spec
        top = core.run(["git", "rev-parse", "--show-toplevel"], cwd=Path.cwd(), check=False).stdout.strip()
        return spec.repo_shape(Path(top)) if top else None
    except Exception:  # noqa: BLE001
        return None


def _register_claim(kind: str, run_id: str, started_at: str) -> None:
    """Spec 099: claim the Claude Code session this run was started in. Never raises."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    if not session or kind in ("headless", "benchmark"):
        return
    try:
        import runs_usage
        cwd = Path.cwd()
        top = core.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, check=False).stdout.strip()
        runs_usage.register(run_id, mode="claim", session=session, started_at=started_at, dir=top or str(cwd))
    except Exception:  # noqa: BLE001
        pass


def link_parent(run_id: str | None) -> None:
    """If $CPLAT_RUN_PARENT is set: set this run's parent, add run_id to the parent's `ships` (once), and if
    $CPLAT_HEADLESS is set, set this run's mode to "headless"."""
    parent = os.environ.get("CPLAT_RUN_PARENT")
    if not parent or not run_id:
        return
    try:
        with _locked():
            rec = _read_active(run_id)
            if rec is not None:
                rec["parent"] = parent
                if os.environ.get("CPLAT_HEADLESS"):
                    rec["mode"] = "headless"
                _write_active(rec)
            par = _read_active(parent)
            if par is not None and parent != run_id:
                ships = par.setdefault("ships", [])
                if run_id not in ships:
                    ships.append(run_id)
                    _write_active(par)
    except Exception:  # noqa: BLE001
        pass


def active(run_id: str | None) -> dict | None:
    """A copy of the in-progress record."""
    try:
        return _read_active(run_id)
    except Exception:  # noqa: BLE001
        return None


def attach_point(repo_dir: Path) -> str | None:
    """run_id of the repo's ship run when it is unfinished (phase != done, not escalated) and has a run_id."""
    try:
        common = core.git_dir(Path(repo_dir))
        if common is None:
            return None
        st = json.loads((common / "cplat-ship.json").read_text())
        if st.get("phase") == "done" or st.get("escalated") or not st.get("run_id"):
            return None
        return st["run_id"]
    except Exception:  # noqa: BLE001
        return None


def current(repo_dir: Path) -> str | None:
    """The recorded run a command in repo_dir runs inside (spec 088), or None.

    Candidates in order: the repo's ship run, the `cplat platform runs begin` pointer, $CPLAT_RUN_PARENT. The first one with an
    active record wins. Never raises."""
    try:
        candidates: list[str | None] = [attach_point(repo_dir)]
        try:
            pointer = _read_pointer(_pointer(Path(repo_dir)))
            candidates.append((pointer or {}).get("run_id"))
        except Exception:  # noqa: BLE001
            pass
        candidates.append(os.environ.get("CPLAT_RUN_PARENT"))
        for rid in candidates:
            if rid and active(rid) is not None:
                return rid
    except Exception:  # noqa: BLE001
        pass
    return None


def _suppressed_note(url: str | None) -> str | None:
    m = re.search(r"(\d+)\D*$", url or "")
    return f"suppressed by #{m.group(1)}" if m else None


def mutate(run_id: str | None, change: Callable[[dict], None]) -> str:
    """Apply `change` to the active record under the lock: "ok" | "none" (no run_id, unknown or finished: no-op) |
    "error" (change or write raised; nothing written). Never raises."""
    if not run_id:
        return "none"
    try:
        with _locked():
            rec = _read_active(run_id)
            if rec is None:
                return "none"
            change(rec)
            _write_active(rec)
        return "ok"
    except Exception:  # noqa: BLE001
        return "error"


def _mutate(run_id: str | None, change: Callable[[dict], None]) -> None:
    mutate(run_id, change)


def current_run(repo_dir: Path) -> str | None:
    """run_id of the pointer `<git dir>/cplat-run.json` when that run is still active, else attach_point."""
    try:
        rid = (_read_pointer(_pointer(Path(repo_dir))) or {}).get("run_id")
        if rid and _read_active(rid) is not None:
            return rid
        return attach_point(Path(repo_dir))
    except Exception:  # noqa: BLE001
        return None


MAX_PROBLEMS = 10


def _add_problem(rec: dict, section: str, problem: str) -> None:
    sec = rec.get(section)
    if not isinstance(sec, dict):
        sec = rec[section] = {"schema": 1, "complete": False, "measured": [], "problems": []}
    sec["complete"] = False
    problems = sec.setdefault("problems", [])
    if problem not in problems and len(problems) < MAX_PROBLEMS:
        problems.append(problem)


def _incomplete_path(run_id: str) -> Path:
    return state_dir() / "active" / f"{run_id}.incomplete.jsonl"


def mark_incomplete(run_id: str | None, section: str, problem: str) -> None:
    """Note on the side file (plain append) and in the active record that `section` is incomplete. Never raises."""
    try:
        if not run_id or not re.fullmatch(r"[\w.-]+", run_id):
            return
        path = _incomplete_path(run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps({"section": section, "problem": problem}) + "\n")
        mutate(run_id, lambda rec: _add_problem(rec, section, problem))
    except Exception:  # noqa: BLE001
        pass


def _merge_incomplete(rec: dict) -> None:
    try:
        lines = _incomplete_path(rec["run_id"]).read_text().splitlines()
    except OSError:
        return
    for line in lines:
        try:
            obj = json.loads(line)
            _add_problem(rec, str(obj["section"]), str(obj["problem"]))
        except Exception:  # noqa: BLE001
            continue


def phase(run_id: str | None, name: str) -> None:
    """Open phase `name`. No-op when the open phase of the same level already has that name. Level = name.count(":").
    Opening a phase closes the open phase of its level and every deeper one."""
    def change(rec: dict) -> None:
        if name in BUILD_MARKERS:   # spec 211: a build marker is set once and only forward
            seen = {p["name"] for p in rec["phases"]}
            if any(m in seen for m in BUILD_MARKERS[BUILD_MARKERS.index(name):]):
                return
        level, now = str(name).count(":"), _iso(utcnow())
        open_ones = [p for p in rec["phases"] if p.get("ended_at") is None]
        if any(p["name"] == name and p["name"].count(":") == level for p in open_ones):
            return
        for p in open_ones:
            if p["name"].count(":") >= level:
                p["ended_at"] = now
        rec["phases"].append({"name": str(name), "started_at": now, "ended_at": None})
    _mutate(run_id, change)


def mark(repo_dir: Path, name: str) -> None:
    """Set build marker `name` on the repo's current run. Never raises."""
    try:
        phase(current_run(Path(repo_dir)), name)
    except Exception:  # noqa: BLE001
        pass


def unit_started(repo_dir: Path, unit: str | None) -> None:
    """Set the marker of the unit kind `unit` (`red-tests`, `batch:..`, `task:..`) that starts. Never raises."""
    try:
        marker = UNIT_MARKERS.get(str(unit or "").split(":", 1)[0])
        if marker:
            mark(repo_dir, marker)
    except Exception:  # noqa: BLE001
        pass


def build_run(repo_dir: Path) -> str | None:
    """Run id of the repo's pointer run when it is an active `build` run (attached or not), else None."""
    try:
        pointer = _read_pointer(_pointer(Path(repo_dir))) or {}
        rid = pointer.get("run_id")
        rec = _read_active(rid) if rid else None
        return rid if rec is not None and pointer.get("kind") == "build" else None
    except Exception:  # noqa: BLE001
        return None


def record_gate(repo_dir: Path, gate: str, result: str) -> bool:
    """`runs gate <gate> <result>` as a function (#869, spec 211): set gates[gate] on the pointer's run and the budget stage
    of the same name; mark the phase. False without a pointer run. Never raises."""
    try:
        current = _read_pointer(_pointer(Path(repo_dir)))
        if not current:
            return False
        rid = current.get("run_id")
        _mutate(rid, lambda rec: rec.setdefault("gates", {}).__setitem__(gate, result))
        _record_stage(Path(repo_dir), gate, result)
        marker = {"acceptance": "build:qa", "security": "build:verify"}.get(gate)
        if marker:
            phase(rid, marker)
        return True
    except Exception:  # noqa: BLE001
        return False


def ci_round(run_id: str | None) -> None:
    _mutate(run_id, lambda rec: rec.__setitem__("ci_rounds", int(rec.get("ci_rounds") or 0) + 1))


def rerun(run_id: str | None, check: str, reason: str) -> None:
    if reason in RERUN_REASONS:
        _mutate(run_id, lambda rec: rec["reruns"].append({"check": check, "reason": reason}))


def event(run_id: str | None, section: str, key: str, data: dict) -> None:
    """Upsert into list `section` the object with "id" == key (a known key is updated in place)."""
    def change(rec: dict) -> None:
        if section in RESERVED:
            return
        items = rec.setdefault(section, [])
        for item in items:
            if isinstance(item, dict) and item.get("id") == key:
                item.update(data)
                return
        items.append({"id": key, **data})
    _mutate(run_id, change)


def set_section(run_id: str | None, name: str, value) -> None:
    if name not in RESERVED:
        _mutate(run_id, lambda rec: rec.__setitem__(name, value))


def add_to(run_id: str | None, name: str, item, *, unique: bool = False) -> None:
    def change(rec: dict) -> None:
        if name in RESERVED:
            return
        items = rec.setdefault(name, [])
        if not (unique and item in items):
            items.append(item)
    _mutate(run_id, change)


def filed(run_id: str | None, signature: str, url: str | None, result: str, *, filer: str | None = None,
          payload: dict | None = None) -> None:
    """Upsert `filed` by signature. A "pending" result also upserts (run_id, signature) into filings.jsonl."""
    if result not in FILED_RESULTS:
        return

    def change(rec: dict) -> None:
        entry = {"signature": signature, "url": url, "result": result}
        # 087's own contract has no note; a filer (088) asks for it by naming itself
        if result == "suppressed" and filer and _suppressed_note(url):
            entry["note"] = _suppressed_note(url)
        for i, f in enumerate(rec["filed"]):
            if f.get("signature") == signature:
                rec["filed"][i] = entry
                break
        else:
            rec["filed"].append(entry)
        others = [e for e in _read_filings() if (e["run_id"], e["signature"]) != (rec["run_id"], signature)]
        if result == "pending":
            others.append({"run_id": rec["run_id"], "signature": signature, "filer": filer, "payload": payload or {},
                           "since": _iso(utcnow())})
        _write_filings(others)
    _mutate(run_id, change)


# ---------------- finish ----------------

def _scrub(value, chain: tuple[str, ...] = ()):
    if isinstance(value, dict):
        return {k: _scrub(v, chain + (k,) if isinstance(k, str) else chain) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v, chain) for v in value]
    if isinstance(value, str):
        if chain[:2] == ("usage", "sessions"):
            return value
        if chain and (chain[0] in _IDENTIFIERS or chain == ("ships",) or (chain[0] == "phases" and chain[-1] in ("started_at", "ended_at"))
                      or chain == ("filed", "url")):
            return value
        if chain in (("agents", "events", "spec"), ("replans", "spec")):
            return value
        if chain == ("deferred_test_refusals", "proposal") and re.fullmatch(r"[A-Za-z0-9+/=]*", value):
            return value    # spec 296: the kept proposal is base64 of zlib; redaction would cut it and no run could decode it
        return feedback.redact(value)[:MAX_TEXT]
    return value


def _warning(why: str, buffered: int, dropped: int) -> str:
    extra = f"; {dropped} oldest dropped (the buffer keeps {BUFFER_CAP})" if dropped else ""
    return f"WARNING: run record buffered locally ({why}); {buffered} record(s) buffered{extra}"


def _buffer_followups(items: list[dict]) -> str | None:
    dropped = 0
    t0 = monotonic()
    try:
        with _locked():
            for item in items:
                dropped += _buffer_add(item)
    except Exception as e:  # noqa: BLE001
        return _emit(_warning(f"recording failed: {type(e).__name__}: {e}", buffered_count(), dropped))
    problem = None
    try:
        res = flush(budget=max(0.0, BUDGET_SECONDS - (monotonic() - t0)))
        why, problem = res.detail, res.problem
    except Exception as e:  # noqa: BLE001
        why = f"recording failed: {type(e).__name__}: {e}"
    keys = {_key(i) for i in items}
    if any(_key(i) in keys for i in _safe_buffer()) or dropped:
        line = _warning(why or "recording failed: record not written", buffered_count(), dropped)
        return _emit(line) if dropped or _announce(problem) else line
    return None


def followup(run_id: str, kind: str, data: dict) -> str | None:
    """Buffer a follow-up line of `kind` for `run_id` (signature = kind; a re-write replaces it) and flush.

    Returns the warning line when it stays buffered, else None. Never raises."""
    keyed = _FOLLOWUP_KEY.get(kind)    # one line per `keyed` value: the confirmations of three tasks of one comparison do not replace each other
    signature = f"{kind}:{data[keyed]}" if keyed and keyed in data else kind
    return _buffer_followups([{"schema": SCHEMA, "followup": kind, "signature": signature, "run_id": run_id, "at": _iso(utcnow()), **data}])


def deferred_followup(run_id: str | None, file: str, status: str, reason: str, ref: str) -> str | None:
    """Buffer the follow-up line of a deferred test approval's status change (spec 239); the report folds it in. A deferral
    made outside a run has no run_id and no line. Never raises."""
    if not run_id:
        return None
    return _buffer_followups([{"schema": SCHEMA, "followup": "deferred-test-approval", "signature": f"deferred:{file}",
                               "run_id": run_id, "at": _iso(utcnow()), "file": file, "status": status, "reason": reason, "ref": ref}])


def correction_followup(run_id: str | None, cid: str, status: str, reason: str) -> str | None:
    """Buffer the follow-up line of a spec correction's status change (spec 269); the report folds it in. A correction made
    outside a run has no run_id and no line. Never raises."""
    if not run_id:
        return None
    return _buffer_followups([{"schema": SCHEMA, "followup": "spec-correction", "signature": f"correction:{cid}",
                               "run_id": run_id, "at": _iso(utcnow()), "id": cid, "status": status, "reason": reason}])


def frozen_answer_followup(run_id: str | None, repo: str | None, spec: str, file: str, sha256: str, verdict: str) -> str | None:
    """Buffer the follow-up line of a person's answer to a frozen-test question (spec 296); the report counts rejections from
    it. A question without a run has no line. Never raises."""
    if not run_id:
        return None
    return _buffer_followups([{"schema": SCHEMA, "followup": "frozen-test-answer", "signature": f"frozen-answer:{file}:{sha256}",
                               "run_id": run_id, "at": _iso(utcnow()), "repo": repo, "spec": spec, "file": file,
                               "sha256": sha256, "verdict": verdict}])


def code_scanning_followup(run_id: str | None, slug: str, number: int, at: str) -> str | None:
    """Buffer the follow-up line of an alert reopened after its run finished (spec 241); the report folds it in. Never raises."""
    if not run_id:
        return None
    return _buffer_followups([{"schema": SCHEMA, "followup": "code-scanning-reopened", "signature": f"code-scanning-reopened:{slug}#{number}",
                               "run_id": run_id, "at": at, "repo": slug, "number": number}])


PERSON_MAX_MINUTES = 10.0


def person_answer(*, shown_at: str, answered_at: str, option: str, refs: list[tuple[str, str, str]],
                  minutes_total: float) -> str | None:
    """One `person` follow-up per ref `(kind, repo, id)` (kind `spec` or `issue`): one question, an even share of the
    minutes (the total capped at 10), each with a fresh run_id (spec 192, AC-192.10). Same warning contract as `followup`."""
    if not refs:
        return None
    each = round(min(max(float(minutes_total), 0.0), PERSON_MAX_MINUTES) / len(refs), 2)
    items = [{"schema": SCHEMA, "followup": "person", "signature": "person", "run_id": f"person-{secrets.token_hex(6)}",
              "at": answered_at, "shown_at": shown_at, "repo": repo, "spec": ident if kind == "spec" else None,
              "issue": int(ident) if kind == "issue" else None, "option": option, "questions": 1, "minutes": each}
             for kind, repo, ident in refs]
    return _buffer_followups(items)


def _utc_z(when: datetime.datetime | str) -> str:
    """A UTC `Z` stamp of a datetime or ISO string; a naive one is local time."""
    if isinstance(when, str):
        when = datetime.datetime.fromisoformat(when.replace("Z", "+00:00"))
    return _iso(when.astimezone(datetime.timezone.utc))


def dispatch_wait(repo: str, item: str, spec: str | None, reason: str, start: datetime.datetime | str,
                  end: datetime.datetime | str) -> str | None:
    """One `dispatch-wait` follow-up: a ready item held as `ship-busy` or `overlaps` from `start` to `end` (spec 270,
    AC-270.9), with a fresh run_id. Same warning contract as `person_answer`."""
    try:
        data = {"repo": repo, "item": item, "spec": spec, "reason": reason, "from": _utc_z(start), "to": _utc_z(end)}
    except Exception as e:  # noqa: BLE001
        return _emit(_warning(f"recording failed: {type(e).__name__}: {e}", buffered_count(), 0))
    return _buffer_followups([{"schema": SCHEMA, "followup": "dispatch-wait", "signature": "dispatch-wait",
                               "run_id": f"wait-{secrets.token_hex(6)}", "at": _iso(utcnow()), **data}])


def _end_event(rec: dict) -> None:
    """Write the local event of a finished run (spec 282); a run inside a benchmark and a wait write none. Never raises."""
    try:
        if rec.get("benchmark_of") or rec.get("kind") in ("wait", "pr-wait"):
            return
        events = importlib.import_module("events")
        if rec.get("kind") == "benchmark":
            events.emit("benchmark-finished", repo=rec.get("repo"), ref=rec.get("run_id"),
                        outcome="done" if rec.get("outcome") == "done" else "failed")
        else:
            events.emit("run-ended", repo=rec.get("repo"), ref=rec.get("run_id"),
                        run_kind=rec.get("kind"), outcome=str(rec.get("outcome")))
    except Exception:  # noqa: BLE001
        pass


def finish(run_id: str | None, outcome: str, *, escalation: dict | None = None, fields: dict | None = None) -> str | None:
    """End the run: close open phases, set ended_at/outcome/escalation (+ `fields`), redact, buffer, flush.

    Returns and prints (stderr) the one warning line when this record is still in the buffer afterwards or records
    were dropped; otherwise None. Never raises."""
    if not run_id:
        return None
    dropped = 0
    now = _iso(utcnow())
    usage = _collect_usage(run_id, now)
    _add_otel(run_id, usage)
    _budget_closed(run_id, usage, outcome)
    t0 = monotonic()
    try:
        with _locked():
            rec = _read_active(run_id)
            if rec is None:
                return None
            for p in rec["phases"]:
                if p.get("ended_at") is None:
                    p["ended_at"] = now
            rec["ended_at"] = now
            rec["outcome"] = outcome if outcome in OUTCOMES else "failed"
            if escalation is not None:
                last = escalation_noise.last_escalated(rec.get("escalated_children"))
                reason = escalation_noise.clean(str(escalation.get("reason", "")), str((last or {}).get("reason") or "") or None)
                res = escalation_rules.resolve(escalation.get("cause"), reason)
                rec["escalation"] = {"reason": reason, "cause": res.cause, "cause_source": res.source}
                if res.rule:
                    rec["escalation"]["rule"] = res.rule
                probe, probe_at = escalation.get("probe"), escalation.get("probe_at")
                if isinstance(probe, str) and isinstance(probe_at, str) and escalation_rules.refusal(res, reason):
                    rec["escalation"]["probe"], rec["escalation"]["probe_at"] = probe, probe_at   # AC-297.8
                if escalation.get("run"):    # a dispatcher unit names the escalated ship run it served (spec 167)
                    rec["escalation"]["run"] = str(escalation["run"])
                if rec.get("parent"):        # AC-234.6: hand the escalation to the parent's active record
                    _hand_to_parent(rec, now)
            rec.pop("escalated_children", None)
            for k, v in (fields or {}).items():
                if k not in RESERVED:
                    rec[k] = v
            if usage is not None:
                rec["usage"] = usage
            if rec.get("kind") in ("ship", "build"):
                gates = rec["gates"] if isinstance(rec.get("gates"), dict) else {}
                rec["gates"] = {g: gates.get(g, "not run") for g in GATES}
            _merge_incomplete(rec)
            rec = _scrub(rec)
            dropped = _buffer_add(rec)
            _active_path(run_id).unlink(missing_ok=True)
            _incomplete_path(run_id).unlink(missing_ok=True)
        if rec.get("kind") in ("ship", "verify"):   # #1216: a new smoke record makes a kept evidence read of the repo stale
            with contextlib.suppress(Exception):
                importlib.import_module("evidence").forget(rec.get("repo"))
    except Exception as e:  # noqa: BLE001
        return _emit(_warning(f"recording failed: {type(e).__name__}: {e}", buffered_count(), dropped))
    _end_event(rec)
    with contextlib.suppress(Exception):   # spec 287: queue a run that gets a transcript review
        importlib.import_module("runs_review_select").note(rec)
    problem = None
    try:
        res = flush(budget=max(0.0, BUDGET_SECONDS - (monotonic() - t0)))
        why, problem = res.detail, res.problem
    except Exception as e:  # noqa: BLE001
        why = f"recording failed: {type(e).__name__}: {e}"
    still = any(_key(i) == run_id for i in _safe_buffer())
    if still or dropped:
        line = _warning(why or "recording failed: record not written", buffered_count(), dropped)
        return _emit(line) if dropped or _announce(problem) else line   # a skipped store is warned once per process
    return None


def import_records(records: list) -> str | None:
    """Put the finished records of a remote slot into this machine's buffer (replace by key) and flush (spec 265).

    Items that are not dicts with a string `run_id` and `kind` are skipped. Same warning contract as `finish`; never raises."""
    items = [_scrub(r) for r in records if isinstance(r, dict) and isinstance(r.get("run_id"), str) and isinstance(r.get("kind"), str)]
    if not items:
        return None
    return _buffer_followups(items)


def _hand_to_parent(rec: dict, ended_at: str) -> None:
    """Append this run's escalation to `escalated_children` of its parent's active record (no-op when not active).
    Called under the store lock."""
    parent = _read_active(rec.get("parent"))
    if parent is None:
        return
    esc = rec["escalation"]
    entry = {"run_id": rec["run_id"], "reason": feedback.redact(esc["reason"]), "cause": esc["cause"], "cause_source": esc["cause_source"],
             "ended_at": ended_at}
    parent.setdefault("escalated_children", []).append(entry)
    _write_active(parent)


def _add_otel(run_id: str, usage: dict | None) -> None:
    """Spec 101: `usage.otel` when the run had telemetry on (a `telemetry` section, or an explicit endpoint in the environment).
    5 s at most; no figures, no key. Never raises."""
    try:
        if usage is None:
            return
        rec = _read_active(run_id) or {}
        if not (rec.get("telemetry") or os.environ.get("CPLAT_OTLP_ENDPOINT")):
            return
        import telemetry
        if note := telemetry.compare(run_id, usage):
            usage["otel"] = note
    except Exception:  # noqa: BLE001
        pass


def _budget_closed(run_id: str, usage: dict | None, outcome: str) -> None:
    """Spec 102: the `budget` section of a run in a budgeted tree, and the ledger carries its spending. Never raises."""
    try:
        import budget
        budget.on_finish(run_id, usage, outcome)
    except Exception:  # noqa: BLE001
        pass


def _collect_usage(run_id: str, now: str) -> dict | None:
    """The `usage` section of an active run, read from a copy outside the lock. Never raises."""
    try:
        rec = _read_active(run_id)
        if rec is None:
            return None
        for p in rec.get("phases") or []:
            if p.get("ended_at") is None:
                p["ended_at"] = now
        import runs_usage
        return runs_usage.for_run(rec, ended_at=now)
    except Exception:  # noqa: BLE001
        return None


def _safe_buffer() -> list[dict]:
    try:
        return _read_buffer()
    except Exception:  # noqa: BLE001
        return []


def _emit(line: str) -> str:
    try:
        print(line, file=sys.stderr)
    except Exception:  # noqa: BLE001
        pass
    return line


# ---------------- buffer -> store ----------------

@dataclass
class FlushResult:
    store: str | None          # slug, or None when not configured
    problem: str | None        # None | "unset" | "public" | "unreachable" | "budget" | "skipped" (#848)
    detail: str                # human text for the problem ("" when none)
    written: int               # records written by this flush
    followups: int             # follow-up lines written by this flush
    buffered: int              # records + follow-ups left in the buffer
    dropped: int               # dropped by the cap during this call (finish only)
    pending: int               # pending filings left


def _result(slug, problem, detail, written=0, followups=0) -> FlushResult:
    return FlushResult(slug, problem, detail, written, followups, buffered_count(), 0, pending_count())


def _retry_filings(deadline: float, budget: float) -> None:
    for entry in _read_filings():
        remaining = deadline - monotonic()
        if remaining < budget / 2:
            return
        try:
            name = str(entry.get("filer") or "")
            retry = FILERS.get(name)
            if retry is None:
                if not _MODULE_RE.match(name):
                    continue
                retry = importlib.import_module(name).retry_filing
            url, result = retry({"run_id": entry["run_id"], "signature": entry["signature"], "payload": entry.get("payload") or {}},
                                min(10.0, remaining))
            if result not in FILED_RESULTS or result == "pending":
                continue
        except Exception:  # noqa: BLE001  (a failed retry stays pending)
            continue
        with _locked():
            _write_filings([e for e in _read_filings() if (e["run_id"], e["signature"]) != (entry["run_id"], entry["signature"])])
            rec = _read_active(entry["run_id"])
            if rec is not None:
                for f in rec["filed"]:
                    if f.get("signature") == entry["signature"]:
                        f.update({"url": url, "result": result})
                        if result == "suppressed" and _suppressed_note(url):
                            f["note"] = _suppressed_note(url)
                _write_active(rec)
            else:
                follow = _scrub({"schema": SCHEMA, "followup": "filed", "run_id": entry["run_id"], "signature": entry["signature"],
                                 "url": url, "result": result, "at": _iso(utcnow())})
                follow["url"] = url
                if result == "suppressed" and _suppressed_note(url):
                    follow["note"] = _suppressed_note(url)
                _buffer_add(follow)


def flush(*, budget: float = BUDGET_SECONDS, strict: bool = False) -> FlushResult:
    """(1) configured? (2) the store is private? (3) retry each pending filing once while at least half the budget is
    left. (4) write the buffer in ended_at order, 200 per commit, removing each written batch by key.
    strict=True (the CLI) raises PlatformError for unset / public / unreachable instead of returning it, and ignores the skip
    marker that a timeout or network error leaves (#848); the store answering clears it."""
    deadline = monotonic() + budget
    slug = configured_repo()
    if slug is None:
        res = _result(None, "unset", "no run store: set CPLAT_RUNS_REPO=<owner/name>, see cplat platform runs init")
        if strict:
            raise PlatformError("no run store configured (CPLAT_RUNS_REPO is not set)",
                                hint="cplat platform runs init <owner/name>, then set CPLAT_RUNS_REPO=<owner/name>")
        return res
    if not strict and (skip := _skipped()):
        return _result(slug, "skipped", f"run store {slug} skipped until {skip['until'][11:16]} UTC after: {skip['why']}")
    store = open_store(slug)

    def unreachable(why: str) -> FlushResult:
        note = _skip_store(why) if _OFFLINE_RE.search(why) else why
        if strict:
            raise PlatformError(f"run store {slug} is unreachable: {why}", hint=f"gh repo view {slug}   (is gh logged in, and may it read the repo?)")
        return _result(slug, "unreachable", f"run store {slug} unreachable: {note}")

    try:
        vis = store.visibility(deadline=deadline)
    except runs_store.StoreError as e:
        return unreachable(str(e))
    _clear_skip()
    if vis != "private":
        if strict:
            raise PlatformError(f"run store {slug} is public; records are only written to a private repo",
                                hint=f"gh repo edit {slug} --visibility private --accept-visibility-change-consequences")
        return _result(slug, "public", f"run store {slug} is public; records are only written to a private repo")
    _retry_filings(deadline, budget)
    items = sorted(_read_buffer(), key=_when)
    written = followups = 0
    for i in range(0, len(items), BATCH):
        batch = items[i:i + BATCH]
        if deadline - monotonic() < 1.0:
            if strict:
                return unreachable("no time left")
            return _result(slug, "budget", f"run store {slug}: no time left within {int(BUDGET_SECONDS)} s", written, followups)
        files = {runs_store.record_path(item): _dump(item) + "\n" for item in batch}
        try:
            store.put(files, f"runs: {len(batch)} record(s)", deadline=deadline)
        except runs_store.StoreError as e:
            res = unreachable(str(e))
            res.written, res.followups = written, followups
            return res
        keys = {_key(item) for item in batch}
        with _locked():
            _write_buffer([x for x in _read_buffer() if _key(x) not in keys])
        followups += sum(1 for item in batch if item.get("followup"))
        written += sum(1 for item in batch if not item.get("followup"))
    try:
        _flush_audit(store, deadline)
    except runs_store.StoreError as e:
        res = unreachable(str(e))
        res.written, res.followups = written, followups
        return res
    return _result(slug, None, "", written, followups)


@dataclass
class StoreStatus:
    slug: str | None
    state: str                 # "unset" | "public" | "unreachable" | "ok"
    detail: str
    buffered: int
    pending: int


_status_lock = threading.Lock()
_status_shared: dict = {}     # while `share_status` is on: the one StoreStatus of this `cplat next` (#1225)


@contextlib.contextmanager
def share_status() -> Iterator[None]:
    """Within the block `store_status` asks GitHub once and every later caller (any thread) gets that answer; the
    outermost block forgets it (`runlist.shared_reads` opens one)."""
    with _status_lock:
        _status_shared["depth"] = _status_shared.get("depth", 0) + 1
    try:
        yield
    finally:
        with _status_lock:
            _status_shared["depth"] -= 1
            if not _status_shared["depth"]:
                _status_shared.clear()


def store_status(timeout: float = 10.0) -> StoreStatus:
    """For doctor: one visibility call, never raises; inside `share_status` one call for all callers."""
    with _status_lock:
        if not _status_shared.get("depth"):
            entry = None
        else:
            entry = _status_shared.setdefault("entry", {"lock": threading.Lock()})
    if entry is None:
        return _store_status(timeout)
    with entry["lock"]:
        if "status" not in entry:
            entry["status"] = _store_status(timeout)
        return entry["status"]


def _store_status(timeout: float) -> StoreStatus:
    buffered, pending = buffered_count(), pending_count()
    slug = configured_repo()
    if slug is None:
        return StoreStatus(None, "unset", "CPLAT_RUNS_REPO is not set", buffered, pending)
    try:
        vis = open_store(slug).visibility(deadline=monotonic() + timeout)
    except runs_store.StoreMissing:
        return StoreStatus(slug, "unreachable", "repo not found or no access", buffered, pending)
    except Exception as e:  # noqa: BLE001
        return StoreStatus(slug, "unreachable", str(e) or type(e).__name__, buffered, pending)
    if vis != "private":
        return StoreStatus(slug, "public", f"{slug} is {vis}", buffered, pending)
    return StoreStatus(slug, "ok", "", buffered, pending)


def init(slug: str) -> list[str]:
    """Create the private store repo if it is missing; raises PlatformError for a public repo or a gh failure."""
    if not _SLUG_RE.match(slug or ""):
        raise PlatformError(f"`{slug}` is not owner/name", hint="cplat platform runs init <owner/name>")
    store = open_store(slug)
    lines = []
    try:
        try:
            vis = store.visibility()
        except runs_store.StoreMissing:
            store.create_private()
            lines.append(f"created {slug} (private)")
            vis = "private"
    except runs_store.StoreError as e:
        raise PlatformError(f"run store {slug} is unreachable: {e}", hint=f"gh repo view {slug}   (is gh logged in, and may it read the repo?)") from None
    if vis != "private":
        raise PlatformError(f"{slug} is {vis}: the run store must be private; nothing was changed",
                            hint=f"gh repo edit {slug} --visibility private --accept-visibility-change-consequences, or choose another name")
    import retro_setup
    lines += retro_setup.install_schedule(store, slug)
    lines.append(f"export CPLAT_RUNS_REPO={slug}   # add this to your shell profile")
    return lines


# ---------------- CLI ----------------

def _pointer(repo_dir: Path) -> Path | None:
    common = core.git_dir(repo_dir)
    return common / "cplat-run.json" if common else None


def _read_pointer(path: Path | None) -> dict | None:
    try:
        return json.loads(path.read_text()) if path else None
    except (OSError, ValueError):
        return None


def _report(ns: argparse.Namespace) -> int:
    if ns.pr:   # spec 133: one run's "How this was built" block from this machine's records; no store needed
        if ns.agents or ns.benchmarks or ns.json or ns.since is not None or ns.repo:
            raise PlatformError("--pr cannot be combined with --agents, --benchmarks, --json, --since or --repo",
                                hint="cplat platform runs report --pr <run-id> [--dir <repo>]")
        import runs_built
        print(runs_built.block(ns.pr, Path(ns.dir)), end="")
        return 0
    if ns.since is None:
        ns.since = 30
    if ns.benchmarks and ns.agents:
        raise PlatformError("--benchmarks and --agents cannot be combined", hint="run them as two reports")
    if not ns.agents and (ns.by_version or ns.agent or ns.shape):
        raise PlatformError("--by-version, --agent and --shape need --agents", hint="cplat platform runs report --agents ...")
    slug = configured_repo()
    if slug is None:
        raise PlatformError("no run store configured (CPLAT_RUNS_REPO is not set)",
                            hint="cplat platform runs init <owner/name>, then set CPLAT_RUNS_REPO=<owner/name>")
    store = open_store(slug)
    now = utcnow()
    days = [now.date() - datetime.timedelta(days=n) for n in range(ns.since, -1, -1)]
    try:
        store.visibility()
        files = store.read(days)
    except runs_store.StoreError as e:
        raise PlatformError(f"run store {slug} is unreachable: {e}", hint=f"gh repo view {slug}   (is gh logged in, and may it read the repo?)") from None
    records, follows, malformed = runs_report.parse([text for _, text in files])
    if ns.benchmarks:
        import runs_usage_report
        agg = runs_usage_report.aggregate_benchmarks(records, since_days=ns.since, repo=ns.repo, store=slug, now=now,
                                                     malformed=malformed, followups=follows)
        print(json.dumps(agg, indent=2) if ns.json else runs_usage_report.render_benchmarks_text(agg))
        return 0
    if ns.agents:
        agg = runs_report.aggregate_agents(records, malformed=malformed, buffered=buffered_count(), since_days=ns.since,
                                           repo=ns.repo, agent=ns.agent, shape=ns.shape, by_version=ns.by_version,
                                           store=slug, now=now)
        print(json.dumps(agg, indent=2) if ns.json else runs_report.render_agents_text(agg))
        return 0
    agg = runs_report.aggregate(records, follows, malformed=malformed, buffered=buffered_count(), since_days=ns.since,
                                repo=ns.repo, store=slug, now=now)
    print(json.dumps(agg, indent=2) if ns.json else runs_report.render_text(agg))
    return 0


def _positive(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat platform runs", description="Private run records (spec 087, ADR-032).")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create the private run store repo").add_argument("slug", help="owner/name")
    sub.add_parser("flush", help="write the local buffer to the store")
    r = sub.add_parser("report", help="aggregate the stored runs")
    r.add_argument("--json", action="store_true")
    r.add_argument("--since", type=_positive, default=None, metavar="DAYS", help="default 30")
    r.add_argument("--repo", metavar="OWNER/NAME")
    r.add_argument("--agents", action="store_true", help="per agent, shape and model (spec 089)")
    r.add_argument("--by-version", action="store_true", help="with --agents: one row per platform version")
    r.add_argument("--agent", metavar="NAME", help="with --agents: only this agent (or role)")
    r.add_argument("--shape", metavar="SHAPE", help="with --agents: only this shape")
    r.add_argument("--benchmarks", action="store_true", help="benchmark runs per workflow and platform version (spec 099)")
    r.add_argument("--pr", metavar="RUN_ID", help="the run's \"How this was built\" block for a PR body (spec 133)")
    r.add_argument("--dir", default=".", help="with --pr: the repo whose spec files are read")
    b = sub.add_parser("begin", help="start a run record (for markdown commands)")
    b.add_argument("kind")
    b.add_argument("--spec")
    b.add_argument("--budget", action="append", default=[], metavar="KEY=VALUE",
                   help="replace a limit of the run's budget: minutes, invocations, reruns, cost (a number or off; spec 102)")
    ph = sub.add_parser("phase", help="open a phase of the current run")
    ph.add_argument("name")
    g = sub.add_parser("gate", help="record the result of a gate of the current run")
    g.add_argument("gate", choices=GATES)
    g.add_argument("result", choices=GATE_RESULTS)
    e = sub.add_parser("end", help="end the current run")
    e.add_argument("--outcome", required=True, choices=OUTCOMES)
    e.add_argument("--reason", default="")
    e.add_argument("--cause", default=None)
    for s in (b, ph, g, e):
        s.add_argument("--dir", default=".")
    return p


def main(argv: list[str]) -> int:
    if argv[:1] == ["agent"]:
        import runs_agents
        return runs_agents.main(argv[1:])
    if argv[:1] == ["usage"]:
        import runs_usage_cli
        return runs_usage_cli.main(argv[1:])
    if argv[:1] == ["benchmark"]:
        import runs_bench
        return runs_bench.main(argv[1:])
    if argv[:1] == ["compare"]:
        import runs_compare
        return runs_compare.main(argv[1:])
    if argv[:1] == ["journey"]:
        import runs_journey
        return runs_journey.main(argv[1:])
    if argv[:1] == ["review"]:
        import runs_review
        return runs_review.main(argv[1:])
    ns = build_parser().parse_args(argv)
    if ns.cmd == "init":
        for line in init(ns.slug):
            print(line)
        return 0
    if ns.cmd == "flush":
        res = flush(strict=True, budget=120)
        print(f"flushed {res.written} record(s) and {res.followups} follow-up(s) to {res.store}; {res.buffered} left in the buffer; "
              f"{res.pending} pending filing(s)")
        return 0
    if ns.cmd == "report":
        return _report(ns)
    if ns.cmd == "begin":
        _budget_options(ns)                    # a bad --budget is the one error `begin` reports
    try:
        _recording_command(ns)
    except Exception:  # noqa: BLE001  (begin/phase/end never fail a command)
        pass
    return 0


def _init_agents(kind: str, run_id: str | None) -> None:
    if kind != "build" or not run_id:
        return
    try:
        import runs_agents
        runs_agents.init(run_id)
    except Exception:  # noqa: BLE001
        pass


def _record_build_path(kind: str, rid: str | None, repo_dir: Path, spec: str | None) -> bool:
    """Record `build_path` on a build or ship run (AC-292.12); True when the path is one-session. Never fails."""
    if kind not in ("build", "ship") or not rid:
        return False
    try:
        import onesession_state
        path = onesession_state.path_of(repo_dir.resolve(), spec)
        set_section(rid, "build_path", path)
        return path == "one-session"
    except Exception:  # noqa: BLE001
        return False


def _budget_options(ns: argparse.Namespace) -> dict:
    import budget
    return budget.parse_options(getattr(ns, "budget", None))


def _open_budget(rid: str | None, repo_dir: Path, ns: argparse.Namespace, opts: dict) -> None:
    try:
        import budget
        budget.open_root(rid, budget.work_key(repo_dir, ns.spec, ns.kind), options=opts, repo=repo_dir.resolve())
    except Exception:  # noqa: BLE001
        pass


def _limits_line(rid: str | None) -> str | None:
    try:
        import budget
        return budget.limits_line(rid)
    except Exception:  # noqa: BLE001
        return None


def _snapshot(repo_dir: Path, reason: str) -> None:
    try:
        import budget
        budget.snapshot(repo_dir.resolve(), "end", reason, [])
    except Exception:  # noqa: BLE001
        pass


def _record_stage(repo_dir: Path, gate: str, result: str) -> None:
    try:
        import budget
        budget.record_stage(repo_dir.resolve(), gate, result)
    except Exception:  # noqa: BLE001
        pass


def _recording_command(ns: argparse.Namespace) -> None:
    repo_dir = Path(ns.dir)
    pointer = _pointer(repo_dir)
    current = _read_pointer(pointer)
    if ns.cmd == "begin":
        rid = attach_point(repo_dir)
        if rid:
            spec = (active(rid) or {}).get("spec") or "run"
            _atomic_write(pointer, json.dumps({"run_id": rid, "kind": ns.kind, "attached": True}))
            _init_agents(ns.kind, rid)
            print(f"run {rid} (attached to ship {spec})")
            unit_started(repo_dir, os.environ.get("CPLAT_UNIT"))
            return
        if os.environ.get("CPLAT_UNIT") and current and not current.get("attached"):
            cur = active(current.get("run_id")) or {}
            if cur.get("kind") == "build" and (not ns.spec or cur.get("spec") == ns.spec):   # #1117: no spec = the open build
                _register_claim("build", cur["run_id"], cur.get("started_at") or _iso(utcnow()))
                print(f"run {cur['run_id']} (continued)")
                line = _limits_line(cur["run_id"])
                if line:
                    print(line)
                unit_started(repo_dir, os.environ["CPLAT_UNIT"])
                return
        if current and not current.get("attached"):
            finish(current.get("run_id"), "abandoned")
        opts = _budget_options(ns)
        rid = start(ns.kind, repo=repo_slug(repo_dir), spec=ns.spec)
        _open_budget(rid, repo_dir, ns, opts)
        if rid and pointer:
            _atomic_write(pointer, json.dumps({"run_id": rid, "kind": ns.kind, "attached": False}))
        _init_agents(ns.kind, rid)
        print(f"run {rid}")
        if _record_build_path(ns.kind, rid, repo_dir, ns.spec):
            print("continues: one-session build")
        line = _limits_line(rid)
        if line:
            print(line)
        unit_started(repo_dir, os.environ.get("CPLAT_UNIT"))
    elif ns.cmd == "phase":
        if current:
            phase(current.get("run_id"), ns.name)
    elif ns.cmd == "gate":
        record_gate(repo_dir, ns.gate, ns.result)
    elif ns.cmd == "end":
        if ns.outcome == "escalated" and os.environ.get("CPLAT_UNIT"):
            try:
                import units
                units.escalate(repo_dir, ns.reason, ns.cause or "unknown")
            except Exception:  # noqa: BLE001
                pass
        if not current:
            return
        if not current.get("attached"):
            esc = {"reason": ns.reason, "cause": ns.cause or "unknown"} if ns.outcome == "escalated" else None
            if esc:
                _snapshot(repo_dir, ns.reason)
            finish(current.get("run_id"), ns.outcome, escalation=esc)
        if pointer:
            pointer.unlink(missing_ok=True)
