"""`cplat platform doctor --unattended` (spec 262): the five rows a dispatcher on a machine nobody sits at needs.

No row ever contains a credential's value; GitHub requests go through the `ghapp.api` seam.
A slot's GitHub login may also be a gh login in the folder GH_CONFIG_DIR names (`gh_config_login`, #1777).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import yaml

import ghapp
import notify_config
from core import PlatformError
from doctor import FAIL, OK, check

CLAUDE_VARS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")
GITHUB_VARS = ("GH_TOKEN", "GITHUB_TOKEN")


def _set(name: str) -> bool:
    return bool(os.environ.get(name))


def _claude_row() -> dict:
    for name in CLAUDE_VARS:
        if _set(name):
            return check(OK, "claude credential", f"{name} is set")
    return check(FAIL, "claude credential", "neither CLAUDE_CODE_OAUTH_TOKEN nor ANTHROPIC_API_KEY is set",
                 "run claude setup-token where a browser is, then export CLAUDE_CODE_OAUTH_TOKEN=<token>")


def _token_candidate(name: str) -> tuple[str | None, str]:
    """(ok detail or None, reason)."""
    token = os.environ.get(name)
    if not token:
        return None, f"{name} unset"
    try:
        status, body = ghapp.api("GET", "/user", bearer=token)
    except (OSError, ValueError):
        return None, f"{name} unreachable"
    login = body.get("login") if isinstance(body, dict) else None
    if status == 200 and login:
        return f"{name} authenticates as {login}", ""
    return None, f"{name} rejected (HTTP {status})"


def _app_candidate(label: str, app_id: str, pem: str) -> tuple[str | None, str]:
    try:
        jwt = ghapp.jwt(app_id, pem, ghapp.now())
        status, body = ghapp.api("GET", "/app", bearer=jwt)
    except (OSError, ValueError):
        return None, f"{label} unreachable"
    except Exception:  # noqa: BLE001  # a malformed key must be a failed candidate, never a crash or a leak
        return None, f"{label} key unusable"
    slug = body.get("slug") if isinstance(body, dict) else None
    if status == 200:
        return f"the GitHub App {slug or app_id} authenticates", ""
    return None, f"{label} rejected (HTTP {status})"


def _github_row(repo: Path) -> dict:
    reasons: list[str] = []
    for name in GITHUB_VARS:
        ok, why = _token_candidate(name)
        if ok:
            return check(OK, "github credential", ok)
        reasons.append(why)
    app_id, pem = os.environ.get("PLATFORM_APP_ID"), os.environ.get("PLATFORM_APP_PRIVATE_KEY")
    if app_id and pem:
        ok, why = _app_candidate("PLATFORM_APP_ID", app_id, pem)
        if ok:
            return check(OK, "github credential", ok)
        reasons.append(why)
    else:
        reasons.append("no GitHub App credentials in the environment")
    owner = None
    try:
        owner = ghapp._owner_of(repo)
    except Exception:  # noqa: BLE001
        owner = None
    app = ghapp.stored(owner) if owner else None
    if app:
        ok, why = _app_candidate("the stored GitHub App", app.app_id, app.pem)
        if ok:
            return check(OK, "github credential", ok)
        reasons.append(why)
    else:
        reasons.append("no stored GitHub App")
    return check(FAIL, "github credential", f"no authenticated GitHub user or app ({'; '.join(reasons)})",
                 "export GH_TOKEN=<token with contents, pull requests and issues write>, or run cplat platform app setup")


def _state_row() -> dict:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    path = Path(base) / "sdlc-foundry"
    probe = path / f".doctor-unattended-{os.getpid()}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_text("")
        probe.unlink()
    except OSError as e:
        return check(FAIL, "state directory", f"{path} cannot be created or written: {e.strerror or type(e).__name__}",
                     f"make {path} writable, or set XDG_STATE_HOME to a writable directory")
    return check(OK, "state directory", f"{path} is writable")


def _notify_row() -> dict:
    path = notify_config.default_path()
    fix = f"set an event to instant on github, slack or email in {path} (docs/notifications.md)"
    try:
        cfg = notify_config.load()
    except PlatformError as e:
        return check(FAIL, "notification channel", f"notify.yaml: {e}", fix)
    used = notify_config.used_channels(cfg)
    usable: list[str] = []
    problems: list[str] = []
    if "github" in used:
        usable.append("github")
    if "slack" in used:
        missing = [c for c in cfg.slack_channels
                   if not notify_config.secret(notify_config.slack_env_name(c), notify_config.slack_account(c))]
        if not cfg.slack_channels:
            problems.append("slack is in use but notify.yaml lists no slack.channels")
        elif missing:
            problems += [f"slack is in use but has no webhook for {c}" for c in missing]
        else:
            usable.append("slack")
    if "email" in used:
        absent = [k for k in ("to", "from", "host") if not cfg.email.get(k)]
        if absent:
            problems.append(f"email is in use but email.{', email.'.join(absent)} is missing")
        else:
            usable.append("email")
    if usable:
        return check(OK, "notification channel", ", ".join(usable))
    return check(FAIL, "notification channel", "; ".join(problems) or "only desktop is in use", fix)


def _budget_row(repo: Path) -> dict:
    import dispatch_policy
    try:
        policy = dispatch_policy.load(repo, require_file=True, require_budget=True)
    except PlatformError as e:
        return check(FAIL, "budget mode", str(e), e.hint or "cplat dispatch setup")
    mode = dispatch_policy.mode(policy)
    if mode == "plan" and not _set("CLAUDE_CODE_OAUTH_TOKEN"):
        return check(FAIL, "budget mode",
                     "budget.mode: plan needs CLAUDE_CODE_OAUTH_TOKEN: an API key has no plan limits to pace by",
                     "export CLAUDE_CODE_OAUTH_TOKEN=<token from claude setup-token>, or set budget.mode: cost")
    return check(OK, "budget mode", f"budget.mode: {mode}")


def rows(repo: Path) -> list[dict]:
    """Exactly five rows, statuses ok or fail."""
    repo = Path(repo)
    return [_claude_row(), _github_row(repo), _state_row(), _notify_row(), _budget_row(repo)]


# ---------------- `cplat dispatch start` credentials (seams) ----------------

def stored_claude_login() -> bool:
    cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    if (Path(cfg) if cfg else Path.home() / ".claude").joinpath(".credentials.json").exists():
        return True
    if sys.platform == "darwin":
        if cfg:
            return True   # a laptop is never stopped by a probe it cannot make
        try:
            p = subprocess.run(["security", "find-generic-password", "-s", "Claude Code-credentials"],
                               capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.SubprocessError):
            return False
        return p.returncode == 0
    return False


def stored_gh_login() -> bool:
    cfg = os.environ.get("GH_CONFIG_DIR")
    if not cfg:
        cfg = str(Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "gh")
    try:
        data = yaml.safe_load((Path(cfg) / "hosts.yml").read_text())
    except (OSError, yaml.YAMLError, UnicodeDecodeError):
        return False
    return isinstance(data, dict) and bool(data)


def start_missing() -> list[tuple[str, str]]:
    missing = []
    if not any(_set(v) for v in CLAUDE_VARS) and not stored_claude_login():
        missing.append(("CLAUDE_CODE_OAUTH_TOKEN", "no Claude credential in the environment and no stored login"))
    if not any(_set(v) for v in GITHUB_VARS) and not stored_gh_login():
        missing.append(("GH_TOKEN", "no GitHub credential in the environment and no gh login"))
    return missing


def _token_in(entry: object) -> bool:
    return isinstance(entry, dict) and isinstance(entry.get("oauth_token"), str) and bool(entry["oauth_token"])


def gh_config_login(host: str = "github.com") -> bool:
    """True when $GH_CONFIG_DIR holds a gh login with a token for `host` (spec 265, #1777); the default gh folder never counts."""
    cfg = os.environ.get("GH_CONFIG_DIR")
    if not cfg:
        return False
    try:
        data = yaml.safe_load((Path(cfg).expanduser() / "hosts.yml").read_text())
        entry = data.get(host) if isinstance(data, dict) else None
        if not isinstance(entry, dict):
            return False
        if _token_in(entry):
            return True
        users = entry.get("users")
        user = entry.get("user")
        return isinstance(users, dict) and isinstance(user, str) and _token_in(users.get(user))
    except (OSError, yaml.YAMLError, UnicodeDecodeError, ValueError, TypeError):
        return False


def github_variable() -> str | None:
    for name in GITHUB_VARS:
        if _set(name):
            return name
    return None


def env_missing(host: str = "github.com") -> list[tuple[str, str]]:
    """Like `start_missing`, but only the environment counts: a slot on another machine never uses a stored login (spec 265).

    GitHub is satisfied by GH_TOKEN/GITHUB_TOKEN or by a gh login in the folder GH_CONFIG_DIR names (never the default folder)."""
    missing = []
    if not any(_set(v) for v in CLAUDE_VARS):
        missing.append(("CLAUDE_CODE_OAUTH_TOKEN", "no Claude credential in the environment and no stored login"))
    if github_variable() is None and not gh_config_login(host):
        cfg = os.environ.get("GH_CONFIG_DIR")
        if not cfg:
            why = (f"neither GH_TOKEN nor GITHUB_TOKEN is set and GH_CONFIG_DIR is not set; give one: export GH_TOKEN, "
                   f"or set GH_CONFIG_DIR to a folder with a gh login for {host} (a login in the default gh folder does not count)")
        else:
            why = (f"neither GH_TOKEN nor GITHUB_TOKEN is set and GH_CONFIG_DIR ({cfg}) has no gh login with a token for {host}; "
                   f"give one: export GH_TOKEN, or a gh login in that folder that keeps its token there (gh auth login --insecure-storage)")
        missing.append(("GH_TOKEN", why))
    return missing


def github_notice(host: str = "github.com") -> str | None:
    var = github_variable()
    if var and gh_config_login(host):
        return f"{var} is set, so the gh login in GH_CONFIG_DIR is not used and the token cannot be renewed during the build"
    return None
