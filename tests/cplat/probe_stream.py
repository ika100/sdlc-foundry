"""Spec 297 seam: the stream of a probe session in which every command reached the shell, at zero usage.

`passing_lines(prompt)` answers the `PROBE_PLAN` line of the probe prompt. Standalone (no test-support imports), so the
autouse fixture of conftest.py and the fake `claude` of the worlds can use it without an import cycle.
"""
import json

_ZERO = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}


def _plan(prompt: str) -> dict:
    for line in prompt.splitlines():
        if line.startswith("PROBE_PLAN "):
            return json.loads(line[len("PROBE_PLAN "):])
    return {"agents": []}


def _msg(kind: str, content: list, parent: str | None = None) -> dict:
    m = {"type": kind, "message": {"content": content}}
    if parent:
        m["parent_tool_use_id"] = parent
    return m


def passing_lines(prompt: str) -> list[str]:
    plan = _plan(prompt)
    out = []
    for n, agent in enumerate(plan["agents"]):
        out.append(_msg("assistant", [{"type": "tool_use", "id": f"toolu_agent_{n}", "name": "Agent",
                                        "input": {"subagent_type": agent["type"], "isolation": "worktree",
                                                  "description": f"probe {agent['role']}", "prompt": agent["prompt"]}}]))
    for n, agent in enumerate(plan["agents"]):
        aid = f"toolu_agent_{n}"
        for k, command in enumerate(agent["commands"]):
            bid = f"toolu_{n}_{k}"
            out.append(_msg("assistant", [{"type": "tool_use", "id": bid, "name": "Bash", "input": {"command": command, "timeout": 2000}}], aid))
            out.append(_msg("user", [{"type": "tool_result", "tool_use_id": bid, "is_error": False,
                                      "content": "fatal: expected, the probe's sample fails"}], aid))
        out.append(_msg("user", [{"type": "tool_result", "tool_use_id": aid,
                                  "content": [{"type": "text", "text": f"cwd: .claude/worktrees/agent-{agent['role']}\ndone"}]}]))
    out.append({"type": "result", "subtype": "success", "is_error": False, "result": "done", "total_cost_usd": 0,
                "usage": dict(_ZERO), "permission_denials": []})
    return [json.dumps(m) for m in out]
