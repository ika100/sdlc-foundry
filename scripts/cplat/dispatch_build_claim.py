"""Spec 265: `cplat dispatch build-claim <claim file>`, the build of one claim on a slot (a machine with no checkout of the repo).

`build(claim_file, out, workdir, keep) -> int` clones the repository, checks out the unit branch (new from the base, or the
resume commit), runs the claim's task through `cplat headless` in the foreground while a thread pushes the branch, classifies how the
run ended, saves the ship checkpoint when a ship stopped, pushes the branch and writes the outcome document. It needs no dispatcher
state and never merges (`CPLAT_NO_MERGE=1`). A failure before the clone ends exits 1 with `ERROR: <problem>` and writes nothing; one
after it writes the outcome `unfinished` with the cause `environment`. Credentials come from the environment, and for GitHub also from a gh login in the folder GH_CONFIG_DIR names (read again at every call); no credential
value and no issue text is printed. Seams: `clone_url`, `$CPLAT_DISPATCH_HEADLESS`, `PUSH_EVERY`.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import claim_docs
import core
import dispatch_checkpoint
import dispatch_state as ds
import dispatch_units
import runs
import ship
import unattended
import usage_readings
import usage_sensor
from core import PlatformError
from detached import cplat_cmd

PUSH_EVERY = 30.0                      # seconds between the pushes of the branch while the session runs
HELPER = "!gh auth git-credential"
DROP_ENV = ("CPLAT_RUNS_REPO", *dispatch_units.ANSWER_ENV)
LIMIT_TEXT = re.compile(r"^usage limit: resets at (\S+)")


class Refused(Exception):
    """A problem before the clone: printed as `ERROR: <text>`, exit 1, nothing written."""


def clone_url(repo: str) -> str:   # tests route this through git's `insteadOf`
    return f"https://{os.environ.get('GH_HOST') or 'github.com'}/{repo}.git"


def _git(clone: Path, *args: str, check: bool = True, timeout: float | None = None) -> str:
    p = core.run(["git", *args], cwd=clone, check=False, timeout=timeout)
    if p.returncode != 0 and check:
        detail = " | ".join(x.strip() for x in (p.stderr or "", p.stdout or "") if x.strip())
        raise PlatformError(f"`git {' '.join(args[:3])}` failed (exit {p.returncode}): {detail}")
    return p.stdout.strip()


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- steps 1 to 3

def _load(claim_file: Path) -> dict:
    host = os.environ.get("GH_HOST") or "github.com"
    missing = unattended.env_missing(host)
    if missing:
        raise Refused("\n".join(f"missing credential: {name} ({why})" for name, why in missing))
    notice = unattended.github_notice(host)
    if notice:
        print(f"note: {notice}", file=sys.stderr)
    if os.environ.get("GH_CONFIG_DIR"):
        os.environ["GH_CONFIG_DIR"] = str(Path(os.environ["GH_CONFIG_DIR"]).expanduser().resolve())
    try:
        doc = json.loads(claim_file.read_text())
    except (OSError, ValueError) as exc:
        raise Refused(f"{claim_file}: malformed claim: not JSON" if isinstance(exc, ValueError) else f"{claim_file}: cannot read: {exc}") from None
    schema = claim_docs.schema_of(doc)
    if isinstance(doc, dict) and schema != claim_docs.SCHEMA and schema is not None:
        raise Refused(f"{claim_file}: claim schema {schema} is not supported (expected {claim_docs.SCHEMA})")
    problems = claim_docs.validate_claim(doc)
    if schema is None and isinstance(doc, dict):
        problems.insert(0, "schema: must be an integer")
    if problems:
        raise Refused(f"{claim_file}: malformed claim: {problems[0]}")
    issue = doc.get("issue")
    if doc["kind"] == "fix" and issue and issue["sha256"] != claim_docs.issue_sha256(issue["title"], issue["body"]):
        raise Refused(f"{claim_file}: the text of issue #{issue['number']} does not match its sha256")
    return doc


# ---------------------------------------------------------------- steps 4 and 5

def _clone(doc: dict, workdir: Path) -> Path:
    if workdir.exists() and any(workdir.iterdir()):
        raise Refused(f"workdir {workdir} is not empty")
    workdir.mkdir(parents=True, exist_ok=True)
    clone = workdir / "clone"
    p = core.run(["git", "-c", "credential.helper=", "-c", f"credential.helper={HELPER}", "clone", "-q", clone_url(doc["repo"]), str(clone)],
                 check=False)
    if p.returncode != 0:
        raise Refused(f"clone of {doc['repo']} failed: {(p.stderr or '').strip()}")
    _git(clone, "config", "--local", "credential.helper", "")
    _git(clone, "config", "--local", "--add", "credential.helper", HELPER)
    branch = doc["branch"]
    if doc["resume"]:
        if core.run(["git", "fetch", "-q", "origin", branch], cwd=clone, check=False).returncode != 0:
            raise Refused(f"branch {branch} is not on origin")
        commit = doc["resume_commit"]
        on_branch = core.run(["git", "merge-base", "--is-ancestor", commit, f"origin/{branch}"], cwd=clone, check=False).returncode == 0
        if not on_branch:
            raise Refused(f"resume commit {commit} is not on origin/{branch}")
        _git(clone, "checkout", "-q", "-B", branch, commit)
    else:
        _git(clone, "checkout", "-q", "-b", branch, f"origin/{doc['base']}")
    return clone


# ---------------------------------------------------------------- step 7

def _command(doc: dict, clone: Path) -> list[str]:
    exe = os.environ.get("CPLAT_DISPATCH_HEADLESS")
    cmd = [exe] if exe else [*cplat_cmd(), "headless"]
    cmd += ["--repo", str(clone)]
    for key, value in doc["budget"].items():
        cmd += ["--budget", f"{key}={value}"]
    cmd += ["--loop-guard", f"{doc['loop_guard']['calls']}/{doc['loop_guard']['minutes']}"]
    if doc["kind"] == "ship":
        cmd += ["--parallel", "3" if doc["mode"] == "team" else "1"]
    return [*cmd, doc["task"]]


def _env(doc: dict, clone: Path, workdir: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in DROP_ENV and not k.startswith("CPLAT_SHIP_ANSWER")}
    env.update({"CPLAT_RUNS_DIR": str(workdir / "runs"), "CPLAT_RUN_PARENT": doc["run_id"], "CPLAT_DISPATCH_UNIT": doc["unit"],
                "CPLAT_DISPATCH_RESULT": str(ds.result_path(clone)), "CPLAT_NO_MERGE": "1", "CPLAT_USAGE_LIMIT_END": "1"})
    env.pop("CPLAT_ANSWER_COMMITS", None)      # spec 275: only the claim's own commits, never an inherited list
    if doc.get("answer_commits"):
        env["CPLAT_ANSWER_COMMITS"] = ",".join(str(c) for c in doc["answer_commits"])
    if doc.get("answer"):
        env.update({"CPLAT_SHIP_ANSWER": str(doc["answer"]), "CPLAT_SHIP_ANSWER_FROM": dispatch_units.ANSWER_FROM})
    return env


class _Pusher(threading.Thread):
    """Pushes `refs/heads/<branch>` to origin every PUSH_EVERY seconds whenever it moved; a failed push is logged, never fatal."""

    def __init__(self, clone: Path, branch: str, log: Path, last: str | None):
        super().__init__(daemon=True)
        self.clone, self.branch, self.log, self.last = clone, branch, log, last
        self.halt = threading.Event()

    def _note(self, text: str) -> None:
        with contextlib.suppress(OSError), self.log.open("a") as fh:
            fh.write(f"[build-claim] {text}\n")

    def run(self) -> None:
        while not self.halt.wait(PUSH_EVERY):
            try:
                head = _git(self.clone, "rev-parse", f"refs/heads/{self.branch}")
                if head != self.last:
                    _git(self.clone, "push", "-q", "origin", f"refs/heads/{self.branch}:refs/heads/{self.branch}", timeout=120)
                    self.last = head
            except Exception as exc:  # noqa: BLE001  (a push that fails now is retried at the next tick and at the end)
                self._note(f"periodic push failed: {str(exc)[:300]}")


def _run_headless(doc: dict, clone: Path, workdir: Path) -> None:
    log = workdir / "headless.log"
    head = _git(clone, "rev-parse", "HEAD")
    pusher = _Pusher(clone, doc["branch"], log, head)
    pusher.start()
    try:
        with log.open("ab") as out:
            subprocess.run(_command(doc, clone), cwd=clone, env=_env(doc, clone, workdir), stdin=subprocess.DEVNULL, stdout=out,
                           stderr=subprocess.STDOUT, check=False)
    except OSError as exc:
        raise PlatformError(f"the headless command could not start: {exc}") from None
    finally:
        pusher.halt.set()
        pusher.join()


# ---------------------------------------------------------------- step 8

def _classify(doc: dict, clone: Path) -> dict:
    """`{outcome, pull_request, reset_at, escalation}` of how the run ended."""
    res = ds.read_result(clone) or {}
    ended = res if res.get("ended_at") else {}
    state = None
    with contextlib.suppress(PlatformError, OSError):
        state = ship.load_state(clone)
    state = state or {}
    pr = state.get("pr")
    found: dict = {"outcome": "unfinished", "pull_request": None, "reset_at": None, "escalation": None}
    if ended.get("stop_reason") == "usage-limit":
        match = LIMIT_TEXT.match(str(ended.get("result") or ""))
        reset = match.group(1) if match and match.group(1) != "unknown" else None
        return {**found, "outcome": "usage-limit", "reset_at": reset}
    if doc["kind"] == "ship" and state.get("gitops"):
        return {**found, "outcome": "escalated", "pull_request": pr,
                "escalation": {"cause": "decision", "reason": "the ship has gitops pull requests to merge (opened or recorded): ship it on the dispatcher's machine"}}
    unit = {"unit": doc["unit"], "kind": doc["kind"], "worktree": str(clone), "branch": doc["branch"], "item": doc["item"]}
    obs = dispatch_units._classify(clone, unit)
    if obs.state == "land":
        return {**found, "outcome": "ready-to-land", "pull_request": obs.pr}
    if obs.state == "done":
        ready = doc["kind"] == "ship" and pr and not state.get("merge_sha")
        return {**found, "outcome": "ready-to-land" if ready else "done", "pull_request": obs.pr or pr}
    if obs.state == "escalate":
        cause = obs.cause if obs.cause not in (None, "unknown") else (ended.get("cause") or "unknown")
        return {**found, "outcome": "escalated", "pull_request": obs.pr,
                "escalation": {"cause": str(cause), "reason": obs.reason or "the run escalated"}}
    return found


# ---------------------------------------------------------------- usage, readings, run records

def _counts(section: object) -> dict[str, int]:
    section = section if isinstance(section, dict) else {}
    return {k: int(section.get(k) or 0) for k in claim_docs.TOKEN_KEYS}


def _records(workdir: Path) -> list[dict]:
    saved = os.environ.get("CPLAT_RUNS_DIR")
    os.environ["CPLAT_RUNS_DIR"] = str(workdir / "runs")
    try:
        return runs._read_buffer()
    finally:
        if saved is None:
            os.environ.pop("CPLAT_RUNS_DIR", None)
        else:
            os.environ["CPLAT_RUNS_DIR"] = saved


def _usage(records: list[dict], run_id: str | None) -> dict:
    record = next((r for r in records if run_id and r.get("run_id") == run_id and r.get("kind") == "headless"), None)
    section = record.get("usage") if record else None
    section = section if isinstance(section, dict) else None
    totals = (section or {}).get("totals") or {}
    by_model = (section or {}).get("by_model") or {}
    return {"tokens": _counts(totals), "by_model": {str(m): _counts(c) for m, c in by_model.items()},
            "model": (record or {}).get("coordinator_model"),
            "cost_usd": totals.get("cost_usd") if section and totals.get("cost_complete") else None,
            "complete": record is None or (section is not None and not section.get("incomplete"))}   # no record: no session ran, 0 tokens


def _readings(start: float) -> dict | None:
    found: dict[str, list[dict]] = {}
    for window in usage_sensor.WINDOWS:
        block = usage_readings.readings().get(window) or {}
        history = [p for p in block.get("history") or [] if isinstance(p, dict)]
        last = block.get("last")
        if isinstance(last, dict) and last not in history:
            history.append(last)
        points = []
        for p in history:
            try:
                if p.get("origin") == "headless" and float(p["at"]) >= int(start):
                    points.append({"at": int(p["at"]), "used": p["used"], "resets_at": int(p["resets_at"])})
            except (KeyError, TypeError, ValueError):
                continue
        found[window] = sorted(points, key=lambda p: p["at"])
    if not any(found.values()):
        return None
    return {"five_hour": found.get("five_hour", []), "seven_day": found.get("seven_day", [])}


# ---------------------------------------------------------------- the build

def _after_clone(doc: dict, clone: Path, workdir: Path, start: float) -> dict:
    dispatch_checkpoint.restore(clone, doc["claim_id"])
    if doc.get("approve") == "self" and doc.get("spec"):
        dispatch_units._self_approve(clone, doc["spec"])
    _run_headless(doc, clone, workdir)
    found = _classify(doc, clone)
    run_id = (ds.read_result(clone) or {}).get("run_id")
    if doc["kind"] == "ship" and found["outcome"] in ("escalated", "unfinished", "usage-limit"):
        dispatch_checkpoint.save(clone, doc["claim_id"])
    branch = doc["branch"]
    ahead = _git(clone, "rev-list", "--count", f"origin/{doc['base']}..refs/heads/{branch}")
    head = None
    if ahead != "0" or doc["resume"]:
        _git(clone, "push", "-q", "origin", f"refs/heads/{branch}:refs/heads/{branch}")
        head = _git(clone, "rev-parse", f"refs/heads/{branch}")
    records = _records(workdir)
    return {**found, "head_commit": head, "usage": _usage(records, run_id), "readings": _readings(start), "run_record": records}


def build(claim_file: str | Path, out: str | Path | None = None, workdir: str | Path | None = None, keep: bool = False) -> int:
    start = time.time()
    try:
        doc = _load(Path(claim_file))
        work = Path(workdir) if workdir else Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "sdlc-foundry" / "slot" / doc["claim_id"]
        existed = work.exists()
        try:
            clone = _clone(doc, work)
        except (Refused, PlatformError, OSError) as exc:
            if work.exists() and not keep and not (existed and any(work.iterdir())):
                shutil.rmtree(work, ignore_errors=True)
            raise Refused(str(exc)) from None
    except Refused as exc:
        for line in str(exc).splitlines():
            print(f"ERROR: {line}", file=sys.stderr)
        return 1
    try:
        fields = _after_clone(doc, clone, work, start)
    except (PlatformError, OSError) as exc:
        reason = str(exc)[:500]
        fields = {"outcome": "unfinished", "head_commit": None, "pull_request": None, "reset_at": None,
                  "escalation": {"cause": "environment", "reason": reason},
                  "usage": _usage([], None), "readings": None, "run_record": _records(work)}
    outcome = claim_docs.outcome_doc(doc, ended_at=_now(), **fields)
    path = Path(out) if out else Path.cwd() / f"{doc['claim_id']}.outcome.json"
    ds.write_json(path, outcome)
    print(f"outcome: {path} ({outcome['outcome']})")
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return 0
