"""Which plugins a repo needs and which of them Claude Code would load there (#1339, #1342, #1345).

A plugin counts for a repo when installed_plugins.json holds an entry for it whose scope is not `project`/`local`, or
whose `projectPath` is the repo (its root or its main checkout): an install for a parent folder does not count (#1345).
A folder named in CPLAT_PLUGIN_DIRS (a `--plugin-dir` session) counts too. Without an install record nothing can be
known, so the checks pass; `CPLAT_PLUGIN_CHECK=off` turns them off (a session loaded with `--plugin-dir` by hand).

`cplat component ready [--clean]` is the pre-flight of /component:spec and /component:plan: the shape's agents' plugins
are loaded, and with --clean the working tree is clean once a `.claude/settings.json` that only `claude plugin install`
reformatted (same JSON) is restored (#1341)."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import core
from core import PLATFORM_ROOT, PlatformError, run

MARKETPLACE = "sdlc-foundry"
SETTINGS = ".claude/settings.json"
PROJECT_SCOPES = ("project", "local")


def _plugins_dir() -> Path:
    if base := os.environ.get("CLAUDE_CONFIG_DIR"):
        return Path(base) / "plugins"
    return Path(os.environ.get("HOME") or Path.home()) / ".claude" / "plugins"


def record() -> dict[str, list[dict]] | None:
    """installed_plugins.json as `{name@marketplace: [entry]}`; None when there is none, or the check is off."""
    if os.environ.get("CPLAT_PLUGIN_CHECK", "").lower() in ("off", "0", "false"):
        return None
    try:
        data = json.loads((_plugins_dir() / "installed_plugins.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    plugins = data.get("plugins") if isinstance(data.get("plugins"), dict) else data
    return {k: [e for e in (v if isinstance(v, list) else [v]) if isinstance(e, dict)] for k, v in plugins.items()}


def roots(repo: Path) -> set[Path]:
    """The paths a project-scope install of this repo may name: the folder, its git root and its main checkout."""
    out = {repo.resolve()}
    if not repo.is_dir():
        return out
    top = run(["git", "rev-parse", "--show-toplevel"], cwd=repo, check=False).stdout.strip()
    if top:
        out.add(Path(top).resolve())
    common = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=repo, check=False).stdout.strip()
    if common and Path(common).name == ".git":
        out.add(Path(common).resolve().parent)
    return out


def available(repo: Path) -> set[str] | None:
    """The `name@marketplace` keys Claude Code loads in `repo`, plus `name@*` per CPLAT_PLUGIN_DIRS folder; None: unknown."""
    rec = record()
    if rec is None:
        return None
    here = roots(repo)
    out: set[str] = set()
    for key, entries in rec.items():
        for e in entries:
            path = e.get("installPath")
            if isinstance(path, str) and not Path(path).exists():
                continue
            if e.get("scope") not in PROJECT_SCOPES:
                out.add(key)
            elif isinstance(e.get("projectPath"), str) and Path(e["projectPath"]).resolve() in here:
                out.add(key)
    for d in (d for d in os.environ.get("CPLAT_PLUGIN_DIRS", "").split(os.pathsep) if d):
        try:
            name = json.loads((Path(d) / ".claude-plugin" / "plugin.json").read_text()).get("name")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(name, str) and name:
            out.add(f"{name}@*")
    return out


def enabled(settings_file: Path) -> list[str]:
    """The plugin keys a settings file enables (`enabledPlugins` set to true)."""
    try:
        data = json.loads(settings_file.read_text())
    except (OSError, ValueError):
        return []
    plugins = data.get("enabledPlugins") if isinstance(data, dict) else None
    return sorted(k for k, v in plugins.items() if v is True) if isinstance(plugins, dict) else []


def _name(key: str) -> str:
    return key.split("@")[0]


def agent_plugins(agents: dict[str, str], marketplace: str = MARKETPLACE) -> list[str]:
    """`name@marketplace` of every plugin an agent table names, e.g. svc-java:coder → svc-java@sdlc-foundry."""
    return sorted({f"{a.split(':')[0]}@{marketplace}" for a in agents.values()}, key=_name)


def shape_plugins(shape: str) -> list[str]:
    """The plugins a new repo of `shape` needs: those its template enables and those of the shape's agents."""
    import shapecmd
    entry = core.registry.get(shape)
    keys = set(agent_plugins(shapecmd.agents_for(shape))) if entry.get("template") not in ("system", "cluster-gitops") else set()
    if entry.get("template"):
        base = PLATFORM_ROOT / "templates" / entry["template"] / ".claude"
        for f in (base / "settings.json", base / "settings.json.jinja"):
            keys.update(enabled(f))
    return sorted(keys, key=_name)


