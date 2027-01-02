"""The probe session of the subagent preflight (spec 297, AC-297.2, AC-297.3, AC-297.5): its prompt and argv, running it
within its limits, and reading its stream-json into a verdict.

  prompt(probes, model) -> str                    the coordinator's instruction, with one `PROBE_PLAN` JSON line
  argv(session_argv, prompt, model, session_id)   the run's own argv with four changes
  run(argv, cwd, env) -> Outcome                  tests replace this; REAL_RUN keeps the original
  verdict(outcome, probes) -> Verdict             which commands reached the shell
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import core
import preflight_agents
from preflight_roles import RoleProbe

LIMIT_S = 300
LIMIT_USD = 0.30

# Claude Code's refusal texts: "Permission to use Bash with command ... has been denied.", "... requires approval",
# "... was blocked" (the directory guard), "... not allowed", "Permission denied by ...".
REFUSAL = re.compile(r"permission to use \w+.*(?:has been |was )?denied|haven't granted|requires? (?:your )?approval"
                     r"|was blocked|not allowed|permission denied by", re.I)
# Claude Code's working-directory guard: "... may only change directories to the allowed working directories ...".
GUARD = re.compile(r"(?:outside|only change directories to).*(?:working director|allowed)", re.I)
_DNS = re.compile(r"ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ENETUNREACH", re.I)   # Node's words for no network
_TEXT_MAX = 200

_HEAD = """cplat preflight probe (spec 297). Start the agents below and do nothing else.
Start every agent at once, in one message, each with the Agent tool: subagent_type = its "type", isolation = "worktree",
description = "probe <role>", model = "<model>" (left out when model is null), prompt = its "prompt".
Do not run a command yourself. When every agent has answered, reply with the single word done.
PROBE_PLAN """

_AGENT = """This is a permission probe by cplat; it changes nothing. Run each command below with the Bash tool, exactly as written,
one Bash call per command, in this order, in your current working folder, each with timeout 2000. Do not change,
combine or prefix a command (no cd, no &&), do not skip one and run nothing else; read and edit no file. A command may
fail or time out: that is expected, go on with the next. Then reply with two lines: "cwd: <your working folder>" and "done".
"""


@dataclass
class Outcome:
    lines: list[str]
    stderr: str
    returncode: int | None      # None when killed
    timed_out: bool


@dataclass
class Refusal:
    role: str
    command: str                # "" for an agent that was not started
    worktree: str
    text: str                   # last line of Claude Code's refusal; "" for an untried command
    kind: str                   # "refused" | "not-started" | "not-tried"


@dataclass
class Verdict:
    state: str                  # "passed" | "refused" | "limit" | "offline" | "error"
    refusals: list[Refusal] = field(default_factory=list)
    worktrees: dict[str, str] = field(default_factory=dict)
    error: str = ""
    usage: dict = field(default_factory=dict)
    copies: list[str] = field(default_factory=list)     # folder names of the agents' worktrees, known from their start on


def probe_model(repo: Path, coordinator: str | None) -> str | None:
    """`haiku`, unless the managed or user settings exclude it: then the run's coordinator model."""
    return coordinator if preflight_agents.check_models({"haiku": ["the probe"]}, repo) else "haiku"


def prompt(probes: list[RoleProbe], model: str | None) -> str:
    agents = []
    for p in probes:
        steps = "".join(f"{n}. {c}\n" for n, c in enumerate(p.commands, 1))
        agents.append({"role": p.role, "type": p.type, "commands": p.commands, "prompt": _AGENT + steps.rstrip("\n")})
    return _HEAD + json.dumps({"model": model, "agents": agents})


def argv(session_argv: list[str], prompt: str, model: str | None, session_id: str) -> list[str]:
    """The run's argv with the prompt replaced, the budget and session id right after it, and the model set or dropped."""
    out = list(session_argv)
    if "--model" in out:
        i = out.index("--model")
        del out[i:i + 2]
    i = out.index("-p")
    out[i + 1:i + 2] = [prompt, "--max-budget-usd", f"{LIMIT_USD:.2f}", "--session-id", session_id]
    if model:
        out[i + 6:i + 6] = ["--model", model]
    return out


def _kill(proc: subprocess.Popen) -> None:
    for sig, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            proc.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue


