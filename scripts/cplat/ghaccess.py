"""Limited GitHub access of interactive sessions (spec 293, ADR-184).

  cplat system github-access limited|full|show [--repo-dir .]   the owner's setting, per system repo
  cplat system github-access session-start                      the SessionStart hook: limits a session through CLAUDE_ENV_FILE

A limited session reaches GitHub only through the owner's GitHub App: the `gh` shim first on PATH, the git credential helper,
the SSH-to-HTTPS rewrite and the `CPLAT_APP_*` variables. The same shim serves dispatcher units (`CPLAT_APP_PURPOSE=unit`).
`full_login*` are the seven steps (AC-293.7) that use the person's own login and say so on stderr.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import shlex
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Iterator

import core
import ghapp
from detached import cplat_cmd

KEEP_ENV = ("CPLAT_GH_ACCESS", "CPLAT_APP_OWNER", "CPLAT_APP_PURPOSE", "CPLAT_APP_REPOS", "CPLAT_APP_CACHE", "CPLAT_REAL_GH")
HELPER_KEY = "credential.https://github.com.helper"
INSTEAD_KEY = "url.https://github.com/.insteadOf"
_HELPER_TAIL = "platform app git-credential"


def _session_git() -> tuple[tuple[str, str], ...]:
    return ((HELPER_KEY, ""), (HELPER_KEY, f"!{shlex.join(cplat_cmd())} {_HELPER_TAIL}"),
            (INSTEAD_KEY, "git@github.com:"), (INSTEAD_KEY, "ssh://git@github.com/"))


SESSION_GIT = _session_git()
_ANNOUNCED: set[str] = set()


# ---------------- the shim and the session environment ----------------

def _cache_home(env: dict[str, str]) -> Path:
    base = env.get("XDG_CACHE_HOME") or os.environ.get("XDG_CACHE_HOME")
    return Path(base) if base else Path.home() / ".cache"


def shim_dir(env: dict[str, str]) -> Path:
    return _cache_home(env) / "sdlc-foundry" / "gh-app-shim"


def _path_without_shim(env: dict[str, str]) -> list[str]:
    shim = shim_dir(env)
    return [p for p in env.get("PATH", os.defpath).split(os.pathsep) if p and Path(p) != shim]


def real_gh(env: dict[str, str]) -> str | None:
    return shutil.which("gh", path=os.pathsep.join(_path_without_shim(env)))


def write_shim(env: dict[str, str]) -> Path:
    """The `gh` shim (atomically, when its text differs); it asks `cplat platform app token --purpose $CPLAT_APP_PURPOSE`."""
    real = real_gh(env)
    if not real:
        raise core.PlatformError("gh is not on PATH", hint="install the GitHub CLI")
    text = ("#!/bin/sh\n"
            'if [ -z "$CPLAT_GH_LOGIN" ]; then '
            f'GH_TOKEN="$({shlex.join(cplat_cmd())} platform app token --purpose "${{CPLAT_APP_PURPOSE:-unit}}" --print)" '
            "|| exit 1; export GH_TOKEN; fi\n"
            f'exec {shlex.quote(real)} "$@"\n')
    directory = shim_dir(env)
    shim = directory / "gh"
    try:
        if shim.read_text() == text and os.access(shim, os.X_OK):
            return shim
    except OSError:
        pass
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".gh-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o755)
    os.replace(tmp, shim)
    return shim


def session_env(system: str, owner: str, repos: list[str], env: dict[str, str]) -> dict[str, str]:
    """`env` with the limit of a session of `system`: the App's repos, the shim, the credential helper and the HTTPS rewrite."""
    repos = list(dict.fromkeys(repos))
    out = dict(env)
    out["CPLAT_GH_ACCESS"] = f"limited:{system}"
    out["CPLAT_APP_OWNER"] = owner
    out["CPLAT_APP_PURPOSE"] = "session"
    out["CPLAT_APP_REPOS"] = ",".join(repos)
    out["CPLAT_APP_CACHE"] = str(_cache_home(env) / "sdlc-foundry" / "github-access" / f"{owner}--{repos[0].split('/', 1)[-1]}.json")
    real = real_gh(env)
    if real:
        shim = write_shim(env)
        out["CPLAT_REAL_GH"] = real
        out["PATH"] = os.pathsep.join([str(shim.parent), *_path_without_shim(env)])
    out["GIT_TERMINAL_PROMPT"] = "0"
    base = int(env.get("GIT_CONFIG_COUNT") or 0)
    out["GIT_CONFIG_COUNT"] = str(base + len(SESSION_GIT))
    for i, (key, value) in enumerate(SESSION_GIT):
        out[f"GIT_CONFIG_KEY_{base + i}"] = key
        out[f"GIT_CONFIG_VALUE_{base + i}"] = value
    return out


