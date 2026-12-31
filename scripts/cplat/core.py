"""Shared helpers for platform.py: process execution, errors, registry access, versions, reporting."""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PLATFORM_ROOT / "scripts"))
import gitlock  # noqa: E402
import shapes as registry  # noqa: E402  (scripts/shapes.py: the shape registry loader and validators)

# The platform's own checkout is always the template source: commands run the script from a clone at the wanted ref.


class PlatformError(Exception):
    """A user-facing failure. `hint` says how to fix it."""

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


RATE_LIMITED = re.compile(r"API rate limit (?:already )?exceeded|secondary rate limit", re.I)
RATE_POLL_EVERY = 900          # seconds between two looks at the REST rate_limit during a long wait (#1028)
RATE_REFILLED = 100            # remaining calls that end a wait early: the bucket has refilled
RATE_WAIT_HOOKS: list = []     # context managers entered around a rate-limit wait: the merge lock lets go of its lock (#1028)
RATE_LIMIT_MAX_WAIT = 65 * 60   # seconds a single call may wait for GitHub's limits in total (spec 137)
sleep = time.sleep              # tests replace these two
now = time.time
_RATE_WAITED = [0.0]            # seconds this process has slept out GitHub rate limits, in total (#1152)


def rate_waited() -> float:
    """Seconds this process has slept out GitHub's rate limits so far: a wait's own grace clock leaves them out (#1152)."""
    return _RATE_WAITED[0]
# A `git push` that GitHub refuses on its own side (#500): `fatal error in commit_refs_rules`, a 5xx, a dropped connection. The
# push changed nothing, so cplat backs off and pushes again for up to PUSH_RETRY_MAX_WAIT before it fails.
PUSH_TRANSIENT = re.compile(
    r"fatal error in commit_refs_rules|internal server error|bad gateway|service unavailable|gateway time-?out"
    r"|returned error: 5\d\d|HTTP 5\d\d|RPC failed|remote end hung up unexpectedly|early EOF|unexpected disconnect"
    r"|could not resolve host|connection (?:reset|refused|timed out)|operation timed out|failed to connect"
    r"|TLS handshake timeout|SSL_ERROR_SYSCALL|gnutls_handshake|kex_exchange_identification", re.I)
PUSH_RETRY_MAX_WAIT = 8 * 60    # seconds a push may wait in total for GitHub to accept it again
# A dropped network (spec 148, #539 #543): the request never reached GitHub (`dial tcp … network is down`, no DNS, refused),
# so any `gh` call and any networked git command may simply run again. An error after the request was sent (a reset, a
# timeout, a 5xx) is retried only for a call that is safe to repeat: a read, or a write that sets a state (`pr ready`, PUT).
NETWORK_DOWN = re.compile(
    r"dial tcp|network is (?:down|unreachable)|no such host|could not resolve host|temporary failure in name resolution"
    r"|connection refused|TLS handshake timeout|no route to host|failed to connect"
    r"|error connecting to api\.github\.com|check your internet connection", re.I)   # gh's own words offline (spec 153)
NETWORK_FLAKY = re.compile(
    r"connection reset|i/o timeout|unexpected EOF|operation timed out|context deadline exceeded|HTTP 5\d\d|\b50[234]\b"
    r"|bad gateway|service unavailable|gateway time-?out|something went wrong|remote end hung up unexpectedly|early EOF", re.I)
NETWORK_RETRY_MAX_WAIT = 5 * 60   # seconds one call may wait in total for the network to come back
# set by `network_patience`: a longer limit for a wait that has its own timeout (#1077); a context variable, so two waits in
# two threads of one process (or a thread still waiting after its caller moved on) never see or restore each other's limit
NETWORK_PATIENCE: contextvars.ContextVar[float | None] = contextvars.ContextVar("network_patience", default=None)
NETWORK_SAY_EVERY = 60            # seconds between two "network error" lines during a long wait
# `gh pr create` that GitHub refused on its own side (a 5xx, journey 50: every create answered HTTP 500 for 7 minutes) or that
# lost the network: tried again for up to PR_CREATE_RETRY_MAX_WAIT. A 5xx may still have created the PR, so before each new try
# the open PR of the head branch is looked up and used (`_pr_of_head`). A 4xx (the PR exists, no commits, a bad base) is final.
PR_CREATE_TRANSIENT = re.compile(
    r"HTTP 5\d\d|internal server error|bad gateway|service unavailable|gateway time-?out|something went wrong"
    r"|connection reset|i/o timeout|unexpected EOF|operation timed out|context deadline exceeded", re.I)
