"""Spec 297 acceptance tests: shared helpers (a probe world, a stream builder, a fake probe session).

The new modules (`preflight_roles`, `preflight_session`, `preflight_snapshot`, `preflight_probe_cache`,
`preflight_subagents`) are imported inside the tests and helpers, so that a module that does not exist yet fails the
test that needs it and not the collection of the others. Nothing here starts a real `claude`: `Probe.install` replaces
`preflight_session.run` with `Probe.run`, which answers from the `PROBE_PLAN` line of the prompt (design.md "Test seams").
"""
import json
import subprocess
from pathlib import Path

from pf207_support import Env, Seams, mod, override_all
from units131_support import SPEC_ID

ZERO_USAGE = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
RUN_ARGV = ["claude", "-p", "/component:build 007", "--permission-mode", "acceptEdits", "--output-format", "stream-json",
            "--verbose", "--add-dir", "/extra/one", "--model", "sonnet", "--plugin-dir", "/plugins/svc",
            "--settings", '{"permissions": {"allow": ["Read(//plugins/svc/**)"]}}',
            "--allowedTools", "Bash(devbox run *)", "Bash(cplat *)", "--disallowedTools", "Bash(git push *)"]


def plan_of(prompt: str) -> dict:
    """The JSON after `PROBE_PLAN ` in the probe prompt (the coordinator's instruction)."""
    for line in prompt.splitlines():
        if line.startswith("PROBE_PLAN "):
            return json.loads(line[len("PROBE_PLAN "):])
    raise AssertionError("no PROBE_PLAN line in the probe prompt")


def prompt_of(argv: list[str]) -> str:
    return argv[argv.index("-p") + 1]


def _msg(kind, content, parent=None):
    m = {"type": kind, "message": {"content": content}}
    if parent:
        m["parent_tool_use_id"] = parent
    return m


def stream(plan: dict, *, refuse=None, refuse_by_denial=None, not_started=(), skip=(), cwd="{repo}/.claude/worktrees/agent-{role}",
           subtype="success", cost=0.05, repo="/repo") -> list[str]:
    """The stream-json of a probe whose agents all reached the shell, except:

    refuse: {(role, command): text}       the Bash tool_result is an error with this text
    refuse_by_denial: {(role, command): text}   the command is in `permission_denials` (no error result)
    not_started: roles whose Agent call failed
    skip: {(role, command)} the agent never called Bash for it
    """
    refuse, refuse_by_denial = refuse or {}, refuse_by_denial or {}
    out, denials = [], []
    for n, agent in enumerate(plan["agents"]):
        role, aid = agent["role"], f"toolu_agent_{n}"
        out.append(_msg("assistant", [{"type": "tool_use", "id": aid, "name": "Agent",
                                        "input": {"subagent_type": agent["type"], "isolation": "worktree",
                                                  "description": f"probe {role}", "prompt": agent["prompt"]}}]))
    for n, agent in enumerate(plan["agents"]):
        role, aid = agent["role"], f"toolu_agent_{n}"
        if role in not_started:
            out.append(_msg("user", [{"type": "tool_result", "tool_use_id": aid, "is_error": True,
                                      "content": f"Agent type '{agent['type']}' not found"}]))
            continue
        for k, command in enumerate(agent["commands"]):
            if (role, command) in skip:
                continue
            bid = f"toolu_{n}_{k}"
            out.append(_msg("assistant", [{"type": "tool_use", "id": bid, "name": "Bash", "input": {"command": command, "timeout": 2000}}], aid))
            if (role, command) in refuse:
                out.append(_msg("user", [{"type": "tool_result", "tool_use_id": bid, "is_error": True, "content": refuse[(role, command)]}], aid))
            elif (role, command) in refuse_by_denial:
                text = refuse_by_denial[(role, command)]
                out.append(_msg("user", [{"type": "tool_result", "tool_use_id": bid, "is_error": True, "content": text}], aid))
                denials.append({"tool_name": "Bash", "tool_use_id": bid, "tool_input": {"command": command}})
            else:
                out.append(_msg("user", [{"type": "tool_result", "tool_use_id": bid, "is_error": False, "content": "fatal: expected, the probe's sample fails"}], aid))
        where = cwd.format(repo=repo, role=role)
        out.append(_msg("user", [{"type": "tool_result", "tool_use_id": aid, "content": [{"type": "text", "text": f"cwd: {where}\ndone"}]}]))
    out.append({"type": "result", "subtype": subtype, "is_error": subtype != "success", "result": "done", "total_cost_usd": cost,
                "usage": {**ZERO_USAGE, "input_tokens": 100, "output_tokens": 20}, "permission_denials": denials})
    return [json.dumps(m) for m in out]