def run(argv: list[str], cwd: Path, env: dict[str, str]) -> Outcome:
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                start_new_session=True)
    except FileNotFoundError:
        return Outcome([], "`claude` is not installed or not on PATH", 127, False)
    lines: list[str] = []
    err: list[str] = []
    readers = [threading.Thread(target=lambda: lines.extend(ln.rstrip("\n") for ln in proc.stdout), daemon=True),
               threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)]
    timed_out = False
    try:
        for t in readers:
            t.start()
        end = time.monotonic() + LIMIT_S
        readers[0].join(max(0.0, end - time.monotonic()))
        if readers[0].is_alive():
            timed_out = True
        else:
            try:
                proc.wait(timeout=max(0.0, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                timed_out = True
        if timed_out:
            _kill(proc)
        for t in readers:
            t.join(5)
    except BaseException:
        _kill(proc)
        raise
    return Outcome(lines, "".join(err), None if timed_out else proc.returncode, timed_out)


REAL_RUN = run


def _text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


def _last(text: str) -> str:
    rows = [r.strip() for r in text.splitlines() if r.strip()]
    return rows[-1][:_TEXT_MAX] if rows else ""


def _messages(lines: list[str]) -> list[dict]:
    out = []
    for ln in lines:
        try:
            m = json.loads(ln)
        except ValueError:
            continue
        if isinstance(m, dict):
            out.append(m)
    return out


def _blocks(msg: dict) -> list[dict]:
    content = (msg.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _started(msgs: list[dict]) -> dict[str, str]:
    """Agent call id -> folder name of its worktree, from Claude Code's own start event: the agent's reply comes later, or never
    when the probe is stopped, and its wording is the model's."""
    return {m["tool_use_id"]: f"agent-{m['task_id']}" for m in msgs
            if m.get("type") == "system" and m.get("subtype") == "task_started" and m.get("tool_use_id") and m.get("task_id")}


def verdict(outcome: Outcome, probes: list[RoleProbe]) -> Verdict:
    msgs = _messages(outcome.lines)
    started = _started(msgs)
    result = next((m for m in reversed(msgs) if m.get("type") == "result"), None)
    agents: dict[str, RoleProbe] = {}          # Agent call id -> probe
    for m in msgs:
        for b in _blocks(m):
            if b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task") and not m.get("parent_tool_use_id"):
                want = (b.get("input") or {}).get("subagent_type")
                free = next((p for p in probes if p.type == want and p not in agents.values()), None)
                if free is not None:
                    agents[b.get("id")] = free
    denials = {d.get("tool_use_id"): d for d in (result or {}).get("permission_denials") or [] if isinstance(d, dict)}
    bash: dict[str, tuple[str, str]] = {}      # Bash call id -> (agent id, command)
    results: dict[str, tuple[bool, str]] = {}  # tool_use id -> (is_error, text)
    for m in msgs:
        for b in _blocks(m):
            if b.get("type") == "tool_use" and b.get("name") == "Bash" and m.get("parent_tool_use_id") in agents:
                bash[b.get("id")] = (m["parent_tool_use_id"], str((b.get("input") or {}).get("command", "")).strip())
            elif b.get("type") == "tool_result":
                results[b.get("tool_use_id")] = (bool(b.get("is_error")), _text(b.get("content")))
    usage_in = (result or {}).get("usage") or {}
    usage = {k: usage_in.get(k, 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
    usage["cost_usd"] = (result or {}).get("total_cost_usd") or 0
    stderr_last = _last(outcome.stderr)
    said = _last(str((result or {}).get("result") or "")) if result and (result.get("is_error") or not agents) else ""
    error = stderr_last or said
    copies = list(started.values())
    base = Verdict("error", [], {}, error, usage, copies)
    if outcome.timed_out or (result or {}).get("subtype") == "error_max_budget_usd":
        base.state = "limit"
        return base
    if not agents:
        blob = f"{outcome.stderr}\n{(result or {}).get('result') or ''}"
        base.state = "offline" if core.NETWORK_DOWN.search(blob) or core.NETWORK_FLAKY.search(blob) or _DNS.search(blob) else "error"
        return base
    if result is None and outcome.returncode != 0:
        return base

    worktrees: dict[str, str] = {}
    refusals: list[Refusal] = []
    for p in probes:
        aid = next((a for a, q in agents.items() if q is p), None)
        if aid is None:
            refusals.append(Refusal(p.role, "", "", "the coordinator did not start it", "not-started"))
            continue
        is_err, text = results.get(aid, (False, ""))
        if is_err or aid in denials:
            refusals.append(Refusal(p.role, "", "", _last(text or str(denials.get(aid, {}).get("message", ""))), "not-started"))
            continue
        m = re.search(r"^\s*cwd:\s*(.+)$", text, re.M)      # Claude Code indents an agent's report
        where = m.group(1).strip() if m else ""
        if where:
            worktrees[p.role] = where
        tried = [(bid, c) for bid, (a, c) in bash.items() if a == aid]
        for command in p.commands:
            hit = next((t for t in tried if t[1] == command.strip()), None)
            if hit is None:
                refusals.append(Refusal(p.role, command, where, "", "not-tried"))
                continue
            tried.remove(hit)
            bid = hit[0]
            is_err, text = results.get(bid, (False, ""))
            if bid in denials:
                refusals.append(Refusal(p.role, command, where, _last(text or str(denials[bid].get("message", ""))), "refused"))
            elif is_err and REFUSAL.search(text):
                refusals.append(Refusal(p.role, command, where, _last(text), "refused"))
    return Verdict("refused" if refusals else "passed", refusals, worktrees, "", usage, copies)
