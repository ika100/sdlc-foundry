"""cplat component build one-session submit | wait | drive — the detached driver of the one-session path (spec 292).

`submit` starts `drive` for HEAD in its own process group and returns; `drive` runs the checks, the fault check, lists the changed
tests and loosened checks, asks the reviewer, writes `verification.md` and records the outcome in the one-session state;
`wait` follows the driver and the state in slices and ends with the table of design.md (exit 0 passed, 1 findings, 2 timeout,
4 stopped). A check or a review already recorded for a commit is never run again (AC-292.10).
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

import core
import detached
import mutation
import onesession_changes as changes_mod
import onesession_checks as checks_mod
import onesession_review as review_mod
import onesession_state as st
import runs
import runs_agents
import spec as specmod
import waits

PROGRESS_EVERY = 180               # seconds between `WAIT:` lines
POLL = 2                           # seconds between two looks at the state
LOG_FILE = "cplat-one-session-drive.log"

clock = time.monotonic             # tests replace these
sleep = time.sleep
spawn = subprocess.Popen


def _git(repo: Path, *args: str, check: bool = True) -> str:
    return core.run(["git", *args], cwd=repo, check=check).stdout.strip()


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD", check=False)


def _dirty(repo: Path) -> int:
    return len([ln for ln in _git(repo, "status", "--porcelain", "--untracked-files=no", check=False).splitlines() if ln.strip()])


def _alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OverflowError, ValueError, OSError):
        return False
    try:                                         # a finished child of this process is a zombie until reaped
        return os.waitpid(pid, os.WNOHANG) == (0, 0)
    except ChildProcessError:
        return True


# ---------------- ship or build ----------------

def _ship_state(repo: Path, spec_id: str) -> dict | None:
    """The state of a one-session ship run of this spec, else None (a build run)."""
    try:
        import ship
        state = ship.load_state(repo)
    except Exception:  # noqa: BLE001  (no ship state: a build run)
        return None
    if state and state.get("spec") == spec_id and state.get("build_path") == "one-session":
        return state
    return None


def _next_line(repo: Path, sp: specmod.Spec) -> str:
    if _ship_state(repo, sp.id) is not None:
        return "next: cplat component ship phase pr"
    return f'next: cplat pr open --spec {sp.id} --title "<title>"'


# ---------------- records ----------------

def _record_run(repo: Path, spec_id: str, stop: str | None = None) -> None:
    """The `one_session` section of the run record (AC-292.12)."""
    data = st.load(repo, spec_id)
    last = data.get("last") or {}
    fault = last.get("fault") or {}
    outcome = "stopped" if stop else ("passed" if last.get("outcome") == "passed" else None)
    runs.set_section(runs.current_run(repo), "one_session", {
        "rounds": st.rounds(repo, spec_id), "outcome": outcome, "stop": stop,
        "fault": {k: fault.get(k) for k in ("status", "selected", "tried", "caught", "carried")},
        "changes": len(last.get("changes") or []), "reviews": int(data.get("reviews") or 0)})


def _stop(repo: Path, sp: specmod.Spec, reason: str, findings: list[str], cause: str) -> None:
    """A stop: recorded in the state and on the run; a ship run escalates, a build run ends `escalated`."""
    st.update(repo, sp.id, lambda d: d.update({"stop": {"reason": reason, "findings": findings}}))
    _record_run(repo, sp.id, stop=reason)
    if _ship_state(repo, sp.id) is not None:
        import ship
        ship.escalate(repo, reason, cause)
        return
    rid = runs.current_run(repo)
    if rid and (runs.active(rid) or {}).get("kind") == "build":
        runs.finish(rid, "escalated", escalation={"reason": reason, "cause": cause})


def _set_drive(repo: Path, spec_id: str, **fields) -> None:
    def put(d: dict) -> None:
        d.setdefault("drive", {}).update(fields)
    st.update(repo, spec_id, put)


def _commit_entry(data: dict, sha: str) -> dict:
    return data.setdefault("commits", {}).setdefault(sha, {"at": st._now()})


def _cached(repo: Path, spec_id: str, sha: str, key: str):
    return ((st.load(repo, spec_id).get("commits") or {}).get(sha) or {}).get(key)


def _cache(repo: Path, spec_id: str, sha: str, key: str, value) -> None:
    st.update(repo, spec_id, lambda d: _commit_entry(d, sha).__setitem__(key, value))


# ---------------- submit ----------------

def submit(repo: Path, spec_id: str) -> int:
    if (n := _dirty(repo)):
        print(f"commit your work first: {n} changed files")
        return 2
    sp = specmod.find(repo, spec_id)
    head = _head(repo)
    if st.review_current(repo, sp.id):
        print(f"passed: {head[:7]}")
        print(_next_line(repo, sp))
        return 0
    data = st.load(repo, sp.id)
    drive_rec = data.get("drive") or {}
    if drive_rec and _alive(drive_rec.get("pid")):
        print(f"running: {drive_rec.get('step')} since {drive_rec.get('started')}")
        return 0
    last = data.get("last") or {}
    if last.get("outcome") == "passed" and last.get("tree") != st.tree_key(repo):
        if not st.add_round(repo, sp.id, "changed after the review"):
            reason = f"after {st.ROUND_CAP} rounds: 1 open findings"
            finding = "- changed after the review: the code changed after a passed review"
            print(f"STOPPED: {reason}")
            print(finding)
            _stop(repo, sp, reason, [finding], "code")
            return 4
    started = st._now()
    st.update(repo, sp.id, lambda d: (d.pop("stop", None), d.pop("interrupted", None),
                                      d.__setitem__("drive", {"commit": head, "step": "checks", "started": started, "pid": None})))
    cmd = [*detached.cplat_cmd(), "component", "build", "one-session", "drive", sp.id, "--commit", head, "--repo", str(repo)]
    log = st.state_path(repo).with_name(LOG_FILE)
    with open(log, "ab") as out:
        proc = spawn(detached.refuse_ephemeral(cmd), cwd=repo, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                     start_new_session=True)
    _set_drive(repo, sp.id, pid=proc.pid)
    print(f"started: checks and review of {head[:7]} (rounds {st.rounds(repo, sp.id)} of {st.ROUND_CAP} used)")
    print(f"next: cplat component build one-session wait {sp.number}")
    return 0


# ---------------- drive ----------------

def _base(repo: Path) -> str:
    return _git(repo, "merge-base", "origin/main", "HEAD", check=False) or "origin/main"


def _check_dicts(results: list[checks_mod.CheckResult]) -> list[dict]:
    return [r.as_dict() for r in results]


def _red_findings(results: list[checks_mod.CheckResult]) -> list[str]:
    return [f"- {r.name}: red — {r.summary} (log {r.log})" for r in results if r.result == "red"]


def _prior(repo: Path, spec_id: str, sha: str) -> dict | None:
    """The earlier round's faults: the newest other commit whose fault record holds a `faults` list."""
    found = [(c.get("at") or "", other, c["fault"]["faults"]) for other, c in (st.load(repo, spec_id).get("commits") or {}).items()
             if other != sha and isinstance(c, dict) and isinstance(c.get("fault"), dict) and c["fault"].get("faults")]
    if not found:
        return None
    _, commit, faults = max(found, key=lambda t: t[0])
    return {"commit": commit, "faults": faults}