class Probe:
    """A world with a repo, agent definitions for every role, a seam for the probe session, and the cache under the test's
    XDG_CACHE_HOME. `run(argv, cwd, env)` is the fake `preflight_session.run`."""

    def __init__(self, tmp_path, monkeypatch, command="/component:build"):
        self.tmp, self.mp, self.command = tmp_path, monkeypatch, command
        self.env = Env(tmp_path, monkeypatch)
        self.repo = self.env.repo
        answers = self.repo / ".copier-answers.yml"      # the roles are the `svc` ones (`svc:coder`, as the tests name them)
        answers.write_text(answers.read_text().replace("templates/service-go", "templates/service-python"))
        git_out(self.repo, "add", ".copier-answers.yml")
        git_out(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qm", "shape: service-python")
        self.seams = Seams(tmp_path, monkeypatch).install()
        self.seams.trust(self.repo)
        self.calls: list[tuple[list[str], Path, dict]] = []
        self.answer = {}                  # keyword arguments of `stream`
        self.outcome = None               # a ready Outcome, instead of the passing stream
        self.effect = None                # a callable(repo) run inside the session: what the probe's agents leave behind
        self.error = None                 # an exception the session raises
        override_all(self.repo, "haiku")
        self.mp.setattr(mod("preflight_session"), "run", self.run)

    def run(self, argv, cwd, env):
        self.calls.append((list(argv), Path(cwd), dict(env)))
        if self.effect:
            self.effect(Path(cwd))
        if self.error:
            raise self.error
        if self.outcome is not None:
            return self.outcome
        ps = mod("preflight_session")
        return ps.Outcome(lines=stream(plan_of(prompt_of(argv)), repo=str(self.repo), **self.answer), stderr="", returncode=0, timed_out=False)

    # ---- the step
    def agents(self, repo=None):
        pa = mod("preflight_agents")
        folder = repo or self.repo
        return [pa.resolve(folder, role, type_, []) for role, type_ in pa.roles(folder, self.command)]

    def ctx(self, **kw):
        kw.setdefault("session_argv", list(RUN_ARGV))
        kw.setdefault("session_env", {"CPLAT_HEADLESS": "1"})
        return self.env.ctx(self.command, **kw)

    def step(self, ctx=None):
        """`preflight_subagents.check` as `preflight.check` calls it: (category, detail) or None."""
        mod("preflight_subagents")
        self.env.arm()
        return mod("preflight_subagents").check(self.repo, self.command, [SPEC_ID], self.agents(), ctx or self.ctx())

    def full(self, ctx=None):
        """The whole `preflight.check`: a `Failure` or None."""
        mod("preflight_subagents")
        return self.env.check(self.command, ctx=ctx or self.ctx())

    def sessions(self):
        return len(self.calls)

    def plan(self):
        return plan_of(prompt_of(self.calls[0][0]))


def git_out(repo, *args) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout


def repo_state(repo) -> dict:
    """Everything AC-297.4 lists: worktrees, branches and refs, working tree, index, stash (and the settings files)."""
    files = {}
    for p in sorted(Path(repo).rglob("*")):
        rel = p.relative_to(repo)
        if ".git" in rel.parts or not p.is_file():
            continue
        files[str(rel)] = p.read_bytes()
    return {"worktrees": git_out(repo, "worktree", "list", "--porcelain"),
            "refs": git_out(repo, "for-each-ref", "--format=%(refname) %(objectname)"),
            "status": git_out(repo, "status", "--porcelain", "--untracked-files=all"),
            "index": git_out(repo, "ls-files", "--stage"), "stash": git_out(repo, "stash", "list"),
            "head": git_out(repo, "rev-parse", "HEAD"), "files": files}


def leave_agent_worktree(repo: Path, role="coder", commit=True):
    """What a probe agent may leave behind: a worktree under .claude/worktrees with a new branch (and a commit)."""
    folder = Path(repo) / ".claude" / "worktrees" / f"agent-{role}"
    folder.parent.mkdir(parents=True, exist_ok=True)
    git_out(repo, "worktree", "add", "-q", "-b", f"worktree-agent-{role}", str(folder))
    if commit:
        (folder / "probe.txt").write_text("x\n")
        git_out(folder, "add", "probe.txt")
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qm", "probe"], cwd=folder, check=True)
    return folder
