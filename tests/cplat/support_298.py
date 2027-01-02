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
import re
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
            "sha_file = os.environ.get('FAKE_GH_SHA', '')\n"
            "sha = open(sha_file).read().strip() if sha_file and os.path.exists(sha_file) else ''\n"
            "for r in json.load(open(os.environ['FAKE_GH_RULES'])):\n"
            "    if all(s in joined for s in r['match']):\n"
            "        for fname, body in (r.get('files') or {}).items():\n"
            "            if '-D' in args:\n"
            "                with open(os.path.join(args[args.index('-D') + 1], fname), 'w') as out:\n"
            "                    out.write(body)\n"
            "        sys.stdout.write(r.get('stdout', '').replace('{SHA}', sha))\n"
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
        monkeypatch.setenv("FAKE_GH_SHA", str(tmp / "pushed-sha.txt"))

    def _save(self) -> None:
        self.rules_file.write_text(json.dumps(self.rules))

    def rule(self, *match: str, stdout: str = "", stderr: str = "", rc: int = 0, files: dict | None = None) -> "FakeGh":
        """`{SHA}` in `stdout` becomes the commit the fake git last pushed; `files` are written into the `-D <dir>` of the call."""
        self.rules.append({"match": list(match), "stdout": stdout, "stderr": stderr, "rc": rc, "files": files or {}})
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


# ---------------- the whole capture against a faked GitHub ----------------

RUN_ID = 101
LOG_TEXT = "job docker\nstep build\nerror: boom\n"
SCAN_CHANGED = BASE_TEXT.replace("trivy fs .", "trivy fs --severity HIGH .")
_RUN = {"databaseId": RUN_ID, "headBranch": "main", "headSha": "{SHA}", "status": "completed", "conclusion": "success", "name": "ci",
        "event": "push", "url": f"https://github.com/acme/svc/actions/runs/{RUN_ID}", "displayTitle": "t"}
_FAKE_COPIER = f"""#!{sys.executable}
import json, os, shutil, subprocess, sys
a = sys.argv[1:]
with open(os.environ["FAKE_COPIER_LOG"], "a") as f:
    f.write(json.dumps(a) + "\\n")
src, dst = a[-2], a[-1]
shutil.copytree(src, dst)
subprocess.run(["git", "init", "-q", "-b", "main", dst], check=True)
subprocess.run(["git", "-C", dst, "add", "-A"], check=True)
subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", dst, "commit", "-q", "-m", "bootstrap"], check=True)
"""
_FAKE_GIT = """#!{python}
import json, os, subprocess, sys, time
REAL = {real!r}
a = sys.argv[1:]
url = "https://github.com/"
if a[:1] == ["push"] and len(a) > 1 and a[1].startswith(url):
    bare = os.path.join(os.environ["FAKE_BARE"], a[1][len(url):])
    if not os.path.isdir(bare):
        subprocess.run([REAL, "init", "-q", "--bare", bare], check=True)
    p = subprocess.run([REAL, "push", "-q", bare, *a[2:]])
    if p.returncode == 0:
        head = subprocess.run([REAL, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        with open(os.environ["FAKE_GH_SHA"], "w") as f:
            f.write(head)
    with open(os.environ["FAKE_GIT_LOG"], "a") as f:
        f.write(json.dumps({{"url": a[1], "refs": a[2:], "login": os.environ.get("CPLAT_GH_LOGIN"),
                            "token": os.environ.get("GH_TOKEN"), "t": time.time()}}) + "\\n")
    sys.exit(p.returncode)
os.execv(REAL, [REAL, *a])
"""


class CaptureWorld:
    """A platform repo, a `gate_capture` setting and a faked GitHub: `gh` answers from rules, `git push` to a github.com URL lands in a
    local bare repository under `bare/<owner>/<name>.git`, `copier` renders by copying the template it is given."""

    def __init__(self, tmp: Path, monkeypatch, *, owner: str = OWNER, failed_job: str | None = None) -> None:
        self.owner, self.bare = owner, tmp / "github"
        real_git = shutil.which("git")
        settings_file(tmp, monkeypatch, capture_settings(owner=owner))
        self.fake = FakeGh(tmp, monkeypatch)
        self.pushes = tmp / "git-pushes.jsonl"
        self.copier_log = tmp / "copier-calls.jsonl"
        monkeypatch.setenv("FAKE_BARE", str(self.bare))
        monkeypatch.setenv("FAKE_GIT_LOG", str(self.pushes))
        monkeypatch.setenv("FAKE_COPIER_LOG", str(self.copier_log))
        for name, body in (("git", _FAKE_GIT.format(python=sys.executable, real=real_git)), ("copier", _FAKE_COPIER)):
            f = self.fake.bin / name
            f.write_text(with_prelude(body))
            f.chmod(0o755)
        job = {"name": "docker", "status": "completed", "conclusion": failed_job or "success", "steps": [{"name": "build"}]}
        view = {**_RUN, "jobs": [job]}
        fake = self.fake
        fake.rule("api -i user", stdout=user_reply(owner))
        fake.rule("api user --jq", stdout=owner + "\n")
        fake.rule("--paginate", stdout="[]")
        fake.rule("run", "view", "--log-failed", stdout=LOG_TEXT)
        fake.rule("run", "view", stdout=json.dumps(view))
        fake.rule("run", "list", stdout=json.dumps([_RUN]))
        fake.rule("run", "download", files={"r.json": json.dumps({"Results": []})})
        fake.rule("pr", "list", stdout="[]")
        fake.rule("pr", "create", stdout=f"https://github.com/{owner}/x/pull/1\n")
        fake.rule("artifacts", stdout=json.dumps({"artifacts": [{"name": "image-scan-amd64"}]}))
        fake.rule("commits", stdout=json.dumps({"sha": "{SHA}", "commit": {"message": "m"}}))
        fake.rule("DELETE", "packages", rc=1, stderr="gh: Not Found (HTTP 404)\n")
        fake.rule("")
        self.repo = platform_repo(tmp / "platform")
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "CHANGELOG.md").write_text("## [1.0.0] - 2026-12-01\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "changelog")
        self.change_scan_line()
        (self.repo / "templates/service-python/UNCOMMITTED.txt").write_text("not in the commit\n")

    def change_scan_line(self) -> str:
        return change_workflow(self.repo, SCAN_CHANGED)

    def created(self) -> str:
        """The name of the repository the capture created."""
        for joined in self.fake.joined():
            m = re.search(r"repo create \S+/(gate-capture-\d{8}t\d{6}z-[0-9a-f]{6})", joined)
            if m:
                return m.group(1)
        raise AssertionError("no repository was created: " + "; ".join(self.fake.joined()))

    def remote(self, name: str) -> Path:
        return self.bare / self.owner / f"{name}.git"

    def git_pushes(self) -> list[dict]:
        return [json.loads(ln) for ln in self.pushes.read_text().splitlines()] if self.pushes.is_file() else []