def _fault(repo: Path, sp: specmod.Spec, sha: str, base: str) -> dict:
    """The fault check of the commit (cached): the AC-294.1 line, the survivors and every fault for the next round."""
    cached = _cached(repo, sp.id, sha, "fault")
    if isinstance(cached, dict):
        return cached
    try:
        result = mutation.mutate_copy(repo, sp.id, base, limit=None, budget=mutation.ONE_SESSION_BUDGET, all_tests=True,
                                      prior=_prior(repo, sp.id, sha))
    except Exception as e:  # noqa: BLE001  (a fault check that cannot run is a line, not a crash)
        result = {"status": "error", "reason": f"{type(e).__name__}: {e}", "selected": 0, "tried": 0, "caught": 0, "carried": 0,
                  "survivors": [], "faults": []}
    line = mutation.one_session_line(result)
    status = "skipped" if result.get("status") == "skipped" else ("incomplete" if line.startswith("fault check incomplete") else "done")
    faults = list(result.get("faults") or [])
    rec = {"status": status, "selected": result.get("selected", 0), "tried": result.get("tried", 0), "caught": result.get("caught", 0),
           "carried": result.get("carried", 0),
           "survivors": review_mod.survivor_rows([f for f in faults if f.get("result") == "survivor"]), "line": line, "faults": faults}
    _cache(repo, sp.id, sha, "fault", rec)
    return rec


