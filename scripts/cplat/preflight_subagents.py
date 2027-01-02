"""The probe step of the subagent preflight (spec 297, AC-297.1 to AC-297.6): its order, the fixes, the output lines and the
run-log section.

  check(repo, command, specs, agents, run) -> (category, detail) | None

The pieces are in `preflight_roles` (the commands), `preflight_session` (the session and its verdict),
`preflight_snapshot` (the repo state and the clean-up) and `preflight_probe_cache` (the 60-minute record).
"""
from __future__ import annotations

import json
import os
import re
import signal
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

import core
import denyrules
import preflight_probe_cache as cache
import preflight_rules
import preflight_session as session
import preflight_snapshot as snapshot
import runs
from preflight_agents import BUILD_ROLES, Agent
from preflight_roles import RoleProbe, lines, role_commands

if TYPE_CHECKING:
    from preflight import RunContext

CATEGORY = "subagent-probe"
_ATTENDED = "run the command attended"
_NOT_TRIED_FIX = "run again; if it repeats, run the command attended"
_PATH = re.compile(r"""['"`](/[^'"`]+)['"`]""")
_USAGE = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def _raise_interrupt(signum: int, frame: object) -> None:
    raise KeyboardInterrupt


def _fix(repo: Path, run: RunContext, probe: RoleProbe, refusal: session.Refusal, agents: list[Agent]) -> str:
    """The first fix that applies (design: fixes 1 to 4); it contains no `: `."""
    refusals = preflight_rules._refusals(repo, run.deny)
    if refusal.kind == "not-started":
        mine = [a for a in agents if a.role == refusal.role]
        for _, path, kind, rule in refusals:
            if kind == "deny" and preflight_rules._agent_rule(rule, mine) is not None:
                return f'remove "{rule}" from {path}'
        return f"check the {refusal.role} definition {probe.definition} ({probe.layer}), or pass its plugin with --plugin-dir"
    if refusal.kind == "not-tried":
        return _NOT_TRIED_FIX
    for layer, path, _, rule in refusals:
        if denyrules.refuses(rule, refusal.command):
            return _ATTENDED if layer == "run" else f'remove or narrow "{rule}" in {path}'
    if session.GUARD.search(refusal.text):
        named = _PATH.search(refusal.text)
        return f"pass {named.group(1) if named else f'{repo}/.claude/worktrees'} with --add-dir"
    command = refusal.command
    words = command.split()
    pattern = preflight_rules._PATTERNS.get(command)
    if pattern is None:
        pattern = f"Bash({command})" if command.startswith("devbox run ") else f"Bash({' '.join(words[:2])} *)"
    return f'add "{pattern}" to permissions.allow in {repo}/.claude/settings.json'


def _detail(repo: Path, refusal: session.Refusal, worktree: str, fix: str) -> str:
    if refusal.kind == "not-started":
        return f"{refusal.role} could not be started in {repo}/.claude/worktrees ({refusal.text}): {fix}"
    if refusal.kind == "not-tried":
        return f'{refusal.role} did not try "{refusal.command}" in {worktree}: {fix}'
    return f'{refusal.role} was refused "{refusal.command}" in {worktree} ({refusal.text}): {fix}'


def _flags(repo: Path, command: str, run: RunContext, model: str | None) -> dict:
    flags = {"command": command, "allow": list(run.allow), "deny": list(run.deny), "plugin_dirs": list(run.plugin_dirs),
             "add_dirs": [d for d in run.add_dirs if Path(d) != repo], "model": model}   # a unit's own folder is no input
    return json.loads(json.dumps(flags).replace(str(repo), "<repo>"))


def _log(run: RunContext, state: str, at: str, probes: list[RoleProbe], shown: list[str], model: str | None, *,
         session_id: str | None = None, worktrees: dict[str, str] | None = None, refusals: list[dict] | None = None,
         usage: dict | None = None, duration: float = 0.0) -> None:
    """The section `preflight.probe`, merged into `preflight` so that `model_calls` stays."""
    worktrees = worktrees or {}
    usage = usage or {}
    section = {
        "state": state, "at": at, "session_id": session_id, "model": model, "lines": shown,
        "agents": [{"role": p.role, "type": p.type, "definition": str(p.definition) if p.definition else None,
                    "worktree": worktrees.get(p.role), "commands": p.commands} for p in probes],
        "refusals": refusals or [],
        **{k: usage.get(k, 0) for k in _USAGE}, "cost_usd": usage.get("cost_usd", 0.0), "duration_s": round(duration, 1),
    }
    record = runs.active(run.run_id) or {}
    preflight = dict(record.get("preflight") or {})
    preflight["probe"] = section
    runs.set_section(run.run_id, "preflight", preflight)


