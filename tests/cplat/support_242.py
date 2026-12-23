"""Spec 242 test world (not a test module): a fake GitHub behind `ghapp.api`, a throw-away RSA key and the repos of the holders.

`ghapp` and the other modules of the spec are imported inside the helpers, so a missing module fails the test that needs it and
never the collection of the others. Nothing here reaches the network. The RSA key is generated at test time (seeded, 1024 bit,
pure Python), so no key material is committed."""
from __future__ import annotations

import base64
import datetime as dt
import functools
import importlib
import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

OWNER = "acme"
APP_ID = "4242"
SLUG = "acme-cplat"
INSTALLATION_ID = 777
HOLDER = "acme/shop-api"          # a component repo
GITOPS = "acme/shop-gitops"       # its system repo
OTHER_GITOPS = "acme/other-gitops"
NOW = dt.datetime(2026, 12, 12, 10, 0, 0, tzinfo=dt.timezone.utc)
PERSONAL = "ghp_PersonalTokenValue0123456789abcdefABCD"  # pragma: allowlist secret
REASONS = ("App uninstalled", "repo not selected", "key rejected", "permission missing", "key missing")


def mod(name: str):
    return importlib.import_module(name)


# ---------------- a throw-away RSA key ----------------

def _is_prime(n: int, rng: random.Random) -> bool:
    if n < 2 or n % 2 == 0:
        return n == 2
    for p in (3, 5, 7, 11, 13, 17, 19, 23, 29):
        if n % p == 0:
            return n == p
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(20):
        a = rng.randrange(2, n - 2)
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits: int, rng: random.Random) -> int:
    while True:
        c = rng.getrandbits(bits) | (1 << (bits - 1)) | (1 << (bits - 2)) | 1
        if _is_prime(c, rng):
            return c


def _der(tag: int, body: bytes) -> bytes:
    n = len(body)
    if n < 0x80:
        length = bytes([n])
    else:
        raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
        length = bytes([0x80 | len(raw)]) + raw
    return bytes([tag]) + length + body