def _review(repo: Path, sp: specmod.Spec, sha: str, inputs: review_mod.Inputs) -> review_mod.Review:
    """The recorded review of the commit, else one new reviewer, and one more after a failed call (ReviewFailed after two)."""
    cached = _cached(repo, sp.id, sha, "review")
    if isinstance(cached, dict):
        return review_mod.Review(cached["verdicts"], bool(cached["passed"]), list(cached["findings"]))
    why = ""
    for _ in range(2):
        runs_agents.spawned(runs.current_run(repo), repo, "reviewer")
        st.update(repo, sp.id, lambda d: d.__setitem__("reviews", int(d.get("reviews") or 0) + 1))
        try:
            rv = review_mod.review(repo, sp, inputs)
        except review_mod.ReviewFailed as e:
            why = e.why
            continue
        _cache(repo, sp.id, sha, "review", {"verdicts": rv.verdicts, "passed": rv.passed, "findings": rv.findings})
        return rv
    raise review_mod.ReviewFailed(why)


def _commit(repo: Path, paths: list[str], subject: str, trailer: str | None = None) -> None:
    _git(repo, "add", "--", *paths)
    extra = ["-m", trailer] if trailer else []
    _git(repo, *core.git_identity(repo), "commit", "-q", "-s", "-m", subject, *extra)


def _drop(repo: Path, path: Path) -> None:
    """Take a refused verification.md back out: the secrets scan found a credential-looking line in it."""
    rel = str(path.relative_to(repo))
    if core.run(["git", "ls-files", "--error-unmatch", rel], cwd=repo, check=False).returncode == 0 and \
            _git(repo, "diff", "--name-only", "--", rel, check=False):
        _git(repo, "checkout", "-q", "--", rel, check=False)
    else:
        _git(repo, "rm", "-q", "-f", "--cached", "--", rel, check=False)
        path.unlink(missing_ok=True)


def _settle(repo: Path, sp: specmod.Spec, sha: str, outcome: str, findings: list[str], cause: str, counted: bool | None = None,
            **extra) -> int:
    """A red or refused commit: a round while fewer than ROUND_CAP are used, else the stop of AC-292.8 (exit 4)."""
    if counted is None:
        counted = st.add_round(repo, sp.id, cause)
    st.record_outcome(repo, sp.id, sha, outcome, findings=findings, tree=st.tree_key(repo, sha), **extra)
    if counted:
        _record_run(repo, sp.id)
        return 1
    _stop(repo, sp, f"after {st.ROUND_CAP} rounds: {len(findings)} open findings", findings, "code")
    return 4


class _FailFast(Exception):
    """Raised by the recipe runner after a red check: the later checks do not run."""


def _checks(repo: Path, sp: specmod.Spec, sha: str) -> list[checks_mod.CheckResult]:
    """The checks of the commit up to the first red one; every result is recorded and a recorded one is not run again."""
    names = checks_mod.check_names(repo, sp)
    red = [n for n in names if (st.cached_check(repo, sp.id, sha, n) or {}).get("result") == "red"]
    original = checks_mod.RUNNER

    def runner(r: Path, recipe: str, log: Path) -> int:
        if red:
            raise _FailFast()
        rc = original(r, recipe, log)
        if rc != 0:
            red.append(recipe)
        return rc

    checks_mod.RUNNER = runner
    try:
        results = checks_mod.run(repo, sp, sha)
    except _FailFast:
        results = []
        for n in names:
            c = st.cached_check(repo, sp.id, sha, n)
            if not c:
                break
            results.append(checks_mod.CheckResult(n, c["result"], c.get("summary", ""), c.get("log", "")))
    finally:
        checks_mod.RUNNER = original
    for i, r in enumerate(results):
        if r.result == "red":
            return results[:i + 1]
    return results


