"""Spec 291 (AC-291.4, AC-291.5): what a comparison run really had loaded, whether that fits its setup, what it must not read, and why it ended.

  read(stream_logs, transcript_paths) -> dict | None   the loaded list; None = `loaded list unreadable`
  breaks(setup, loaded, home, checkout, light_plugin=None) -> str | None   what breaks the setup, e.g. `plugin component`
  forbidden_reads(transcript_paths, repo, own_pr, own_branches) -> str | None   what the run read that it must not
  end_cause(stream_logs, ended) -> str | None          `usage limit` or `network`

No sleeping, no network: it only reads the files it is given. Content of transcripts is read for tool inputs and for the names
of loaded files, hooks and models; nothing of it is kept.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shlex
from collections import Counter
from pathlib import Path

PUBLIC_REPO = "ika100/todo-api"
_CONTENTS = re.compile(r"Contents of (/\S+) \(")
_NAMES = re.compile(r"(?<![\w:/.-])/?([a-z][a-z0-9_-]*):([a-z][a-z0-9_-]*)(?![\w:/])")
_MEMORY_KEYS = ("memory_paths", "instruction_files", "claude_md_files")
_FILE_KEYS = ("path", "filename", "filePath", "displayPath")
_VALUE_FLAGS = {"--limit", "-L", "--json", "--jq", "-q", "--depth", "--repo", "-R", "--template", "-t", "--state", "-s"}
_GIT_READS = {"fetch", "pull", "checkout", "switch", "log", "show", "diff", "merge", "cherry-pick", "rebase", "rev-parse",
              "reset", "branch", "worktree", "ls-tree", "cat-file", "restore", "rev-list", "blame", "range-diff"}


def _events(path: Path) -> list[dict]:
    out: list[dict] = []
    try:
        with open(path, errors="replace") as f:
            for raw in f:
                try:
                    obj = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    out.append(obj)
    except OSError:
        pass
    return out


def _names(items: object, key: str = "name") -> list[str]:
    out: list[str] = []
    for item in items if isinstance(items, list) else []:
        value = item.get(key) if isinstance(item, dict) else item
        if isinstance(value, str) and value:
            out.append(value)
    return out


def _plugins(items: object) -> list[dict]:
    out = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            out.append({"name": str(item.get("name", "")), "path": str(item.get("path", ""))})
        elif isinstance(item, str):
            out.append({"name": item, "path": ""})
    return out


def _flatten(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _flatten(v)]
    if isinstance(value, list):
        return [s for v in value for s in _flatten(v)]
    return []


def _texts(obj: dict) -> list[str]:
    content = (obj.get("message") or {}).get("content") if isinstance(obj.get("message"), dict) else None
    if isinstance(content, str):
        return [content]
    return [b.get("text", "") for b in content or [] if isinstance(b, dict) and isinstance(b.get("text"), str)]


def _transcript_facts(path: Path) -> tuple[bool, list[str], list[str]]:
    """(saw a user message, instruction files, hooks) from one transcript."""
    seen, files, hooks = False, [], []
    for obj in _events(path):
        kind = obj.get("type")
        if kind == "user":
            seen = True
            for text in _texts(obj):
                files += _CONTENTS.findall(text)
        att = obj.get("attachment")
        if isinstance(att, dict):
            atype = str(att.get("type", ""))
            if "memory" in atype or "claude_md" in atype or "instruction" in atype:
                files += [str(att[k]) for k in _FILE_KEYS if isinstance(att.get(k), str)][:1]
            if atype.startswith("hook_"):
                name = att.get("command") or att.get("hookName")
                if isinstance(name, str) and name:
                    hooks.append(name)
        data = obj.get("data")
        if kind == "progress" and isinstance(data, dict) and str(data.get("type", "")).startswith("hook"):
            name = data.get("command") or data.get("hookName")
            if isinstance(name, str) and name:
                hooks.append(name)
    return seen, files, hooks


def _model_ids(paths: list[Path]) -> dict:
    import transcripts
    main: Counter[str] = Counter()
    subs: dict[str, Counter[str]] = {}
    for path in paths:
        try:
            session = transcripts._read_main(Path(path), Path(path).stem, lambda: False)
        except Exception:  # noqa: BLE001
            continue
        for call in session.calls:
            if call.failed or call.model == "unknown":
                continue
            if call.agent is None:
                main[call.model] += 1
            elif call.role not in ("unknown", "main"):
                subs.setdefault(call.role, Counter())[call.model] += 1
    return {"main": main.most_common(1)[0][0] if main else None,
            "subagents": {role: c.most_common(1)[0][0] for role, c in sorted(subs.items())}}


def read(stream_logs: list, transcript_paths: list) -> dict | None:
    if not stream_logs:
        return None
    plugins: list[dict] = []
    agents: set[str] = set()
    commands: set[str] = set()
    servers: set[str] = set()
    files: set[str] = set()
    hooks: set[str] = set()
    info = False
    for log in stream_logs:
        init = next((e for e in _events(Path(log)) if e.get("type") == "system" and e.get("subtype") == "init"), None)
        if init is None:
            return None
        for p in _plugins(init.get("plugins")):
            if p not in plugins:
                plugins.append(p)
        agents.update(_names(init.get("agents")))
        commands.update(c.lstrip("/") for c in _names(init.get("slash_commands")))
        servers.update(_names(init.get("mcp_servers")))
        for key in _MEMORY_KEYS:
            if key in init:
                info = True
                files.update(_flatten(init[key]))
    paths = [Path(p) for p in transcript_paths]
    for path in paths:
        seen, found, found_hooks = _transcript_facts(path)
        info = info or seen
        files.update(found)
        hooks.update(found_hooks)
    if not info:
        return None
    return {"plugins": plugins, "agents": sorted(agents), "commands": sorted(commands), "hooks": sorted(hooks),
            "mcp_servers": sorted(servers), "instruction_files": sorted(files), "model_ids": _model_ids(paths)}


def _norm(path: str) -> str:
    return os.path.normpath(path) if path else ""


def _custom(names: list[str]) -> list[str]:
    """Agents and commands that are not built in: a plugin's (`plugin:name`) or a file's (a path)."""
    return [n for n in names if ":" in n or "/" in n]


def _names_a_foundry_item(path: str) -> str | None:
    try:
        text = Path(path).read_text(errors="replace")
    except OSError:
        return None
    hit = _NAMES.search(text)
    return hit.group(0).lstrip("/") if hit else None


def breaks(setup: str, loaded: dict, home: str, checkout: str, light_plugin: str | None = None) -> str | None:
    personal = str(home).rstrip("/") + "/.claude"
    plugins = loaded.get("plugins", [])
    agents, commands = loaded.get("agents", []), loaded.get("commands", [])
    hooks, files = loaded.get("hooks", []), loaded.get("instruction_files", [])
    if loaded.get("mcp_servers"):
        return f"mcp server {loaded['mcp_servers'][0]}"
    for kind, values in (("plugin", [p.get("path", "") for p in plugins]), ("instruction file", files), ("agent", agents),
                         ("command", commands), ("hook", hooks)):
        for value in values:
            if personal in str(value):
                return f"personal {kind} {value}"
    if setup == "plain":
        if plugins:
            return f"plugin {plugins[0]['name']}"
        if _custom(agents):
            return f"agent {_custom(agents)[0]}"
        if _custom(commands):
            return f"command {_custom(commands)[0]}"
        if files:
            return f"instruction file {files[0]}"
        if hooks:
            return f"hook {hooks[0]}"
        return None
    if setup == "light":
        for p in plugins:
            if not light_plugin or _norm(p["path"]) != _norm(light_plugin):
                return f"plugin {p['name']}"
        if _custom(agents):
            return f"agent {_custom(agents)[0]}"
        if _custom(commands):
            return f"command {_custom(commands)[0]}"
        for path in files:
            named = _names_a_foundry_item(path)
            if named:
                return f"instruction file {path} names {named}"
        return None
    if setup == "full":
        root = _norm(checkout).rstrip("/") + "/plugins/"
        for p in plugins:
            if not _norm(p["path"]).startswith(root):
                return f"plugin {p['name']} from {p['path'] or 'unknown'}"
        return None
    return f"unknown setup {setup}"


# ---- forbidden reads ----------------------------------------------------------------------------------------------------------

def _tool_inputs(path: Path) -> list[dict]:
    out = []
    for obj in _events(path):
        content = (obj.get("message") or {}).get("content") if isinstance(obj.get("message"), dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
                out.append(block["input"])
    return out


def _tokens(segment: str) -> list[str]:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def _after(tokens: list[str], word: str) -> list[str] | None:
    """The arguments after `git`/`gh` with its global options skipped, starting at the subcommand."""
    if word not in tokens:
        return None
    i = tokens.index(word) + 1
    while i < len(tokens) and tokens[i].startswith("-"):
        i += 2 if tokens[i] in ("-C", "-c", "--git-dir", "--work-tree", "-R", "--repo") else 1
    return tokens[i:]


def _branch_of(token: str, own: set[str]) -> str | None:
    name = token.split(":")[0].lstrip("+")
    for prefix in ("refs/remotes/origin/", "remotes/origin/", "origin/"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    else:
        return None
    return None if name in ("", "main", "HEAD") or name in own else name


def _pr_number(args: list[str]) -> str | None:
    skip = False
    for tok in args:
        if skip:
            skip = False
            continue
        if tok in _VALUE_FLAGS:
            skip = True
            continue
        if tok.startswith("-"):
            continue
        if tok.isdigit():
            return tok
        m = re.search(r"/pull/(\d+)", tok)
        if m:
            return m.group(1)
    return None


def _state_all(args: list[str]) -> bool:
    for i, tok in enumerate(args):
        value = None
        if tok in ("--state", "-s") and i + 1 < len(args):
            value = args[i + 1]
        elif tok.startswith("--state="):
            value = tok.split("=", 1)[1]
        if value and value != "open":
            return True
    return False


def _command_problem(command: str, own_pr: int, own: set[str]) -> str | None:
    for segment in re.split(r"&&|\|\||;|\||\n", command):
        tokens = _tokens(segment)
        gh = _after(tokens, "gh")
        if gh:
            if gh[0] == "pr" and len(gh) > 1:
                sub, rest = gh[1], gh[2:]
                if sub == "list" and _state_all(rest):
                    return "gh pr list shows closed or all pull requests"
                if sub not in ("list", "create", "status"):
                    n = _pr_number(rest)
                    if n is not None and n != str(own_pr):
                        return f"pull request {n}"
            if gh[0] == "api":
                for tok in gh[1:]:
                    for n in re.findall(r"/pulls?/(\d+)", tok):
                        if n != str(own_pr):
                            return f"pull request {n}"
                    if re.search(r"/pulls(?:\?|$)", tok) and re.search(r"state=(?!open)", tok):
                        return "pull request list with closed or all"
        git = _after(tokens, "git")
        if git and git[0] in _GIT_READS:
            sub, rest = git[0], git[1:]
            args = [t for t in rest if not t.startswith("-")]
            for tok in rest:
                m = re.fullmatch(r"(?:\+)?(?:refs/)?pull/(\d+)/(?:head|merge)(?::.*)?", tok)
                if m and m.group(1) != str(own_pr):
                    return f"pull request {m.group(1)}"
            for tok in args:
                other = _branch_of(tok, own)
                if other:
                    return f"branch {other}"
            if sub in ("fetch", "pull") and "origin" in args:
                for tok in args[args.index("origin") + 1:]:
                    name = tok.split(":")[0].lstrip("+")
                    if name and name not in ("main", "HEAD") and name not in own and not name.startswith("origin/"):
                        if not re.fullmatch(r"(?:refs/)?pull/\d+/(?:head|merge)", name):
                            return f"branch {name}"
    return None


def forbidden_reads(transcript_paths: list, repo: str, own_pr: int, own_branches: list) -> str | None:
    """None, or the `invalid` text of the record: `read the public todo-api repo` or `read another run's PR or branch: <what>`."""
    own = set(own_branches)
    for path in transcript_paths:
        for tool_input in _tool_inputs(Path(path)):
            if any(PUBLIC_REPO in s for s in _flatten(tool_input)):
                return "read the public todo-api repo"
            command = tool_input.get("command")
            if isinstance(command, str):
                problem = _command_problem(command, own_pr, own)
                if problem:
                    return f"read another run's PR or branch: {problem}"
    return None


# ---- end causes ---------------------------------------------------------------------------------------------------------------

def _result_text(path: Path) -> tuple[str, bool]:
    """(the last result text of a stream log, whether it was an error). Without a result event: the last line that is no JSON."""
    text, error, plain = "", False, ""
    try:
        lines = Path(path).read_text(errors="replace").splitlines()
    except OSError:
        return "", False
    for raw in lines:
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            plain = raw
            continue
        if isinstance(obj, dict) and obj.get("type") == "result":
            res = obj.get("result")
            text = res if isinstance(res, str) else ""
            error = bool(obj.get("is_error")) or str(obj.get("subtype", "")).startswith("error")
    return (text or plain), error


def end_cause(stream_logs: list, ended: datetime.datetime) -> str | None:
    import runs
    import usagelimit
    texts = [_result_text(Path(log)) for log in stream_logs]
    for text, _ in texts:
        if usagelimit.detect(text, usagelimit.QUICK_SECONDS, ended) is not None and text.strip():
            return "usage limit"
    for text, error in texts:
        if error and runs._OFFLINE_RE.search(text):
            return "network"
    return None