PR_CREATE_RETRY_MAX_WAIT = 10 * 60   # seconds one `gh pr create` may wait in total for GitHub to accept it
_GIT_NETWORK = ("fetch", "pull", "ls-remote", "clone")   # push has its own rule (PUSH_TRANSIENT)
_GH_SAFE = ("view", "list", "status", "checks", "diff", "ready", "edit", "download")
_GH_FIELDS = ("-f", "-F", "--field", "--raw-field", "--input")


@contextlib.contextmanager
def network_patience(seconds: float):
    """Inside the block a dropped network is waited out for up to `seconds` per call instead of NETWORK_RETRY_MAX_WAIT: `cplat pr
    wait` uses its own timeout, so a lost connection no longer ends it with the PR unmerged (#1077). The merge lock is let go of
    (RATE_WAIT_HOOKS) for the wait."""
    token = NETWORK_PATIENCE.set(seconds)
    try:
        yield
    finally:
        NETWORK_PATIENCE.reset(token)


def _is_push(cmd: list[str]) -> bool:
    """`git push …`, also with global options before the subcommand (`git -C dir push`)."""
    if not cmd or Path(str(cmd[0])).name != "git":
        return False
    rest, i = cmd[1:], 0
    while i < len(rest) and str(rest[i]).startswith("-"):
        i += 2 if rest[i] in ("-C", "-c") else 1
    return i < len(rest) and rest[i] == "push"


def _subcommand(cmd: list[str]) -> list[str]:
    """The words after the program and its global options (`git -C dir fetch` → ["fetch", …])."""
    rest, i = [str(c) for c in cmd[1:]], 0
    while i < len(rest) and rest[i].startswith("-"):
        i += 2 if rest[i] in ("-C", "-c", "-R", "--repo") else 1
    return rest[i:]


def _gh_safe(words: list[str]) -> bool:
    """A `gh` call that may run twice: a read, `pr ready`, `repo edit`, or `gh api` as GET or PUT."""
    if not words:
        return False
    if words[0] == "api":
        method = next((words[k + 1] for k, w in enumerate(words[:-1]) if w in ("-X", "--method")), None)
        if method is None:              # gh api sends a POST once a field is given
            return not any(w in _GH_FIELDS for w in words)
        return method.upper() in ("GET", "PUT")
    return words[0] in ("auth", "search") or (len(words) > 1 and words[1] in _GH_SAFE)


NETWORK_WORDS = ("dial tcp", "network is down", "network is unreachable", "no such host", "could not resolve host",
                 "temporary failure in name resolution", "connection refused", "tls handshake timeout", "no route to host",
                 "failed to connect", "error connecting to api.github.com", "check your internet connection",
                 "connection reset", "i/o timeout", "unexpected eof", "operation timed out", "context deadline exceeded",
                 "bad gateway", "service unavailable", "something went wrong", "remote end hung up unexpectedly", "early eof")


def network_label(hit: str) -> str:
    """The words of a network error as a notice shows them: one of the known phrases, never the text the command printed."""
    low = hit.lower()
    return next((w for w in NETWORK_WORDS if w == low), "HTTP 5xx" if low.startswith("http 5") else "gateway time-out" if low.startswith("gateway") else "network error")


def network_retry(cmd: list[str], said: str) -> str | None:
    """The network error that makes a failed `cmd` worth running again (spec 148), or None."""
    if not cmd:
        return None
    prog, words = Path(str(cmd[0])).name, _subcommand(cmd)
    if prog == "git" and words and words[0] in _GIT_NETWORK:
        hit = NETWORK_DOWN.search(said) or NETWORK_FLAKY.search(said)
    elif prog == "gh":
        hit = NETWORK_DOWN.search(said) or (NETWORK_FLAKY.search(said) if _gh_safe(words) else None)
    else:
        return None
    return hit.group(0) if hit else None