def _int(v: int) -> bytes:
    raw = v.to_bytes(max(1, (v.bit_length() + 7) // 8), "big")
    if raw[0] & 0x80:
        raw = b"\x00" + raw
    return _der(0x02, raw)


def _pem(label: str, der: bytes) -> str:
    b64 = base64.b64encode(der).decode()
    lines = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    return f"-----BEGIN {label}-----\n" + "\n".join(lines) + f"\n-----END {label}-----\n"


@dataclass(frozen=True)
class Key:
    n: int
    e: int
    pkcs1: str
    pkcs8: str


@functools.lru_cache(maxsize=None)
def rsa_key(seed: int = 242) -> Key:
    rng = random.Random(seed)
    e = 65537
    while True:
        p, q = _prime(512, rng), _prime(512, rng)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e != 0:
            break
    n, d = p * q, pow(e, -1, phi)
    body = b"".join(_int(v) for v in (0, n, e, d, p, q, d % (p - 1), d % (q - 1), pow(q, -1, p)))
    pkcs1 = _der(0x30, body)
    alg = _der(0x30, _der(0x06, bytes.fromhex("2a864886f70d010101")) + _der(0x05, b""))
    pkcs8 = _der(0x30, _int(0) + alg + _der(0x04, pkcs1))
    return Key(n, e, _pem("RSA PRIVATE KEY", pkcs1), _pem("PRIVATE KEY", pkcs8))


SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def verify_rs256(token: str, key: Key) -> dict:
    """Check the signature of a JWT with the public numbers of the test key (independent of ghapp); returns header, claims."""
    import hashlib
    head, claims, sig = token.split(".")

    def unb64(s: str) -> bytes:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

    k = (key.n.bit_length() + 7) // 8
    em = pow(int.from_bytes(unb64(sig), "big"), key.e, key.n).to_bytes(k, "big")
    digest = hashlib.sha256(f"{head}.{claims}".encode()).digest()
    want = b"\x00\x01" + b"\xff" * (k - 3 - len(SHA256_PREFIX) - 32) + b"\x00" + SHA256_PREFIX + digest
    assert em == want, "the RS256 signature does not verify against the key"
    return {"header": json.loads(unb64(head)), "claims": json.loads(unb64(claims))}


# ---------------- the fake GitHub behind ghapp.api ----------------

@dataclass
class Call:
    method: str
    path: str
    bearer: str
    body: dict | None


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class FakeGH:
    """The answers of api.github.com for one owner. `selected` = the repos the installation selects."""
    selected: set[str] = field(default_factory=set)
    installed: bool = True
    key_ok: bool = True
    permission_ok: bool = True
    token_status: int | None = None     # forces the status of the access_tokens request
    ttl_min: int = 60
    kind: str = "Organization"          # of the owner: Organization | User
    selection_mode: str = "selected"    # repository_selection of the installation
    converted: list[str] = field(default_factory=list)   # manifest codes exchanged for an App
    calls: list[Call] = field(default_factory=list)
    minted: list[dict] = field(default_factory=list)   # {"token", "repositories", "permissions"}
    clock: dt.datetime = NOW

    def api(self, method, path, *, bearer, body=None):
        path = "/" + path.lstrip("/")
        self.calls.append(Call(method, path, bearer, body))
        if path == "/app":
            return (200, {"id": int(APP_ID), "slug": SLUG}) if self.key_ok else (401, {"message": "Bad credentials"})
        if not self.key_ok and bearer.count(".") == 2:      # a rejected key learns nothing: every JWT call is refused
            return 401, {"message": "Bad credentials"}
        if m := re.fullmatch(r"/repos/([^/]+)/([^/]+)/installation", path):
            slug = f"{m.group(1)}/{m.group(2)}"
            if self.installed and slug in self.selected:
                return 200, {"id": INSTALLATION_ID}
            return 404, {"message": "Not Found"}
        if m := re.fullmatch(r"/(orgs|users)/([^/]+)/installation", path):
            wants = "orgs" if self.kind == "Organization" else "users"
            if self.installed and m.group(1) == wants:
                return 200, {"id": INSTALLATION_ID, "repository_selection": self.selection_mode,
                             "html_url": f"https://github.com/settings/installations/{INSTALLATION_ID}"}
            return 404, {"message": "Not Found"}
        if m := re.fullmatch(r"/app-manifests/([^/]+)/conversions", path):
            assert method == "POST"
            self.converted.append(m.group(1))
            return 201, {"id": int(APP_ID), "slug": SLUG, "pem": rsa_key().pkcs1, "name": SLUG}
        if m := re.fullmatch(r"/app/installations/(\d+)/access_tokens", path):
            assert method == "POST"
            if self.token_status is not None:
                return self.token_status, {"message": "x"}
            if not self.permission_ok:
                return 422, {"message": "permissions not granted"}
            token = f"ghs_InstallationTokenValue{len(self.minted):04d}abcdefghij"  # pragma: allowlist secret
            self.minted.append({"token": token, "repositories": list((body or {}).get("repositories", [])),
                                "permissions": dict((body or {}).get("permissions", {}))})
            return 201, {"token": token, "expires_at": iso(self.clock + dt.timedelta(minutes=self.ttl_min)),
                         "permissions": (body or {}).get("permissions", {})}
        return 500, {"message": f"unexpected request {method} {path}"}

    def install(self, monkeypatch):
        ghapp = mod("ghapp")
        monkeypatch.setattr(ghapp, "api", self.api)
        monkeypatch.setattr(ghapp, "now", lambda: self.clock)
        return self

    def bearers(self) -> list[str]:
        return [c.bearer for c in self.calls]


def is_jwt(s: str) -> bool:
    return bool(re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]+", s))


# ---------------- the repos of the holders ----------------

def component_repo(root: Path, gitops=(GITOPS, OTHER_GITOPS)) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / ".platform-app.yml").write_text("apps:\n" + "".join(f"  - {g}\n" for g in gitops))
    return root


def gitops_repo(root: Path, apps=(("shop", ("acme/shop-api", "acme/shop-web", "acme/shop-api")),)) -> Path:
    from alerts_fakes import make_app
    root.mkdir(parents=True, exist_ok=True)
    for app, repos in apps:
        make_app(root, addon=None, app=app, services=[{"name": r.split("/")[1], "repo": r} for r in dict.fromkeys(repos)])
    return root


def cluster_repo(root: Path, systems: dict[str, str]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    lines = "".join(f"  {n}:\n    repo: {r}\n" for n, r in systems.items())
    (root / "cluster.yaml").write_text(f"org: acme\nsystems:\n{lines}")
    return root


def wheels_repo(root: Path, *repos: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    deps = "".join(f'  "pkg{i} @ https://github.com/{r}/releases/download/v1/pkg{i}-1-py3-none-any.whl",\n'
                   for i, r in enumerate(repos))
    (root / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "1"\ndependencies = [\n{deps}]\n')
    return root


def origin(root: Path, slug: str) -> Path:
    """Make `root` a git repo whose origin is `slug` (the holder when GITHUB_REPOSITORY is not set)."""
    import subprocess
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    subprocess.run(["git", "remote", "add", "origin", f"https://github.com/{slug}.git"], cwd=root, check=True)
    return root


def app_env(monkeypatch, *, holder: str, pem: str | None = None, app_id: str = APP_ID, output: Path | None = None) -> None:
    monkeypatch.setenv("PLATFORM_APP_ID", app_id)
    monkeypatch.setenv("PLATFORM_APP_PRIVATE_KEY", rsa_key().pkcs1 if pem is None else pem)
    monkeypatch.setenv("GITHUB_REPOSITORY", holder)
    monkeypatch.setenv("GH_TOKEN", PERSONAL)
    for old in ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "PACKAGES_READ_TOKEN"):
        monkeypatch.setenv(old, PERSONAL)
    if output is not None:
        output.write_text("")
        monkeypatch.setenv("GITHUB_OUTPUT", str(output))


def run_token(capsys, purpose: str, repo_dir: Path, *extra: str, name: str = "token") -> tuple[int, str]:
    """`cplat platform app token --purpose <purpose> --repo-dir <dir> --github-output token`; (exit code, stdout + stderr)."""
    ghapp = mod("ghapp")
    capsys.readouterr()
    code = ghapp.main(["token", "--purpose", purpose, "--repo-dir", str(repo_dir), "--github-output", name, *extra])
    out = capsys.readouterr()
    return code, out.out + out.err


def output_of(path: Path) -> dict[str, str]:
    return dict(ln.split("=", 1) for ln in path.read_text().splitlines() if "=" in ln)


def error_line(repo: str, reason: str) -> str:
    return f"GitHub App cannot mint a token for {repo}: {reason}; run cplat platform doctor in {repo}"


def parse_yaml(text: str) -> dict:
    return yaml.safe_load(text)
