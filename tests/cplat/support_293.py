"""Spec 293 test world (not a test module): the fake GitHub of spec 242 that also knows the permissions an installation grants,
and a system repo with its components, a stored App key and a clean environment. Nothing reaches the network.

Modules of the spec are imported inside the helpers, so a missing module fails the test that needs it, never the collection."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import support_242 as s
from support_242 import APP_ID, GITOPS, INSTALLATION_ID, OWNER, SLUG, FakeGH

NEW_PERMS = {"contents": "write", "pull_requests": "write", "issues": "write", "metadata": "read", "checks": "read", "actions": "read"}
OLD_PERMS = {"contents": "write", "pull_requests": "write", "issues": "write", "metadata": "read"}
SYSTEM = "shop"
COMPONENTS = ("acme/shop-api", "acme/shop-web")
REPOS = [GITOPS, *COMPONENTS]
OUTSIDE = "acme/private-other"


def satisfied(granted: dict[str, str], wanted: dict[str, str]) -> bool:
    rank = {"read": 1, "write": 2}
    return all(rank.get(granted.get(k, ""), 0) >= rank[v] for k, v in wanted.items())


@dataclass
class FakeApp(FakeGH):
    """FakeGH whose installation answers carry `permissions`; a token request above them is refused with 422, as GitHub does."""
    granted: dict = field(default_factory=lambda: dict(NEW_PERMS))

    def api(self, method, path, *, bearer, body=None):
        p = "/" + path.lstrip("/")
        if re.fullmatch(r"/app/installations/(\d+)/access_tokens", p) and not satisfied(self.granted, (body or {}).get("permissions", {})):
            self.calls.append(s.Call(method, p, bearer, body))
            return 422, {"message": "The permissions requested are not granted to this installation."}
        status, doc = super().api(method, path, bearer=bearer, body=body)
        if status == 200 and (p == "/app" or p.endswith("/installation")):
            doc = {**doc, "permissions": dict(self.granted)}
        return status, doc

    def posts(self) -> list[dict]:
        return [c.body for c in self.calls if c.method == "POST" and c.path.endswith("/access_tokens")]


class World:
    """A system repo `acme/shop-gitops` (components shop-api, shop-web), a stored App key and a clean limited-access environment."""

    def __init__(self, tmp_path: Path, monkeypatch, *, granted=None, selected=None):
        self.tmp, self.mp = tmp_path, monkeypatch
        for name in ("CPLAT_GH_ACCESS", "CPLAT_APP_OWNER", "CPLAT_APP_PURPOSE", "CPLAT_APP_REPOS", "CPLAT_APP_CACHE", "CPLAT_REAL_GH",
                     "CPLAT_GH_LOGIN", "GH_TOKEN", "GITHUB_TOKEN", "GITHUB_REPOSITORY", "CLAUDE_ENV_FILE", "GIT_TERMINAL_PROMPT",
                     "GIT_CONFIG_COUNT"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
        self.fake = FakeApp(selected=set(REPOS if selected is None else selected), granted=dict(granted or NEW_PERMS)).install(monkeypatch)
        ghapp = s.mod("ghapp")
        ghapp.store(ghapp.StoredApp(owner=OWNER, app_id=APP_ID, slug=SLUG, installation_id=INSTALLATION_ID, pem=s.rsa_key().pkcs1))
        self.system = s.origin(s.gitops_repo(tmp_path / "gitops", (("shop", COMPONENTS),)), GITOPS)
        self.component = s.origin(s.component_repo(tmp_path / "api", gitops=(GITOPS,)), "acme/shop-api")

    def settings_file(self) -> Path:
        return self.tmp / "config" / "sdlc-foundry" / "github-access.json"

    def limited(self, capsys, *extra: str):
        ghaccess = s.mod("ghaccess")
        capsys.readouterr()
        code = ghaccess.main(["limited", "--repo-dir", str(self.system), *extra])
        out = capsys.readouterr()
        return code, out.out, out.err

    def command(self, capsys, verb: str, repo: Path | None = None):
        ghaccess = s.mod("ghaccess")
        capsys.readouterr()
        code = ghaccess.main([verb, "--repo-dir", str(repo or self.system)])
        out = capsys.readouterr()
        return code, out.out, out.err

    def session_start(self, capsys, repo: Path, env_file: Path | None):
        """Run the hook command in `repo` (the working directory of a session); returns (code, stdout, env file text)."""
        import os
        ghaccess = s.mod("ghaccess")
        if env_file is not None:
            env_file.write_text("")
            self.mp.setenv("CLAUDE_ENV_FILE", str(env_file))
        old = Path.cwd()
        os.chdir(repo)
        try:
            capsys.readouterr()
            code = ghaccess.main(["session-start"])
        finally:
            os.chdir(old)
        out = capsys.readouterr().out
        return code, out, (env_file.read_text() if env_file is not None else "")


def parse_exports(text: str) -> dict[str, str]:
    """The `export NAME=value` lines of an env file as a dict (shell quoting undone); a `case` guard line for PATH is kept as the value."""
    import shlex
    found: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"export ([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line.strip())
        if m:
            parts = shlex.split(m.group(2))
            found[m.group(1)] = parts[0] if parts else ""
    return found