def _mark_done(repo: Path, sp: specmod.Spec) -> None:
    specmod.set_status(sp, "done", None)
    paths = [str((sp.dir / "spec.md").relative_to(repo))]
    try:
        specmod.write_index(repo)
        paths.append(str(Path("docs") / "backlog.md"))
    except Exception:  # noqa: BLE001  (the index is a convenience)
        pass
    _commit(repo, [p for p in paths if (repo / p).exists()], f"docs(spec): {sp.id} done")


def _run(repo: Path, sp: specmod.Spec, sha: str) -> int:
    if _head(repo) != sha:
        raise checks_mod.TreeChanged()
    results = _checks(repo, sp, sha)
    check_dicts = _check_dicts(results)
    if any(r.result == "red" for r in results):
        return _settle(repo, sp, sha, "red", _red_findings(results), "red check", checks=check_dicts)

    _set_drive(repo, sp.id, step="fault")
    base = _base(repo)
    fault = _fault(repo, sp, sha, base)
    items = changes_mod.collect(repo, base, "HEAD")

    _set_drive(repo, sp.id, step="review")
    survivors = fault["survivors"]
    inputs = review_mod.build_inputs(repo, sp, base, [{"name": c["name"], "result": c["result"]} for c in check_dicts],
                                     survivors, items)
    try:
        rv = _review(repo, sp, sha, inputs)
    except review_mod.ReviewFailed as e:
        _stop(repo, sp, f"review failed: {e.why}", [], "environment")
        return 4

    counted = st.add_round(repo, sp.id, "refused review") if not rv.passed else None
    round_no = st.rounds(repo, sp.id)               # counted before the commit: its trailer must not count twice
    active = sp.active_acs()
    text = review_mod.render_verification(sp.id, rv.verdicts, rv.passed, rounds=round_no, sha=sha, active_ids=active,
                                          survivors=survivors, changes=items, checks=check_dicts,
                                          fault_line=fault["line"])
    path = sp.dir / "verification.md"
    path.write_text(text)
    if mutation.scan_verification(repo, path) != 0:
        _drop(repo, path)
        return _settle(repo, sp, sha, "red", ["- secrets-scan: red — verification.md holds a credential-looking line"], "red check",
                       checks=check_dicts, fault=fault, changes=items)
    rel = str(path.relative_to(repo))
    _commit(repo, [rel], f"docs(spec): verify {sp.id} (one-session round {round_no})", f"{st.ROUND_TRAILER}: {round_no}")
    met = [i for i in active if any(isinstance(e, dict) and e.get("id") == i and e.get("verdict") == "met"
                                    for e in rv.verdicts.get("criteria") or [])]
    if not rv.passed:
        return _settle(repo, sp, sha, "refused", rv.findings, "refused review", counted, checks=check_dicts, fault=fault, changes=items,
                       met=met)

    spec_now = specmod.find(repo, sp.id)
    if spec_now.status != "done":                   # done already: a change after an earlier passed review (AC-292.11)
        _mark_done(repo, spec_now)
    st.record_outcome(repo, sp.id, sha, "passed", checks=check_dicts, fault=fault, changes=items, findings=[], met=met)
    _record_run(repo, sp.id)
    return 0


