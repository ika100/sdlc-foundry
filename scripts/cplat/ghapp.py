"""The GitHub App of an owner mints the short-lived tokens CI steps, the daily token check and dispatched units use (spec 242).

One module: the RS256 JWT (pure Python), the installation lookup and the mint with its fixed failure reasons, the registry of
purposes (`PURPOSES`), the owner's key on this host, the token cache of a dispatched unit, and the commands
`cplat platform app token | git-credential | setup`.

Seams tests replace: `api()` (the one network call) and `now()`. No token or key value is printed except by `--print` and the
`::add-mask::` line.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

APP_PERMISSIONS: dict[str, str] = {"contents": "write", "pull_requests": "write", "issues": "write", "metadata": "read",
                                   "checks": "read", "actions": "read"}
NEW_PERMISSIONS: dict[str, str] = {"checks": "read", "actions": "read"}   # what an App from before spec 293 may lack
UNIT_OPTIONAL = NEW_PERMISSIONS                                            # asked by `unit` only when granted
_SPEC_242_PERMISSIONS = {"contents": "write", "pull_requests": "write", "issues": "write", "metadata": "read"}   # an answer without `permissions`
_LEVELS = {"read": 1, "write": 2, "admin": 3}
REPLACED = ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "PACKAGES_READ_TOKEN")
TIMEOUT_S = 10.0
MAX_TTL = datetime.timedelta(minutes=60)
_SLUG = re.compile(r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")
_OWNER = re.compile(r"[\w.-]+")
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


@dataclass(frozen=True)
class Purpose:
    replaces: str
    permissions: dict[str, str]


PURPOSES: dict[str, Purpose] = {
    "pin-dev": Purpose("GITOPS_TOKEN", {"contents": "write", "pull_requests": "write"}),
    "service-repos": Purpose("SERVICE_REPOS_READ_TOKEN", {"contents": "read"}),
    "alerts": Purpose("ALERTS_TOKEN", {"issues": "write"}),
    "systems": Purpose("SYSTEMS_TOKEN", {"contents": "read"}),
    "wheels": Purpose("PACKAGES_READ_TOKEN", {"contents": "read"}),
    "unit": Purpose("(dispatcher)", {"contents": "write", "pull_requests": "write", "issues": "write"}),
    "session": Purpose("(interactive session)", {"contents": "write", "pull_requests": "write", "issues": "write",
                                                 "checks": "read", "actions": "read"}),
}


@dataclass(frozen=True)
class Token:
    value: str
    expires_at: datetime.datetime
    repos: tuple[str, ...]
    permissions: dict[str, str]
    granted: dict[str, str] = field(default_factory=dict)   # the installation's permissions


@dataclass(frozen=True)
class StoredApp:
    owner: str
    app_id: str
    slug: str
    installation_id: int | str
    pem: str


class AppError(Exception):
    """A mint failed for one of the fixed reasons; `repo` is the owner/name the error line names."""

    def __init__(self, reason: str, repo: str = "", missing: dict[str, str] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.repo = repo
        self.missing = dict(missing or {})


def app_name(owner: str) -> str:
    return f"{owner}-cplat"


def now() -> datetime.datetime:   # seam
    return datetime.datetime.now(datetime.timezone.utc)


def error_line(e: AppError) -> str:
    return f"GitHub App cannot mint a token for {e.repo}: {e.reason}; run cplat platform doctor in {e.repo}"


# ---------------- RS256, in pure Python ----------------

def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _der(data: bytes, pos: int, tag: int) -> tuple[bytes, int]:
    """The body of the DER element of `tag` at `pos` and the position after it."""
    if pos + 2 > len(data) or data[pos] != tag:
        raise ValueError("unexpected DER element")
    size, pos = data[pos + 1], pos + 2
    if size & 0x80:
        count = size & 0x7F
        if count == 0 or count > 4 or pos + count > len(data):
            raise ValueError("bad DER length")
        size, pos = int.from_bytes(data[pos:pos + count], "big"), pos + count
    if pos + size > len(data):
        raise ValueError("truncated DER")
    return data[pos:pos + size], pos + size


def _rsa_numbers(pem: str) -> tuple[int, int]:
    """(n, d) of a `RSA PRIVATE KEY` (PKCS#1) or `PRIVATE KEY` (PKCS#8) PEM; ValueError when it is neither."""
    m = re.search(r"-----BEGIN (RSA PRIVATE KEY|PRIVATE KEY)-----(.+?)-----END \1-----", pem, re.S)
    if not m:
        raise ValueError("no PEM private key")
    der = base64.b64decode("".join(m.group(2).split()), validate=True)
    body, _ = _der(der, 0, 0x30)
    if m.group(1) == "PRIVATE KEY":
        _, pos = _der(body, 0, 0x02)
        _, pos = _der(body, pos, 0x30)
        octets, _ = _der(body, pos, 0x04)
        body, _ = _der(octets, 0, 0x30)
    ints: list[int] = []
    pos = 0
    for _ in range(4):
        raw, pos = _der(body, pos, 0x02)
        ints.append(int.from_bytes(raw, "big"))
    _, n, _, d = ints
    if n.bit_length() < 496 or not 0 < d < n:
        raise ValueError("not an RSA key")
    return n, d


def jwt(app_id: str, pem: str, now: datetime.datetime) -> str:
    """The App's JWT: iat = now - 60 s, exp = now + 540 s, iss = app id; AppError("key rejected") on an unreadable PEM."""
    try:
        n, d = _rsa_numbers(pem)
    except (ValueError, TypeError) as e:
        raise AppError("key rejected") from e
    head = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = {"iat": int((now - datetime.timedelta(seconds=60)).timestamp()),
              "exp": int((now + datetime.timedelta(seconds=540)).timestamp()), "iss": str(app_id)}
    signing = f"{head}.{_b64url(json.dumps(claims, separators=(',', ':')).encode())}"
    size = (n.bit_length() + 7) // 8
    digest = _SHA256_PREFIX + hashlib.sha256(signing.encode()).digest()
    if size < len(digest) + 11:
        raise AppError("key rejected")
    em = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    sig = pow(int.from_bytes(em, "big"), d, n).to_bytes(size, "big")
    return f"{signing}.{_b64url(sig)}"


# ---------------- the one network seam ----------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # noqa: D102  (the bearer stays on the API host)
        return None


def api(method: str, path: str, *, bearer: str, body: dict | None = None) -> tuple[int, dict]:
    """(status, JSON object) of one API request; a connection error raises OSError. Tests replace this."""
    base = (os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{base}/{path.lstrip('/')}", data=data, method=method, headers={
        "Authorization": f"Bearer {bearer}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "sdlc-foundry-cplat",
        **({"Content-Type": "application/json"} if data is not None else {})})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=TIMEOUT_S) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    try:
        doc = json.loads(raw or b"{}")
    except ValueError:
        doc = {}
    return status, doc if isinstance(doc, dict) else {}