def repo_agent_plugins(repo: Path) -> list[str]:
    """The plugins of the agents the /component:* orchestrators start in `repo`; [] without a shape or for a gitops repo."""
    import shapecmd
    try:
        route = shapecmd.route(repo)
    except PlatformError:
        return []
    if route.get("unsupported"):
        return []
    markets = {k.split("@")[0]: k.split("@", 1)[1] for k in enabled(repo / SETTINGS) if "@" in k}
    return sorted({f"{p}@{markets.get(p, MARKETPLACE)}" for p in (a.split(":")[0] for a in route["agents"].values())}, key=_name)


def missing(repo: Path, keys: list[str]) -> list[str] | None:
    """The keys Claude Code would not load in `repo`; None when no install record says."""
    have = available(repo)
    if have is None:
        return None
    return [k for k in keys if k not in have and f"{k.split('@')[0]}@*" not in have]


def elsewhere(repo: Path, keys: list[str]) -> dict[str, list[str]]:
    """#1888: per key, the folders it is installed for with a project or local install that does not count for `repo`."""
    rec = record() or {}
    here = roots(repo)
    out: dict[str, list[str]] = {}
    for k in keys:
        for e in rec.get(k, []):
            path, folder = e.get("installPath"), e.get("projectPath")
            if e.get("scope") not in PROJECT_SCOPES or not isinstance(folder, str):
                continue
            if (isinstance(path, str) and not Path(path).exists()) or Path(folder).resolve() in here:
                continue
            if folder not in out.setdefault(k, []):
                out[k].append(folder)
    return {k: v for k, v in out.items() if v}


def elsewhere_note(repo: Path, gone: list[str]) -> str:
    """#1888: why a plugin that `claude plugin list` shows as enabled is still missing; "" when no install explains it."""
    other = elsewhere(repo, gone)
    if not other:
        return ""
    each = "; ".join(f"{_name(k)} only for {', '.join(v)}" for k, v in other.items())
    return f"installed only for another folder ({each}); a project install does not count for other repos"


def install_hint(keys: list[str], repo: Path | None = None) -> str:
    """The install commands (user scope: they leave the repo's .claude/settings.json as it is, #1341) and the restart."""
    cmds = " && ".join(f"claude plugin install {k}" for k in keys)
    where = f"start a new Claude Code session in {repo}" if repo else "start a new Claude Code session"
    return f"{cmds}, then {where} (a running session never loads plugins installed after it started)"


def settings_reformatted(repo: Path) -> bool:
    """True when `.claude/settings.json` differs from HEAD in formatting or key order only (the same JSON)."""
    head = run(["git", "show", f"HEAD:{SETTINGS}"], cwd=repo, check=False)
    if head.returncode != 0:
        return False
    try:
        return json.loads(head.stdout) == json.loads((repo / SETTINGS).read_text())
    except (OSError, ValueError):
        return False


def dirty(repo: Path) -> tuple[list[str], list[str]]:
    """`(dirty paths, lines of what was done)`: a reformatted-only `.claude/settings.json` is restored, not reported."""
    lines = run(["git", "status", "--porcelain"], cwd=repo).stdout.splitlines()
    paths = [ln[3:].strip().strip('"') for ln in lines if ln.strip()]
    done: list[str] = []
    if SETTINGS in paths and settings_reformatted(repo):
        run(["git", "checkout", "-q", "HEAD", "--", SETTINGS], cwd=repo)
        paths.remove(SETTINGS)
        done.append(f"restored {SETTINGS}: only its formatting had changed (the same JSON, e.g. after claude plugin install)")
    return paths, done


def ready(repo: Path, clean: bool) -> tuple[bool, list[str]]:
    """`(ok, lines)` of the pre-flight: the agents' plugins are loaded here; with `clean`, the working tree is clean."""
    ok, out = True, []
    keys = repo_agent_plugins(repo)
    gone = missing(repo, keys) if keys else []
    if gone:
        ok = False
        out.append(f"plugins missing: {', '.join(gone)} (agents of this shape come from them), not installed for {repo}")
        if note := elsewhere_note(repo, gone):
            out.append(note)
        out.append(f"fix: {install_hint(gone, repo)}")
    elif keys:
        out.append(f"plugins: {', '.join(k.split('@')[0] for k in keys)}" + (" (no install record: not checked)" if gone is None else ""))
    if clean:
        paths, done = dirty(repo)
        out += done
        if paths:
            ok = False
            out.append(f"working tree not clean: {', '.join(paths[:10])}" + (f" and {len(paths) - 10} more" if len(paths) > 10 else ""))
            out.append("fix: commit or stash these changes first, so the commit holds only this step's files")
        else:
            out.append("working tree: clean")
    return ok, out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat component ready", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--clean", action="store_true", help="also require a clean working tree")
    ns = ap.parse_args(argv)
    ok, lines = ready(Path(ns.repo).resolve(), ns.clean)
    print("\n".join(["ready" if ok else "NOT READY", *lines]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