def _is_session_pair(key: str, value: str) -> bool:
    if key == HELPER_KEY:
        return value == "" or (value.startswith("!") and value.endswith(_HELPER_TAIL))
    return (key, value) in SESSION_GIT


def strip_env(env: dict[str, str]) -> dict[str, str]:
    """`env` without a session's limit (a unit started from a limited session gets its own)."""
    out = {k: v for k, v in env.items() if k != "CPLAT_GH_ACCESS" and not k.startswith("CPLAT_APP_") and k != "CPLAT_REAL_GH"}
    if "CPLAT_GH_ACCESS" in env and out.get("GIT_TERMINAL_PROMPT") == "0":   # only the session's own value
        del out["GIT_TERMINAL_PROMPT"]
    shim = shim_dir(env)
    if "PATH" in out:
        out["PATH"] = os.pathsep.join(p for p in out["PATH"].split(os.pathsep) if Path(p) != shim)
    count = int(out.get("GIT_CONFIG_COUNT") or 0) if (out.get("GIT_CONFIG_COUNT") or "").isdigit() else 0
    pairs = [(out.pop(f"GIT_CONFIG_KEY_{i}", ""), out.pop(f"GIT_CONFIG_VALUE_{i}", "")) for i in range(count)]
    kept = [(k, v) for k, v in pairs if not _is_session_pair(k, v)]
    if "GIT_CONFIG_COUNT" in out:
        if kept:
            out["GIT_CONFIG_COUNT"] = str(len(kept))
        else:
            del out["GIT_CONFIG_COUNT"]
    for i, (k, v) in enumerate(kept):
        out[f"GIT_CONFIG_KEY_{i}"] = k
        out[f"GIT_CONFIG_VALUE_{i}"] = v
    return out


# ---------------- the full login ----------------

def limited() -> str | None:
    """The system of a limited session (`CPLAT_GH_ACCESS=limited:<system>`), else None."""
    value = os.environ.get("CPLAT_GH_ACCESS", "")
    return value.split(":", 1)[1] or None if value.startswith("limited:") else None


def full_login(step: str) -> dict[str, str]:
    """The env switch of the person's own login; a limited session says so once per step."""
    if limited() and step not in _ANNOUNCED:
        _ANNOUNCED.add(step)
        print(f"using your full GitHub login: {step}", file=sys.stderr)
    return {"CPLAT_GH_LOGIN": "1"}


@contextlib.contextmanager
def full_login_scope(step: str) -> Iterator[None]:
    changes = full_login(step)
    old = {k: os.environ.get(k) for k in changes}
    os.environ.update(changes)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@contextlib.contextmanager
def full_login_for(slug: str, step: str) -> Iterator[None]:
    """The full login unless `slug` is one of the session's repos or the session is not limited."""
    inside = {r.lower() for r in os.environ.get("CPLAT_APP_REPOS", "").split(",") if r}
    if not limited() or slug.lower() in inside:
        yield
        return
    with full_login_scope(step):
        yield


def update_push_step(repo: Path, base: str, branch: str, slug: str) -> str | None:
    """The step text of a `/platform:update` push (the branch changes `.platform-version` and a workflow file), else None."""
    done = core.run(["git", "diff", "--name-only", f"origin/{base}", branch, "--"], cwd=repo, check=False)
    if done.returncode != 0:
        return None
    files = done.stdout.split()
    if ".platform-version" in files and any(f.startswith(".github/workflows/") for f in files):
        return f"push the platform update branch {branch} of {slug}"
    return None


