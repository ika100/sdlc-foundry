"""The build and the gate samples (spec 298, AC-298.5, AC-298.8): a plan task that changes the template CI workflow makes the
build check at the schedule whether a capture is possible, refresh the samples by itself after the last such task, and, when no
capture is possible, name it as a person's step at once and stop once, after the last task and before the verification.

  at_schedule(repo, sp) -> lines       after the schedule table
  after_task(repo, sp, task) -> (code, lines)     `cplat component build resolved`: exit 0, 1 (a defect of the branch), 4 (stopped)

State: `<git common dir>/cplat-gate-capture.json`, `{"<spec id>": {"run", "possible", "reason", "stopped_for"}}`.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import core
import gate_refresh
import gate_restamp
import replan
import runs
import ship
import spec as specmod

STATE_FILE = "cplat-gate-capture.json"


def _state_path(repo: Path) -> Path:
    out = core.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=repo, check=False).stdout.strip()
    return (Path(out) if out else Path(repo) / ".git") / STATE_FILE


def _load(repo: Path) -> dict:
    try:
        data = json.loads(_state_path(repo).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(repo: Path, data: dict) -> None:
    try:
        _state_path(repo).write_text(json.dumps(data, indent=2) + "\n")
    except OSError:
        pass


def workflow_tasks(repo: Path, sp: specmod.Spec) -> list[dict]:
    """The plan tasks (no `repo:`) whose files list the template workflow; none outside the platform repo."""
    if not gate_restamp.applies(repo):
        return []
    return [t for t in replan._tasks(sp) if not t.get("repo") and gate_refresh.WORKFLOW in (t.get("files") or [])]


def _person_line(reason: str, tail: str = "") -> str:
    return f"PERSON STEP: cannot capture here: {reason}; a person runs: {gate_refresh.NEXT_STEP}{tail}"


def at_schedule(repo: Path, sp: specmod.Spec) -> list[str]:
    wf = workflow_tasks(repo, sp)
    if not wf:
        return []
    run_id = runs.current_run(repo)
    state = _load(repo)
    entry = state.get(sp.id) or {}
    if run_id is None or entry.get("run") != run_id:
        out = gate_refresh.check(repo)
        entry = {"run": run_id, "possible": out.code == 0, "reason": out.reason or "", "stopped_for": entry.get("stopped_for")}
        state[sp.id] = entry
        _save(repo, state)
        if out.code != 0:
            runs.add_to(run_id, "person_steps", {"step": "gate samples capture", "reason": entry["reason"],
                                                 "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    if entry.get("possible"):
        ids = ", ".join(t["id"] for t in wf)
        return [f"gate samples: a capture is possible here; the build refreshes them after {ids} without asking"]
    return [_person_line(str(entry.get("reason") or ""),
                         " (the build goes on and stops for it once after the last task)")]


def _workflow_hash(repo: Path) -> str | None:
    try:
        return hashlib.sha256((repo / gate_refresh.WORKFLOW).read_bytes()).hexdigest()
    except OSError:
        return None


def after_task(repo: Path, sp: specmod.Spec, task: str) -> tuple[int, list[str]]:
    wf = workflow_tasks(repo, sp)
    if not wf:
        return 0, []
    fresh = specmod.find(repo, sp.id)
    wf_ids = {t["id"] for t in workflow_tasks(repo, fresh)}
    mine = [t for t in replan._tasks(fresh) if not t.get("repo")]
    if any(not t.get("done") for t in mine if t["id"] in wf_ids):
        return 0, []
    all_done = all(t.get("done") for t in mine)
    if task not in wf_ids and not all_done:
        return 0, []
    if gate_restamp._script(repo, "check").returncode == 0:
        return 0, []
    out = gate_refresh.refresh(repo)
    if out.code == 0:
        return 0, list(out.lines)
    if out.code == 1:
        ids = ", ".join(sorted(wf_ids))
        return 1, [*out.lines, f"DEFECT: the template CI fails on this branch; fix it in the task that changed "
                               f"{gate_refresh.WORKFLOW} ({ids}), then run cplat component build resolved {sp.number} {task} again"]
    reason = out.reason or "a capture is not possible here"
    if not all_done:
        return 0, [*out.lines, _person_line(reason)]
    why = f"cannot capture here: {reason}; a person runs: {gate_refresh.NEXT_STEP} in {repo}"
    state = _load(repo)
    entry = state.get(sp.id) or {}
    entry["stopped_for"] = _workflow_hash(repo)
    state[sp.id] = entry
    _save(repo, state)
    st = ship.load_state(repo)
    if st and st.get("spec") == sp.id:
        ship.escalate(repo, why, "environment")
    return 4, [*out.lines, f"STOPPED: {why}"]