def drive(repo: Path, spec_id: str, commit: str) -> int:
    """Checks, fault check, change list, review and verification of one commit; the outcome is in the state (see `wait`)."""
    sp = specmod.find(repo, spec_id)
    sha = _git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}", check=False) or commit
    last = st.load(repo, sp.id).get("last") or {}
    if last.get("commit") == sha and last.get("outcome") in ("red", "refused", "passed"):
        return 0                                  # recorded already: no round, no check, no review again (AC-292.10)
    started = st._now()
    st.update(repo, sp.id, lambda d: (d.pop("stop", None), d.pop("interrupted", None),
                                      d.__setitem__("drive", {"commit": sha, "step": "checks", "started": started,
                                                              "pid": os.getpid()})))
    try:
        return _run(repo, sp, sha)
    except checks_mod.TreeChanged as e:
        st.update(repo, sp.id, lambda d: d.__setitem__("interrupted", str(e)))
        return 1
    except Exception as e:  # noqa: BLE001  (the detached process has no reader: the state tells `wait`)
        traceback.print_exc(file=sys.stderr)
        st.update(repo, sp.id, lambda d: d.__setitem__("interrupted", f"the driver failed: {type(e).__name__}: {e}"))
        return 1
    finally:
        st.update(repo, sp.id, lambda d: d.pop("drive", None) if (d.get("drive") or {}).get("commit") == sha else None)


# ---------------- wait ----------------

def _minutes(started: str | None) -> int:
    try:
        then = dt.datetime.fromisoformat(started or "")
    except ValueError:
        return 0
    return max(0, int((dt.datetime.now(dt.timezone.utc) - then).total_seconds() // 60))


def _ending(repo: Path, sp: specmod.Spec) -> int:
    data = st.load(repo, sp.id)
    last = data.get("last") or {}
    if st.review_current(repo, sp.id):
        n = len(sp.active_acs())
        print(f"PASSED: {str(last.get('commit'))[:7]}: checks green, review passed ({n} of {n} criteria met)")
        if (last.get("fault") or {}).get("line"):
            print(last["fault"]["line"])
        listed = len(last.get("changes") or [])
        print(f"changed tests and checks: {listed} listed, all allowed" if listed else "changed tests and checks: none listed")
        print(_next_line(repo, sp))
        return 0
    stop = data.get("stop")
    if isinstance(stop, dict):
        print(f"STOPPED: {stop.get('reason')}")
        for f in stop.get("findings") or []:
            print(f)
        ship_state = _ship_state(repo, sp.id)
        if ship_state and ship_state.get("pr"):
            print(f"{ship_state['pr']} stays open and is not ready")
        else:
            print(f"no PR is opened; the commits stay on feature/{sp.id}")
        return 4
    if data.get("interrupted"):
        print(data["interrupted"])
        return 1
    if last.get("outcome") in ("red", "refused"):
        print(f"FINDINGS: round {st.rounds(repo, sp.id)} of {st.ROUND_CAP}")
        for f in last.get("findings") or []:
            print(f)
        print("fix them, commit, and submit again")
        return 1
    print(f"nothing is submitted for {_head(repo)[:7]}: run cplat component build one-session submit {sp.number}")
    return 1


def _follow(repo: Path, sp: specmod.Spec, timeout: float) -> int:
    begin = clock()
    next_progress = begin + PROGRESS_EVERY
    while True:
        drive_rec = st.load(repo, sp.id).get("drive") or {}
        if not drive_rec:
            break
        if not _alive(drive_rec.get("pid")):          # the driver ended without a result
            def clear(d: dict) -> None:
                d.pop("drive", None)
                if not (d.get("last") or {}).get("commit") == drive_rec.get("commit"):
                    d["interrupted"] = f"the driver of {str(drive_rec.get('commit'))[:7]} ended without a result: submit again"
            st.update(repo, sp.id, clear)
            break
        step = drive_rec.get("step")
        if clock() - begin >= timeout:
            print(f"TIMEOUT: {step} still running; run the wait again")
            return 2
        if clock() >= next_progress:
            print(f"WAIT: {step} ({_minutes(drive_rec.get('started'))} min)", flush=True)
            next_progress += PROGRESS_EVERY
        sleep(POLL)
    return _ending(repo, sp)


def wait(repo: Path, spec_id: str, timeout: float = waits.DEFAULT_TIMEOUT) -> int:
    sp = specmod.find(repo, spec_id)

    def body() -> tuple[int, str]:
        code = _follow(repo, sp, timeout)
        return code, {0: "reached", 2: "timeout"}.get(code, "red")

    return waits.record(repo, "component build one-session wait", body)