def _is_pr_create(cmd: list[str]) -> bool:
    return bool(cmd) and Path(str(cmd[0])).name == "gh" and _subcommand(cmd)[:2] == ["pr", "create"]


def _opt(cmd: list[str], *names: str) -> str | None:
    """The value of the first of `names` in `cmd` (`--head x` or `--head=x`), else None."""
    words = [str(c) for c in cmd]
    for k, w in enumerate(words):
        for n in names:
            if w == n and k + 1 < len(words):
                return words[k + 1]
            if w.startswith(n + "="):
                return w[len(n) + 1:]
    return None


def _pr_of_head(cmd: list[str], cwd: Path | str | None, env: dict[str, str]) -> str | None:
    """The URL of the open PR whose head is the branch `cmd` (a `gh pr create`) opens a PR for, else None: a create that
    GitHub answered with a 5xx may have made it all the same. The branch is `--head`/`-H` (without an `owner:` prefix), else
    the checked-out branch of `cwd`; `-R`/`--repo` is passed on. Never raises."""
    try:
        head = _opt(cmd, "--head", "-H")
        if head is None:
            head = subprocess.run(["git", "branch", "--show-current"], cwd=cwd, env=env, text=True, capture_output=True,
                                  timeout=30).stdout.strip()
        head = head.rsplit(":", 1)[-1]
        if not head:
            return None
        repo = _opt(cmd, "-R", "--repo")
        look = [str(cmd[0]), "pr", "list", "--head", head, "--state", "open", "--json", "url", "--jq", ".[0].url // empty",
                *(["-R", repo] if repo else [])]
        out = subprocess.run(look, cwd=cwd, env=env, text=True, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    url = out.stdout.strip().splitlines()[-1:] if out.returncode == 0 else []
    return url[0] if url and url[0].startswith("http") else None


def _rate_limit_kind(text: str) -> str:
    low = text.lower()
    return "secondary" if "secondary rate limit" in low else "graphql" if "graphql" in low else "core"


def _rate_limit_wait(kind: str) -> float | None:
    """Seconds until GitHub resets the named limit, plus 30 s; None when unknown or already past (spec 137)."""
    if kind == "secondary":
        return None
    try:
        out = subprocess.run(["gh", "api", "rate_limit", "--jq", f".resources.{kind}.reset"], text=True, capture_output=True,
                             timeout=30).stdout.strip()
        wait = int(out) - now() + 30
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return wait if wait > 30 else None


def _rate_limit_refilled(kind: str) -> bool:
    """True when `gh api rate_limit` (REST, not counted against GraphQL) shows the named bucket refilled (#1028)."""
    if kind == "secondary":
        return False
    try:
        out = subprocess.run(["gh", "api", "rate_limit", "--jq", f".resources.{kind}.remaining"], text=True, capture_output=True,
                             timeout=30).stdout.strip()
        return int(out) >= RATE_REFILLED
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def _rate_limit_sleep(wait: float, kind: str) -> float:
    """Sleep up to `wait` seconds with every RATE_WAIT_HOOKS context entered (so no merge lock is held), looking at the REST
    bucket every RATE_POLL_EVERY seconds and ending early when it has refilled. Returns the seconds slept."""
    slept = 0.0
    with contextlib.ExitStack() as stack:
        for hook in list(RATE_WAIT_HOOKS):
            stack.enter_context(hook())
        while slept < wait:
            step = min(RATE_POLL_EVERY, wait - slept)
            sleep(step)
            slept += step
            if slept < wait and _rate_limit_refilled(kind):
                break
    return slept


def _journey_wait(seconds: float, kind: str) -> None:
    """Spec 136 (AC-136.3): a rate-limit wait is an external wait of the open journey, if any. Never raises, never prints."""
    try:
        import runs_journey
        runs_journey.note_external_wait(seconds, kind)
    except Exception:  # noqa: BLE001
        pass


def drop_render_cache(repo: Path) -> None:
    """A cluster repo's renderer must never read a stale bytecode cache: a renderer written within the same second and with the
    same size as the one that wrote `scripts/__pycache__` passes Python's mtime+size check and would render the old pins."""
    for cache in [repo / "scripts" / "__pycache__", *(repo / ".platform" / "releases").glob("*/__pycache__")]:
        shutil.rmtree(cache, ignore_errors=True)


RENDER_ENV = {"PYTHONDONTWRITEBYTECODE": "1"}


def run_renderer(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """`scripts/render.py` (through uv-script.sh) in a cluster repo, without a stale bytecode cache (`drop_render_cache`)."""
    from uvscript import script_cmd     # uvscript imports core
    drop_render_cache(repo)
    return run(script_cmd("scripts/render.py", *args), cwd=repo, check=False, env=RENDER_ENV)


def repo_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """os.environ without any CPLAT_* variable, then `extra` (which may set CPLAT_* on purpose, e.g. CPLAT_REPEAT_RUN).
    A repository's own commands must not see the variables of the run that started them (spec 178), nor cplat's own Python
    environment (#941): its VIRTUAL_ENV and that environment's bin on PATH, which `uv run` set for cplat."""
    from ghaccess import KEEP_ENV    # a limited session's limit stays on a repo's own commands (spec 293)
    env = {k: v for k, v in os.environ.items() if not k.startswith("CPLAT_") or k in KEEP_ENV}
    venv = env.get("VIRTUAL_ENV")
    if venv and os.path.realpath(venv) == os.path.realpath(sys.prefix):
        del env["VIRTUAL_ENV"]
        env.pop("VIRTUAL_ENV_PROMPT", None)
        own = os.path.realpath(os.path.join(venv, "bin"))
        env["PATH"] = os.pathsep.join(d for d in env.get("PATH", "").split(os.pathsep) if os.path.realpath(d) != own)
    return {**env, **(extra or {})}


def run(cmd: list[str], *, cwd: Path | str | None = None, check: bool = True, capture: bool = True,
        env: dict[str, str] | None = None, timeout: float | None = None,
        repo_command: bool = False, input: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run a command (`input` is its stdin); raise PlatformError with the command's stderr when it fails and `check` is set. A `gh` call that GitHub
    refuses for its rate limit waits for the reset and runs again (spec 137, #409); a `git push` the remote refuses for a
    transient reason backs off and pushes again for up to PUSH_RETRY_MAX_WAIT (#500); a `gh` or networked git call that
    failed on a dropped network runs again for up to NETWORK_RETRY_MAX_WAIT (spec 148); a `gh pr create` GitHub answered with a
    5xx or that lost the network runs again for up to PR_CREATE_RETRY_MAX_WAIT, unless the PR of its head branch exists by
    then (journey 50)."""
    with contextlib.ExitStack() as net_wait:    # holds the merge lock's let-go for the whole of one network wait (#1077)
        return _run(cmd, cwd, check, capture, env, timeout, repo_command, net_wait, input)


def _run(cmd: list[str], cwd: Path | str | None, check: bool, capture: bool, env: dict[str, str] | None,
         timeout: float | None, repo_command: bool, net_wait: contextlib.ExitStack,
         input: str | None = None) -> subprocess.CompletedProcess[str]:
    full_env = {**(repo_env() if repo_command else os.environ), **(env or {})}
    waited, backoff = 0.0, 60.0
    pushed, push_backoff = 0.0, 15.0
    offline, net_backoff, net_said, net_paused = 0.0, 10.0, None, False
    creating, create_backoff = 0.0, 10.0
    unlocked = False
    shared_waited, shared_backoff = 0.0, 1.0
    while True:
        try:
            proc = subprocess.run(cmd, cwd=cwd, env=full_env, text=True, capture_output=capture, timeout=timeout, input=input)
        except FileNotFoundError:
            raise PlatformError(f"`{cmd[0]}` is not installed or not on PATH", hint=install_hint(cmd[0])) from None
        except subprocess.TimeoutExpired:
            raise PlatformError(f"`{' '.join(cmd[:3])}` timed out after {timeout}s") from None
        said = f"{proc.stderr or ''}\n{proc.stdout or ''}"
        lock = gitlock.stale_lock(said, cwd) if proc.returncode != 0 and cmd and cmd[0] == "git" and not unlocked else None
        if lock:                                 # a killed git's empty index.lock: remove it and run once more (#1155)
            gitlock.remove(lock, cmd)
            unlocked = True
            continue
        shared = gitlock.shared_lock(said, cwd) if proc.returncode != 0 and cmd and cmd[0] == "git" else None
        if shared and shared_waited + shared_backoff <= gitlock.SHARED_LOCK_MAX_WAIT:   # another unit's ref update (spec 270)
            print(f"git: {shared} is held by another git process; trying again in {int(shared_backoff)} s",
                  file=sys.stderr, flush=True)
            sleep(shared_backoff)
            shared_waited += shared_backoff
            shared_backoff *= 2
            continue
        transient = PUSH_TRANSIENT.search(said) if proc.returncode != 0 and _is_push(cmd) else None
        if transient and pushed + push_backoff <= PUSH_RETRY_MAX_WAIT:
            print(f"git push refused by the remote ({transient.group(0)}): pushing again in {int(push_backoff)} s",
                  file=sys.stderr, flush=True)
            sleep(push_backoff)
            pushed += push_backoff
            push_backoff = min(push_backoff * 2, 120.0)
            continue
        refused = proc.returncode != 0 and _is_pr_create(cmd) and (PR_CREATE_TRANSIENT.search(said) or NETWORK_DOWN.search(said))
        if refused and creating + create_backoff <= PR_CREATE_RETRY_MAX_WAIT:
            print(f"`gh pr create` failed on GitHub's side or the network ({refused.group(0)}): trying again in "
                  f"{int(create_backoff)} s (waited {int(creating // 60)} of {PR_CREATE_RETRY_MAX_WAIT // 60} min)",
                  file=sys.stderr, flush=True)
            sleep(create_backoff)
            creating += create_backoff
            create_backoff = min(create_backoff * 2, 60.0)
            if url := _pr_of_head(cmd, cwd, full_env):      # the refused create made the PR after all: use it
                print(f"`gh pr create`: the pull request exists already, using it: {url}", file=sys.stderr, flush=True)
                return subprocess.CompletedProcess(cmd, 0, f"{url}\n", "")
            continue
        dropped = network_retry(cmd, said) if proc.returncode != 0 and not transient and not refused else None
        patience = NETWORK_PATIENCE.get()
        limit = NETWORK_RETRY_MAX_WAIT if patience is None else max(patience, NETWORK_RETRY_MAX_WAIT)
        if dropped and offline + net_backoff <= limit:
            if net_said is None or offline - net_said >= NETWORK_SAY_EVERY:
                net_said = offline
                print(f"`{'gh' if Path(str(cmd[0])).name == 'gh' else 'git' if Path(str(cmd[0])).name == 'git' else 'the command'}` hit a network error ({network_label(dropped)}): trying again in {int(net_backoff)} s"
                      f" (waited {int(offline // 60)} of {int(limit // 60)} min)", file=sys.stderr, flush=True)
            if patience is not None and not net_paused:
                net_paused = True
                for hook in list(RATE_WAIT_HOOKS):
                    net_wait.enter_context(hook())
            sleep(net_backoff)
            offline += net_backoff
            net_backoff = min(net_backoff * 2, 60.0)
            continue
        if not (cmd and cmd[0] == "gh" and proc.returncode != 0 and RATE_LIMITED.search(said)):
            break
        kind = _rate_limit_kind(said)
        wait = _rate_limit_wait(kind)
        if wait is None:
            wait, backoff = backoff, min(backoff * 2, 600.0)
        if waited + wait > RATE_LIMIT_MAX_WAIT:
            raise PlatformError(f"GitHub's {kind} rate limit is still exhausted after waiting {int(waited // 60)} min for "
                                f"`{' '.join(cmd[:3])}`",
                                hint="another tool is using this account's GitHub budget (for example another session's CI waits "
                                     "or a polling script): stop it, then run the command again")
        until = time.strftime("%H:%M", time.gmtime(now() + wait))
        print(f"GitHub rate limit ({kind}): waiting until {until} UTC", file=sys.stderr, flush=True)
        slept = _rate_limit_sleep(wait, kind)
        waited += slept
        _RATE_WAITED[0] += slept
        _journey_wait(slept, kind)
    if check and proc.returncode != 0:
        lines = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = lines[:1] + lines[-5:] if shared and len(lines) > 6 else lines[-6:]   # a lock error: keep the line naming it
        raise PlatformError(f"`{' '.join(cmd[:4])}` failed (exit {proc.returncode}): " + " | ".join(detail))
    return proc


def git_dir(repo: Path | str) -> Path | None:
    """The absolute git dir of this checkout (`git rev-parse --git-dir`): per-run state lives here, so a linked
    worktree never sees state another checkout wrote (ADR-051). For the main checkout it is the `.git` directory."""
    out = run(["git", "rev-parse", "--git-dir"], cwd=repo, check=False).stdout.strip()
    if not out:
        return None
    return (Path(out) if Path(out).is_absolute() else Path(repo) / out).resolve()


GITHUB_HOST = "github.com"
PLATFORM_HOST = GITHUB_HOST   # the host of the platform's own repository (feedback, automatic issues), whatever origin's is (#1361)
# a remote URL on any GitHub host (#1338, #1348): https://host/owner/name(.git), ssh://git@host[:port]/owner/name,
# git@host:owner/name; a local path or file:// URL does not match
_REMOTE_URL = re.compile(r"^(?:[a-z][a-z0-9+.-]*://)?(?:[^@/\s]+@)?([a-z0-9-]+(?:\.[a-z0-9-]+)*)(?::\d+)?[:/]+"
                         r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", re.I)


def parse_remote(url: str | None) -> tuple[str, str] | None:
    """(host, owner/name) of a GitHub remote URL on any host (github.com or a GitHub Enterprise host), else None."""
    url = (url or "").strip()
    if "://" not in url and ":" not in url:      # a relative path such as a/b/c is no remote of a host
        return None
    m = _REMOTE_URL.match(url)
    if not m or m.group(1).lower() == "file":
        return None
    return m.group(1).lower(), f"{m.group(2)}/{m.group(3)}"


def origin_remote(repo: Path | str | None) -> tuple[str, str] | None:
    """(host, owner/name) of the configured origin of `repo` (an `insteadOf` rewrite does not apply), else None."""
    if repo is None:
        return None
    try:
        url = run(["git", "config", "--get", "remote.origin.url"], cwd=repo, check=False).stdout
    except (PlatformError, OSError):
        return None
    return parse_remote(url)


_WEB_URL = re.compile(r"^https?://([^/\s@]+@)?([a-z0-9-]+(?:\.[a-z0-9-]+)*)(?::\d+)?/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/?#]|$)", re.I)


def parse_web_url(url: str | None) -> tuple[str, str] | None:
    """(host, owner/name) of a web URL into a repository on any GitHub host, such as https://<host>/<owner>/<name>/pull/3
    or .../issues/7 or .../actions/runs/9 (#1358), else None."""
    m = _WEB_URL.match((url or "").strip())
    return (m.group(2).lower(), f"{m.group(3)}/{m.group(4)}") if m else None


def url_slug(url: str | None) -> str | None:
    """owner/name of a web URL into a repository on any GitHub host (#1358), else None."""
    found = parse_web_url(url)
    return found[1] if found else None


def gh_repo(slug: str, host: str | None) -> str:
    """The `gh -R` value for `slug` on `host`: HOST/OWNER/NAME, so gh does not look it up on its default host (#1361);
    the bare slug on github.com or without a host."""
    return f"{host}/{slug}" if host and host != GITHUB_HOST else slug


def user_gh_host() -> str | None:
    """GH_HOST as the user set it; None when unset or set by `origin_gh_host` for the repo being read (#1361)."""
    return None if _ORIGIN_GH_HOST else ((os.environ.get("GH_HOST") or "").strip().lower() or None)


def gh_host(repo: Path | str | None = None) -> str:
    """The GitHub host: of `repo`'s origin, else GH_HOST, else github.com."""
    found = origin_remote(repo)
    return found[0] if found else (os.environ.get("GH_HOST") or GITHUB_HOST).strip().lower()


def web_url(slug: str, repo: Path | str | None = None, host: str | None = None) -> str:
    """https://<host>/<owner>/<name>, on the host `repo`'s origin (or `host`, GH_HOST, github.com) names (#1338)."""
    return f"https://{host or gh_host(repo)}/{slug}"


_ORIGIN_GH_HOST = False   # GH_HOST is the one `origin_gh_host` set, not the user's


@contextlib.contextmanager
def origin_gh_host(repo: Path | str | None):
    """GH_HOST set to the host of `repo`'s origin while inside, when that host is not github.com and GH_HOST is unset: then
    `gh api repos/<owner>/<name>` and `gh ... -R <owner>/<name>` reach the GitHub Enterprise host the repo lives on (#1348)."""
    found = origin_remote(repo)
    if not found or found[0] == GITHUB_HOST or os.environ.get("GH_HOST"):
        yield
        return
    global _ORIGIN_GH_HOST
    os.environ["GH_HOST"], _ORIGIN_GH_HOST = found[0], True
    try:
        yield
    finally:
        os.environ.pop("GH_HOST", None)
        _ORIGIN_GH_HOST = False


def install_hint(tool: str) -> str | None:
    return {
        "gh": "brew install gh && gh auth login",
        "git": "install git",
        "devbox": "curl -fsSL https://get.jetify.com/devbox/install.sh | bash",
        "docker": "install and start Docker Desktop",
        "uv": "brew install uv",
        "kubectl": "provided by `devbox shell` in a gitops repo",
    }.get(tool)


def find_copier() -> list[str]:
    """Command prefix that runs copier: PATH, ~/.local/bin (uv tool), or an ephemeral uv tool run."""
    found = shutil.which("copier")
    if found:
        return [found]
    local = Path.home() / ".local" / "bin" / "copier"
    if local.is_file():
        return [str(local)]
    if shutil.which("uv"):
        return ["uv", "tool", "run", "--from", "copier", "copier"]
    raise PlatformError("copier is not installed and uv is unavailable", hint="brew install uv && uv tool install copier")


def has_gh() -> bool:
    return shutil.which("gh") is not None


def gh_login() -> str | None:
    if not has_gh():
        return None
    import ghaccess   # here: ghaccess imports core
    p = run(["gh", "api", "user", "-q", ".login"], check=False, env=ghaccess.full_login("read your login name"))   # /user refuses App tokens
    return p.stdout.strip() or None if p.returncode == 0 else None


# ---------- platform version / changelog ----------

_VERSION_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\](?: — (\S+))?", re.M)


def platform_version(root: Path = PLATFORM_ROOT) -> str:
    """Latest released version from docs/CHANGELOG.md (the first `## [x.y.z]` heading)."""
    text = (root / "docs" / "CHANGELOG.md").read_text()
    m = _VERSION_RE.search(text)
    return m.group(1) if m else "0.0.0"


def vtuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def changelog_between(old: str | None, new: str, root: Path = PLATFORM_ROOT) -> str:
    """CHANGELOG sections with old < version <= new, as one text block (empty if unknown)."""
    text = (root / "docs" / "CHANGELOG.md").read_text()
    heads = list(_VERSION_RE.finditer(text))
    out = []
    for i, m in enumerate(heads):
        v = m.group(1)
        if vtuple(v) <= vtuple(new) and (old is None or vtuple(v) > vtuple(old)):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            out.append(text[m.start():end].strip())
    return "\n\n".join(out)


def read_stamp(repo: Path) -> dict[str, str]:
    f = repo / ".platform-version"
    if not f.is_file():
        return {}
    data = {}
    for line in f.read_text().splitlines():
        if ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip()
    if "shape" in data:
        data["shape"] = registry.canonical(data["shape"])   # spec 248: a stamp written before 6.0 names the shape formerly called gitops-app
    return data


def write_stamp(repo: Path, shape: str, ref: str) -> None:
    (repo / ".platform-version").write_text(
        "# Written by /component:new and /platform:update; read by /platform:doctor.\n"
        f"platform: {platform_version()}\nshape: {shape}\nref: {ref}\n"
    )


# ---------- reporting ----------

@dataclass
class Report:
    """What a command intends to do / did, rendered as text or JSON."""

    title: str
    will_do: list[str] = field(default_factory=list)       # outward-facing steps are prefixed with "[outward]"
    did: list[str] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    undo: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    show_plan: bool = False     # a real run prints the plan a --dry-run would, so no separate preview is needed (journey 35)

    def text(self, dry_run: bool) -> str:
        lines = [f"## {self.title}" + ("  (dry run — nothing was changed)" if dry_run else "")]
        if dry_run:
            lines += ["", "What I will do:"] + [f"  {i}. {s}" for i, s in enumerate(self.will_do, 1)]
        else:
            if plan := [s for s in self.will_do if self.show_plan and not s.startswith("[outward]") and s not in self.did]:
                lines += ["", "Plan:"] + [f"  {i}. {s}" for i, s in enumerate(plan, 1)]
            lines += ["", "What happened:"] + [f"  ✓ {s}" for s in self.did]
        if self.next_steps:
            lines += ["", "Next:"] + [f"  - {s}" for s in self.next_steps]
        if self.undo and not dry_run:
            lines += ["", "To undo:"] + [f"  - {s}" for s in self.undo]
        return "\n".join(lines)

    def emit(self, dry_run: bool, as_json: bool) -> None:
        if as_json:
            print(json.dumps({"title": self.title, "dry_run": dry_run, "will_do": self.will_do, "did": self.did,
                              "next": self.next_steps, "undo": self.undo, **self.data}, indent=2))
        else:
            print(self.text(dry_run))


PR_BODY = ".pr-body.md"   # where agents write a PR body: Claude Code never lets edits into .git/, even under acceptEdits


def _own_git_dir(repo: Path) -> Path | None:
    """git_dir(), else a plain `.git` directory (a repo git cannot read, e.g. a bare skeleton)."""
    return git_dir(repo) or (repo / ".git" if (repo / ".git").is_dir() else None)


def git_path(repo: Path, given: str | Path) -> Path:
    """`given` relative to the repo, where a `.git/…` path means this checkout's git dir: in a linked worktree `.git`
    is a file and the git dir lives elsewhere (#227)."""
    p = Path(given)
    if p.is_absolute():
        return p
    if p.parts[:1] == (".git",) and (gd := _own_git_dir(repo)) is not None:
        return gd.joinpath(*p.parts[1:])
    return repo / p


def stage_pr_body(repo: Path, given: str | Path) -> Path:
    """The PR body the model wrote, moved out of the work tree into the git dir's PR_BODY.md (so no commit picks it up)
    and returned; in a linked worktree that is the worktree's own git dir (#227). A file already in the git dir is used
    as it is; `.git/PR_BODY.md` is still found when the default `.pr-body.md` is missing."""
    path = git_path(repo, given)
    gd = _own_git_dir(repo)
    if gd is None:
        return path
    staged = gd / "PR_BODY.md"
    if not path.is_file() and Path(given).name == PR_BODY and staged.is_file():
        return staged
    if not path.is_file() or gd in path.resolve().parents:
        return path
    staged.write_text(path.read_text())
    path.unlink()
    return staged


def git_identity(repo: Path) -> list[str]:
    """`-c user.name=… -c user.email=…` fallbacks so commits never fail on a missing identity."""
    name = run(["git", "config", "user.name"], cwd=repo, check=False).stdout.strip() or "claude-bootstrap"
    email = run(["git", "config", "user.email"], cwd=repo, check=False).stdout.strip() or "claude-bootstrap@users.noreply.github.com"
    return ["-c", f"user.name={name}", "-c", f"user.email={email}"]