def _parse_time(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(datetime.timezone.utc)


# ---------------- mint ----------------

def missing_permissions(granted: dict[str, str], wanted: dict[str, str]) -> dict[str, str]:
    """The entries of `wanted` that `granted` does not satisfy ("write" satisfies "read")."""
    return {k: v for k, v in wanted.items() if _LEVELS.get(granted.get(k, ""), 0) < _LEVELS.get(v, 1)}


def mint(app_id: str, pem: str, repos: list[str], permissions: dict[str, str], *, holder: str,
         optional: dict[str, str] | None = None) -> Token:
    """An installation token for `repos` with `permissions`, or an AppError with one of the fixed reasons (design.md)."""
    if not (pem or "").strip():
        raise AppError("key missing", holder)
    try:
        bearer = jwt(app_id, pem, now())
        status, _ = api("GET", "/app", bearer=bearer)
        if status == 401:
            raise AppError("key rejected", holder)
        if status != 200:
            raise AppError(f"GitHub answered HTTP {status}", holder)
        installation, granted = _installation(bearer, repos, holder)
        gap = missing_permissions(granted, permissions)
        if gap:
            raise AppError("permission missing", holder, missing=gap)
        asked = {**permissions, **{k: v for k, v in (optional or {}).items() if not missing_permissions(granted, {k: v})}}
        status, doc = api("POST", f"/app/installations/{installation}/access_tokens", bearer=bearer,
                          body={"repositories": [r.split("/", 1)[-1] for r in repos], "permissions": asked})
    except AppError as e:
        e.repo = e.repo or holder
        raise
    except OSError as e:
        raise AppError("network error", holder) from e
    if status == 422:
        raise AppError("permission missing", holder)
    if status != 201:
        raise AppError(f"GitHub answered HTTP {status}", holder)
    try:
        expires = min(_parse_time(str(doc["expires_at"])), now() + MAX_TTL)
        return Token(str(doc["token"]), expires, tuple(repos), asked, dict(granted))
    except (KeyError, ValueError) as e:
        raise AppError("GitHub answered HTTP 201", holder) from e


def _installation(bearer: str, repos: list[str], holder: str) -> tuple[int | str, dict[str, str]]:
    """The installation id and permissions; the first repo's answer counts (one installation per owner)."""
    found: tuple[int | str, dict[str, str]] | None = None
    for repo in repos:
        owner, name = repo.split("/", 1)
        status, doc = api("GET", f"/repos/{owner}/{name}/installation", bearer=bearer)
        if status == 404:
            others = [api("GET", f"/{kind}/{owner}/installation", bearer=bearer)[0] for kind in ("orgs", "users")]
            if all(code == 404 for code in others):
                raise AppError("App uninstalled", holder)
            if 200 not in others:
                raise AppError(f"GitHub answered HTTP {next(c for c in others if c != 404)}", holder)
            raise AppError("repo not selected", repo)
        if status == 401:
            raise AppError("key rejected", holder)
        if status != 200 or "id" not in doc:
            raise AppError(f"GitHub answered HTTP {status}", holder)
        perms = doc.get("permissions")
        found = found if found is not None else (doc["id"], {str(k): str(v) for k, v in perms.items()}
                                                 if isinstance(perms, dict) else _SPEC_242_PERMISSIONS)
    if found is None:
        raise AppError("repo not selected", holder)
    return found


def installation_permissions(app: StoredApp, repo: str) -> dict[str, str]:
    """The permissions the installation grants for `repo`; AppError with a fixed reason on failure."""
    try:
        bearer = jwt(app.app_id, app.pem, now())
        status, _ = api("GET", "/app", bearer=bearer)
        if status == 401:
            raise AppError("key rejected", repo)
        if status != 200:
            raise AppError(f"GitHub answered HTTP {status}", repo)
        return _installation(bearer, [repo], repo)[1]
    except AppError as e:
        e.repo = e.repo or repo
        raise
    except OSError as e:
        raise AppError("network error", repo) from e


# ---------------- the repos of a purpose ----------------

def _slug(text: str) -> str | None:
    m = _SLUG.search((text or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def _unique(slugs: list[str | None]) -> list[str]:
    return list(dict.fromkeys(s for s in slugs if s))


def _pin_dev(repo_dir: Path) -> list[str]:
    import ship
    return _unique([_slug(a) for a in ship.gitops_apps(repo_dir)])


def _component_repos(repo_dir: Path) -> list[str]:
    import model
    root = repo_dir / "applications"
    found: list[str | None] = []
    for d in sorted(p for p in root.glob("*") if p.is_dir()) if root.is_dir() else []:
        try:
            found += [_slug(c.repo or "") for c in model.load_dir(d).components]
        except Exception:  # noqa: BLE001  (an unreadable app is skipped; the next one may do)
            continue
    return _unique(found)


def _system_repos(repo_dir: Path) -> list[str]:
    import yaml
    try:
        systems = (yaml.safe_load((repo_dir / "cluster.yaml").read_text()) or {}).get("systems") or {}
        return _unique([_slug(str(e.get("repo") or "")) for e in systems.values() if isinstance(e, dict)])
    except (OSError, yaml.YAMLError, AttributeError):
        return []


def _owner_of(repo_dir: Path) -> str | None:
    import core
    found = core.origin_remote(repo_dir)
    slug = found[1] if found else os.environ.get("GITHUB_REPOSITORY", "")
    return slug.split("/", 1)[0].lower() if "/" in slug else None


def _wheel_repos(repo_dir: Path) -> list[str]:
    import doctor_packages
    owner = _owner_of(repo_dir)
    try:
        text = (repo_dir / "pyproject.toml").read_text()
    except OSError:
        return []
    slugs = [f"{o}/{r}" for o, r in doctor_packages.wheel_sources(text)]
    return _unique([s for s in slugs if owner and s.split("/", 1)[0].lower() == owner])


_REPO_READERS: dict[str, Callable[[Path], list[str]]] = {
    "pin-dev": _pin_dev, "service-repos": _component_repos, "alerts": _component_repos, "systems": _system_repos,
    "wheels": _wheel_repos,
}


def repos_for(purpose: str, repo_dir: Path) -> list[str]:
    reader = _REPO_READERS.get(purpose)
    return reader(Path(repo_dir)) if reader else []


def purposes_for(repo_dir: Path) -> list[str]:
    return [p for p in PURPOSES if p in _REPO_READERS and repos_for(p, repo_dir)]


# ---------------- the owner's key on this host ----------------

def _store_dir() -> Path:
    import settings
    return settings.user_file().parent / "github-apps"


def _write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(text)


def stored(owner: str) -> StoredApp | None:
    if not _OWNER.fullmatch(owner or ""):
        return None
    base = _store_dir()
    try:
        meta = json.loads((base / f"{owner}.json").read_text())
        pem = (base / f"{owner}.pem").read_text()
        return StoredApp(owner, str(meta["app_id"]), str(meta["slug"]), meta["installation_id"], pem)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def store(app: StoredApp) -> None:
    if not _OWNER.fullmatch(app.owner):
        raise ValueError(f"not an owner name: {app.owner!r}")
    base = _store_dir()
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(base, 0o700)
    _write_private(base / f"{app.owner}.pem", app.pem)
    _write_private(base / f"{app.owner}.json",
                   json.dumps({"app_id": app.app_id, "slug": app.slug, "installation_id": app.installation_id}))


# ---------------- the token cache of a unit ----------------

def cached(cache: Path, app: StoredApp, repos: list[str], permissions: dict[str, str], margin_s: int = 600,
           *, holder: str | None = None, optional: dict[str, str] | None = None) -> Token:
    """The token in `cache` while it has `margin_s` left and covers exactly `repos`; else a new one (under a file lock)."""
    import fcntl
    cache = Path(cache)
    cache.parent.mkdir(parents=True, exist_ok=True)
    with open(cache.with_name(cache.name + ".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            doc = json.loads(cache.read_text())
            expires = _parse_time(doc["expires_at"])
            if doc["repos"] == repos and (expires - now()).total_seconds() >= margin_s and doc["token"]:
                asked, granted = doc.get("permissions"), doc.get("granted")
                return Token(str(doc["token"]), expires, tuple(repos), dict(asked) if isinstance(asked, dict) else dict(permissions),
                             dict(granted) if isinstance(granted, dict) else {})
        except (OSError, ValueError, KeyError, TypeError):
            pass
        token = mint(app.app_id, app.pem, repos, permissions, holder=holder or repos[0], optional=optional)
        _write_private(cache, json.dumps({"token": token.value, "expires_at": token.expires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                          "repos": list(repos), "permissions": token.permissions, "granted": token.granted}))
        return token


# ---------------- the commands ----------------

def _holder(repo_dir: Path, fallback: str = "") -> str:
    import core
    env = os.environ.get("GITHUB_REPOSITORY", "")
    if env:
        return env
    found = core.origin_remote(repo_dir)
    return found[1] if found else fallback


def _app_env_token(repo_dir: Path, purpose: str) -> Token:
    repos = [r for r in os.environ.get("CPLAT_APP_REPOS", "").split(",") if r]
    holder = _holder(repo_dir, repos[0] if repos else "")
    owner = os.environ.get("CPLAT_APP_OWNER", "")
    app = stored(owner)
    cache = os.environ.get("CPLAT_APP_CACHE", "")
    if not repos or app is None or not cache:
        raise AppError("key missing", holder)
    return cached(Path(cache), app, repos, PURPOSES[purpose].permissions, holder=holder,
                  optional=UNIT_OPTIONAL if purpose == "unit" else None)


def _step_token(purpose: str, repos: list[str], holder: str) -> Token:
    return mint(os.environ.get("PLATFORM_APP_ID", ""), os.environ.get("PLATFORM_APP_PRIVATE_KEY", ""), repos,
                PURPOSES[purpose].permissions, holder=holder)


def _append_output(name: str, value: str) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a") as f:
            f.write(f"{name}={value}\n")


def _token(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir)
    holder = _holder(repo_dir)
    try:
        if args.purpose in ("unit", "session"):
            token = _app_env_token(repo_dir, args.purpose)
        else:
            repos = repos_for(args.purpose, repo_dir)
            if not repos:
                if not args.print:
                    print(f"::notice::no repo needs a GitHub App token for {args.purpose}")
                if args.github_output:
                    _append_output(args.github_output, "")
                return 0
            token = _step_token(args.purpose, repos, holder)
    except AppError as e:
        line = error_line(e)
        if args.print:
            print(line, file=sys.stderr)
        else:
            print(f"::error::{line}")
        return 1
    if args.print:
        print(token.value)
        return 0
    if args.github_output:
        print(f"::add-mask::{token.value}")
    perms = ", ".join(f"{k}={v}" for k, v in token.permissions.items())
    print(f"GitHub App token for {', '.join(token.repos)}: {perms} (expires {token.expires_at.strftime('%Y-%m-%dT%H:%M:%SZ')})")
    if args.github_output:
        _append_output(args.github_output, token.value)
    if args.netrc:
        netrc = Path.home() / ".netrc"
        _write_private(netrc, f"machine github.com login x-access-token password {token.value}\n")
        _append_output("netrc", str(netrc))
    return 0


def _git_credential(args: argparse.Namespace) -> int:
    if args.action != "get":
        return 0
    text = sys.stdin.read()
    fields = dict(ln.split("=", 1) for ln in text.splitlines() if "=" in ln)
    if fields.get("host", "github.com") != "github.com":
        return 0
    if os.environ.get("CPLAT_GH_LOGIN"):
        real = os.environ.get("CPLAT_REAL_GH", "")
        if not real:
            print("git credential: CPLAT_GH_LOGIN is set but the real gh is unknown", file=sys.stderr)
            return 1
        done = subprocess.run([real, "auth", "git-credential", "get"], input=text, stdout=subprocess.PIPE, text=True, check=False)
        sys.stdout.write(done.stdout)
        return done.returncode
    purpose = os.environ.get("CPLAT_APP_PURPOSE") or "unit"
    try:
        token = _app_env_token(Path.cwd(), purpose if purpose in ("unit", "session") else "unit")
    except AppError as e:
        print(error_line(e), file=sys.stderr)
        return 1
    print(f"username=x-access-token\npassword={token.value}")
    return 0


def _setup(rest: list[str]) -> int:
    with contextlib.suppress(ModuleNotFoundError):
        import ghapp_setup
        return int(ghapp_setup.main(rest))
    print("cplat platform app setup is not available yet", file=sys.stderr)
    return 2


def main(argv: list[str]) -> int:
    if argv and argv[0] == "setup":
        return _setup(argv[1:])
    parser = argparse.ArgumentParser(prog="cplat platform app", description="the GitHub App of an owner (spec 242)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    tok = sub.add_parser("token", help="mint an installation token for a purpose")
    tok.add_argument("--purpose", required=True, choices=list(PURPOSES))
    tok.add_argument("--repo-dir", default=".")
    tok.add_argument("--github-output", metavar="NAME")
    tok.add_argument("--netrc", action="store_true")
    tok.add_argument("--print", action="store_true")
    cred = sub.add_parser("git-credential", help="the git credential helper of a dispatched unit")
    cred.add_argument("action", choices=["get", "store", "erase"])
    sub.add_parser("setup", help="create and install the App (system repo or cluster repo)")
    args = parser.parse_args(argv)
    return _token(args) if args.cmd == "token" else _git_credential(args)