# ---------------- the setting ----------------

def _settings_path() -> Path:
    import settings
    return settings.user_file().parent / "github-access.json"


def _read_settings() -> dict:
    try:
        doc = json.loads(_settings_path().read_text())
    except (OSError, ValueError):
        return {"systems": {}}
    return doc if isinstance(doc, dict) and isinstance(doc.get("systems"), dict) else {"systems": {}}


def _write_settings(doc: dict) -> None:
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".github-access-")
    with os.fdopen(fd, "w") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(json.dumps(doc, indent=2) + "\n")
    os.replace(tmp, path)


def _entry(slug: str) -> dict | None:
    entry = _read_settings()["systems"].get(slug.lower())
    return entry if isinstance(entry, dict) else None


def _put(slug: str, system: str, owner: str, access: str, repos: list[str]) -> None:
    doc = _read_settings()
    doc["systems"][slug.lower()] = {"system": system, "access": access, "owner": owner, "repos": repos,
                                    "set_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    _write_settings(doc)


def _slug_of(repo: Path) -> str | None:
    found = core.origin_remote(repo)
    return found[1] if found else None


def _reason(e: ghapp.AppError, owner: str) -> str:
    app = ghapp.app_name(owner)
    if e.reason == "key missing":
        return f"no key of {app} on this machine"
    if e.reason == "App uninstalled":
        return f"{app} is not installed on {owner}"
    if e.reason == "repo not selected":
        return f"{e.repo} is not selected by {app}"
    if e.reason == "key rejected":
        return f"{app} rejected the key"
    if e.reason == "permission missing" and e.missing:
        return f"{app} lacks " + ", ".join(f"{k}={v}" for k, v in e.missing.items())
    return e.reason


def _limited(repo: Path, system: str, holder: str) -> int:
    owner = holder.split("/", 1)[0]
    repos = list(dict.fromkeys([holder, *ghapp.repos_for("service-repos", repo)]))
    old = _entry(holder)
    state = old["access"] if old and old.get("access") in ("full", "limited") else "full"
    head = f"GitHub access of system {system} stays {state}: "
    foreign = next((r for r in repos if r.split("/", 1)[0].lower() != owner.lower()), None)
    if foreign:
        print(f"{head}{foreign} belongs to another owner than {owner}; one GitHub App serves one owner")
        return 1
    app = ghapp.stored(owner)
    try:
        if app is None:
            raise ghapp.AppError("key missing", holder)
        ghapp.mint(app.app_id, app.pem, repos, ghapp.PURPOSES["session"].permissions, holder=holder)
    except ghapp.AppError as e:
        print(f"{head}{_reason(e, owner)}; fix: cplat platform app setup in {holder}")
        return 1
    _put(holder, system, owner, "limited", repos)
    print(f"GitHub access: limited to system {system} for sessions started from now on")
    print("repos: " + ", ".join(repos))
    return 0


def _full(system: str, holder: str) -> int:
    old = _entry(holder) or {}
    _put(holder, system, holder.split("/", 1)[0], "full", list(old.get("repos") or []))
    print(f"GitHub access: full for system {system} for sessions started from now on")
    return 0


def _show(system: str, holder: str) -> int:
    entry = _entry(holder)
    if entry and entry.get("access") == "limited":
        print(f"GitHub access of system {system}: limited")
        print("repos: " + ", ".join(entry.get("repos") or []))
    else:
        print(f"GitHub access of system {system}: full" + ("" if entry else " (never set)"))
    here = limited()
    print(f"this session: limited to system {here}" if here else "this session: full")
    return 0


# ---------------- the session start ----------------

_EXPORT_NAMES = ("CPLAT_GH_ACCESS", "CPLAT_APP_OWNER", "CPLAT_APP_PURPOSE", "CPLAT_APP_REPOS", "CPLAT_APP_CACHE", "CPLAT_REAL_GH",
                 "GIT_TERMINAL_PROMPT")


def _export_lines(env: dict[str, str], base_count: int) -> list[str]:
    lines = [f"export {k}={shlex.quote(env[k])}" for k in _EXPORT_NAMES if k in env]
    shim = shim_dir(env)
    if str(shim) in env.get("PATH", "").split(os.pathsep):
        q = shlex.quote(str(shim))
        lines.append(f'case ":$PATH:" in *":"{q}":"*) ;; *) export PATH={q}:"$PATH" ;; esac')
    if "GIT_CONFIG_COUNT" in env:
        lines.append(f"export GIT_CONFIG_COUNT={shlex.quote(env['GIT_CONFIG_COUNT'])}")
        for i in range(base_count, int(env["GIT_CONFIG_COUNT"])):
            for name in (f"GIT_CONFIG_KEY_{i}", f"GIT_CONFIG_VALUE_{i}"):
                lines.append(f"export {name}={shlex.quote(env.get(name, ''))}")
    return lines


def _session_system(cwd: Path) -> tuple[str, bool] | None:
    """(system repo slug, is the system repo itself) of the session's working directory."""
    import clusterops
    import ship
    if clusterops.systems_of(cwd):
        slug = _slug_of(cwd)
        return (slug, True) if slug else None
    apps = ship.gitops_apps(cwd)
    return (apps[0], False) if apps else None


def _say(text: str, context: str | None = None) -> None:
    doc: dict = {"systemMessage": text}
    if context:
        doc["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": context}
    print(json.dumps(doc))


def _limited_env() -> tuple[dict[str, str], str, int] | None:
    """(the environment to export, the system name, the first GIT_CONFIG index to write) of a session that starts limited."""
    inherited = os.environ.get("CPLAT_GH_ACCESS", "")
    if inherited:        # a run a session started keeps the limit it was started with
        return (dict(os.environ), inherited.split(":", 1)[1], 0) if inherited.startswith("limited:") else None
    cwd = Path.cwd()
    found = _session_system(cwd)
    entry = _entry(found[0]) if found else None
    if not found or not entry or entry.get("access") != "limited":
        return None
    slug, is_system = found
    own = _slug_of(cwd)
    repos = [slug, *(entry.get("repos") or []), *(ghapp.repos_for("service-repos", cwd) if is_system else [own] if own else [])]
    system = str(entry.get("system") or "")
    owner = str(entry.get("owner") or slug.split("/", 1)[0])
    count = os.environ.get("GIT_CONFIG_COUNT", "")
    return session_env(system, owner, repos, dict(os.environ)), system, int(count) if count.isdigit() else 0


def _session_start() -> int:
    got = _limited_env()
    if got is None:
        return 0
    env, system, first = got
    target = os.environ.get("CLAUDE_ENV_FILE")
    if not target:
        _say("GitHub access: NOT limited: this Claude Code gives hooks no CLAUDE_ENV_FILE; update Claude Code")
        return 0
    with open(target, "a") as f:
        f.write("\n".join(_export_lines(env, first)) + "\n")
    line = f"GitHub access: limited to system {system}"
    repos = ", ".join(r for r in env.get("CPLAT_APP_REPOS", "").split(",") if r)
    _say(line, f"{line}. gh and git reach only {repos}; a call to another repo fails with GitHub's own error "
               "and must not be repeated another way.")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="cplat system github-access",
                                     description="limit the GitHub access of interactive sessions to the owner's GitHub App")
    parser.add_argument("verb", choices=["limited", "full", "show", "session-start"])
    parser.add_argument("--repo-dir", default=".")
    args = parser.parse_args(argv)
    if args.verb == "session-start":
        try:
            return _session_start()
        except (core.PlatformError, OSError, ValueError) as e:
            _say(f"GitHub access: NOT limited: {e}")
            return 0
    import clusterops
    repo = Path(args.repo_dir)
    systems = clusterops.systems_of(repo)
    if not systems:
        print("cplat system github-access runs in a system repo", file=sys.stderr)
        return 2
    holder = _slug_of(repo)
    if not holder:
        print("cplat system github-access needs a GitHub origin remote", file=sys.stderr)
        return 2
    system = ", ".join(systems)
    if args.verb == "limited":
        return _limited(repo, system, holder)
    return _full(system, holder) if args.verb == "full" else _show(system, holder)
