"""Shared helpers of the acceptance tests of spec 298 (not a test module, never collected).

`FakeGh` puts a scripted `gh` (and a no-op `copier` and `devbox`) first on PATH: every call is logged with the argv and the
`CPLAT_GH_LOGIN` and `GH_TOKEN` of its environment, and answered by the first rule whose words all occur in the joined argv.
`platform_repo` is a git repo shaped like the platform repo (the real scripts/gate-samples.py, the template workflow and a
manifest). The modules of spec 298 are imported by `module()` inside each test, so a missing module fails that test only.
"""
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]
REAL_SCRIPT = ROOT / "scripts" / "gate-samples.py"
WORKFLOW = "templates/service-python/.github/workflows/ci.yml"
MANIFEST = "tests/cplat/fixtures/gates/manifest.yml"
BASE_TEXT = "jobs:\n  test:\n    steps:\n      - run: pytest\n  security:\n    steps:\n      - run: trivy fs .\n"
OWNER = "acme-corp"
RUNNER = "gate-runner"
NEXT_STEP = "cplat platform gate-samples refresh"


def module(name: str):
    """Import a module of spec 298 inside the test: a missing module fails that test, not the collection."""
    return importlib.import_module(name)


def git(repo, *args) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def settings_file(tmp: Path, monkeypatch, body: dict | None) -> Path:
    """The personal settings file in a fresh XDG_CONFIG_HOME (no file when `body` is None)."""
    home = tmp / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    path = home / "sdlc-foundry" / "settings.yml"
    if body is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(body))
    return path


def capture_settings(owner: str = OWNER, runner: str = RUNNER) -> dict:
    return {"gate_capture": {"owner": owner, "runner": runner}}


def digest(repo: Path) -> str:
    return hashlib.sha256((repo / WORKFLOW).read_bytes()).hexdigest()


def write_manifest(repo: Path, *, fresh: bool = True) -> None:
    out = repo / "tests/cplat/fixtures/gates"
    out.mkdir(parents=True, exist_ok=True)
    (out / "s.json").write_text("{}")
    sha = digest(repo) if fresh else "0" * 64
    m = {"template_workflow": WORKFLOW, "samples": {"s.json": {"template_sha256": sha}}}
    (out / "manifest.yml").write_text(yaml.safe_dump(m, sort_keys=False))


def platform_repo(path: Path) -> Path:
    """A git repo with the real gate-samples.py, the workflow and a manifest that matches it (one commit on main)."""
    (path / "scripts").mkdir(parents=True)
    shutil.copy(REAL_SCRIPT, path / "scripts" / "gate-samples.py")
    wf = path / WORKFLOW
    wf.parent.mkdir(parents=True)
    wf.write_text(BASE_TEXT)
    write_manifest(path)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "T")
    git(path, "config", "user.email", "t@example.com")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "base")
    return path


def change_workflow(repo: Path, text: str) -> str:
    (repo / WORKFLOW).write_text(text)
    git(repo, "commit", "-q", "-am", "workflow")
    return git(repo, "rev-parse", "HEAD")


class FakeGh:
    def __init__(self, tmp: Path, monkeypatch) -> None:
        self.bin = tmp / "fakebin"
        self.bin.mkdir()
        self.log = tmp / "gh-calls.jsonl"
        self.rules_file = tmp / "gh-rules.json"
        self.rules: list[dict] = []
        self._save()
        gh = self.bin / "gh"
        gh.write_text(with_prelude(
            f"#!{sys.executable}\n"
            "import json, os, sys, time\n"
            "args = sys.argv[1:]\n"
            "joined = ' '.join(args)\n"
            "with open(os.environ['FAKE_GH_LOG'], 'a') as f:\n"
            "    f.write(json.dumps({'args': args, 'login': os.environ.get('CPLAT_GH_LOGIN'),"
            " 'token': os.environ.get('GH_TOKEN'), 't': time.time()}) + '\\n')\n"
            "for r in json.load(open(os.environ['FAKE_GH_RULES'])):\n"
            "    if all(s in joined for s in r['match']):\n"
            "        sys.stdout.write(r.get('stdout', ''))\n"
            "        sys.stderr.write(r.get('stderr', ''))\n"
            "        sys.exit(r.get('rc', 0))\n"
            "sys.stderr.write('fake gh: no rule for ' + joined + '\\n')\n"
            "sys.exit(1)\n"))
        gh.chmod(0o755)
        for tool in ("copier", "devbox"):
            f = self.bin / tool
            f.write_text(with_prelude("#!/bin/sh\nexit 0\n"))
            f.chmod(0o755)
        monkeypatch.setenv("PATH", f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}")
        monkeypatch.setenv("FAKE_GH_LOG", str(self.log))
        monkeypatch.setenv("FAKE_GH_RULES", str(self.rules_file))

    def _save(self) -> None:
        self.rules_file.write_text(json.dumps(self.rules))

    def rule(self, *match: str, stdout: str = "", stderr: str = "", rc: int = 0) -> "FakeGh":
        self.rules.append({"match": list(match), "stdout": stdout, "stderr": stderr, "rc": rc})
        self._save()
        return self

    def calls(self) -> list[dict]:
        if not self.log.is_file():
            return []
        return [json.loads(ln) for ln in self.log.read_text().splitlines()]

    def joined(self) -> list[str]:
        return [" ".join(c["args"]) for c in self.calls()]


def user_reply(login: str, scopes: str = "repo, workflow, delete_repo, delete:packages, read:packages") -> str:
    head = f"HTTP/2.0 200 OK\nX-OAuth-Scopes: {scopes}\nContent-Type: application/json\n\n"
    return head + json.dumps({"login": login}) + "\n"


def reachable(fake: FakeGh, login: str = OWNER, scopes: str = "repo, workflow, delete_repo, delete:packages, read:packages"):
    fake.rule("-i", stdout=user_reply(login, scopes))
    return fake


def is_package_delete(joined: str) -> bool:
    return "packages" in joined and "DELETE" in joined


def is_repo_delete(joined: str) -> bool:
    return "packages" not in joined and ("repo delete" in joined or ("DELETE" in joined and "repos/" in joined))