def _minutes(at) -> int:
    return max(0, int((cache._now() - (at if at.tzinfo else at.replace(tzinfo=cache.dt.timezone.utc))).total_seconds() // 60))


def _failure(repo: Path, v: session.Verdict, probes: list[RoleProbe], agents: list[Agent], run: RunContext) \
        -> tuple[str, list[dict]]:
    """The detail of a `refused` verdict and every refusal with its fix, for the run log."""
    by_role = {p.role: p for p in probes}
    details: list[str] = []
    logged: list[dict] = []
    for r in v.refusals:
        worktree = r.worktree or v.worktrees.get(r.role) or f"{repo}/.claude/worktrees/agent-*"
        fix = _fix(repo, run, by_role[r.role], r, agents)
        details.append(_detail(repo, r, worktree, fix))
        logged.append({"role": r.role, "command": r.command, "worktree": worktree, "refusal": r.text, "fix": fix})
    detail = details[0]
    if len(details) > 1:
        detail += f" (+{len(details) - 1} more refused; see the run log)"
    return detail, logged


def check(repo: Path, command: str, specs: list[str], agents: list[Agent], run: RunContext) -> tuple[str, str] | None:
    repo = Path(repo)
    session_argv = getattr(run, "session_argv", None)
    probes = role_commands(repo, specs, [a for a in agents if a.role in BUILD_ROLES and a.bash], _default_branch(repo))
    if not probes or not session_argv:
        return None
    shown = lines(probes)
    for line in shown:
        print(line, flush=True)
    model = session.probe_model(repo, run.model)
    clone, inputs = cache.clone_key(repo), cache.inputs_key(repo, probes, _flags(repo, command, run, model))
    found = cache.reserve(clone, inputs)
    if found is not None:
        at = found.at.isoformat()
        if found.inputs == inputs and found.state == "passed":
            print(f"preflight: probe passed {_minutes(found.at)} min ago; not repeated", flush=True)
            _log(run, "cached-passed", at, probes, shown, model)
            return None
        if found.inputs == inputs and found.state == "failed":
            _log(run, "cached-failed", at, probes, shown, model)
            return CATEGORY, found.detail or ""
        cache.settle(clone, found)          # the answer stays for its 60 minutes: one probe session per clone in that time
        print(f"preflight: probe skipped: last probe {_minutes(found.at)} min ago, inputs changed", flush=True)
        _log(run, "skipped", at, probes, shown, model)
        return None

    before = snapshot.take(repo)
    started = cache._now()
    t0 = time.monotonic()
    sid = str(uuid.uuid4())
    answer: cache.Record | None = None
    left: list[str] = []
    ran_in: list[str] = []
    old = None
    try:
        try:
            old = signal.signal(signal.SIGTERM, _raise_interrupt)
        except ValueError:          # not the main thread: no handler to install
            old = None
        try:
            outcome = session.run(session.argv(list(session_argv), session.prompt(probes, model), model, sid), repo,
                                  core.repo_env() | dict(getattr(run, "session_env", {}) or {}))
            v = session.verdict(outcome, probes)
            ran_in = [*v.copies, *v.worktrees.values()]
        finally:
            snapshot.clean_up(repo, before, ran_in)
            left = snapshot.differences(repo, before)
        duration = time.monotonic() - t0
        state, failure, refusals = v.state, None, []
        if left:
            state = "left-changed"
            failure = (CATEGORY, f"the probe left {', '.join(left)} changed in {repo} and could not undo it: "
                                 "restore it by hand, then run again")
        elif v.state == "refused":
            detail, refusals = _failure(repo, v, probes, agents, run)
            failure = (CATEGORY, detail)
        elif v.state == "limit":
            failure = (CATEGORY, "the probe did not finish within 300 s (or USD 0.30): run again after 60 min; "
                                 "if it repeats, run the command attended")
        elif v.state == "offline":
            failure = ("model-unreachable", f"could not reach the model API ({v.error or 'no answer'}): "
                                            "check the network, then run again")
        elif v.state == "error":
            failure = (CATEGORY, f"the probe session failed ({v.error or 'no answer'}): run again; "
                                 "if it repeats, run the command attended")
        if state != "offline":
            answer = cache.Record("failed" if failure else "passed", started, inputs, failure[1] if failure else None,
                                  os.getpid())
        _log(run, state, started.isoformat(), probes, shown, model, session_id=sid, worktrees=v.worktrees,
             refusals=refusals, usage=v.usage, duration=duration)
        if failure is None:
            print(f"preflight: probe passed ({len(probes)} agents, {sum(len(p.commands) for p in probes)} commands)", flush=True)
        return failure
    finally:
        cache.settle(clone, answer)
        if old is not None:
            signal.signal(signal.SIGTERM, old)


def _default_branch(repo: Path) -> str:
    import preflight
    return preflight.default_branch(repo)
