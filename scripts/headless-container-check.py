#!/usr/bin/env python3
"""Headless dispatcher check (#1614): the dispatcher runs without a terminal, a stored login or a home directory's history.

Two modes. `run` (on the CI runner) builds a plain Linux image (no `gh`, no Claude Code, no login), starts a container from it with
an empty home and no TTY, and runs `inside` there. `inside` builds a fixture repo, a stub `gh` and a stub `claude`, then:

  1. `cplat platform doctor --unattended` must pass (fake credentials only as variables, the GitHub API answered by a local fixture);
  2. `cplat dispatch start --once` must start one unit, and the real `cplat headless` must call the stub `claude`, which emits a
     `rate_limit_event` and a result;
  3. nothing may have asked for a login (`gh auth`, `claude /login`, `setup-token`) or a terminal, and the home directory stays empty.

The stubs fail loudly when asked for a login. No real token is ever used. Run from the repository root:
`python3 scripts/headless-container-check.py run`.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
IMAGE = "cplat-headless-check:local"
DOCKERFILE = """FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/* \\
 && pip install --no-cache-dir pyyaml ruamel.yaml
RUN useradd --create-home --home-dir /home/clean --shell /bin/sh clean
USER clean
"""
SLUG = "acme/shop-api"

STUB_CLAUDE = r'''#!{py}
import json, os, sys, time
log = open(os.environ["STUB_LOG"], "a")
log.write(json.dumps({{"tool": "claude", "argv": sys.argv[1:], "tty": sys.stdin.isatty()}}) + "\n")
log.close()
if any(a in ("/login", "login", "setup-token", "auth") for a in sys.argv[1:]):
    print("stub claude: asked for a login", file=sys.stderr)
    sys.exit(97)
if "--output-format" not in sys.argv:           # a short agent call (premise check): the JSON answer of the dispatcher's contract
    print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "session_id": "stub", "total_cost_usd": 0.01,
                      "usage": {{"input_tokens": 3, "output_tokens": 4}},
                      "result": json.dumps({{"verdict": "holds", "evidence": "", "why": "reproducible", "mode": "single"}})}}))
    sys.exit(0)
now = time.time()
print(json.dumps({{"type": "rate_limit_event", "rate_limit_info": {{"unifiedWindows": {{
    "five_hour": {{"utilization": 0.1, "resetsAt": now + 3 * 3600}}, "seven_day": {{"utilization": 0.1, "resetsAt": now + 3 * 86400}}}}}}}}), flush=True)
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": "ok", "session_id": "stub",
                  "total_cost_usd": 0.01, "usage": {{"input_tokens": 3, "output_tokens": 4}}}}), flush=True)
'''


class Api(BaseHTTPRequestHandler):
    """The GitHub API of the fixture: only `GET /user` (the doctor's check of a token)."""

    def do_GET(self):
        ok = self.path == "/user" and self.headers.get("Authorization") == "Bearer fake-gh-token"
        body = json.dumps({"login": "fixture-bot"} if ok else {"message": "Bad credentials"}).encode()
        self.send_response(200 if ok else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def sh(*argv, cwd=None, env=None, check=True) -> subprocess.CompletedProcess:
    p = subprocess.run([str(a) for a in argv], cwd=cwd, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if check and p.returncode:
        raise SystemExit(f"FAIL: {' '.join(map(str, argv))} (exit {p.returncode})\n{p.stdout}{p.stderr}")
    return p


def inside(repo_root: Path) -> int:
    sys.path.insert(0, str(repo_root / "tests" / "cplat"))
    from dispatch_fake_gh import script as gh_script     # the stub `gh` of the dispatcher tests: it answers from a JSON file
    if sys.stdin.isatty() or sys.stdout.isatty():
        raise SystemExit("FAIL: the container has a terminal; the check needs none")
    home = Path(os.environ["HOME"])
    leftover = [p for p in home.rglob("*")]
    if leftover:
        raise SystemExit(f"FAIL: the home directory is not empty at the start: {leftover[:3]}")
    work = Path(tempfile.mkdtemp(prefix="check-"))
    state, bin_, origin, shop = work / "state", work / "bin", work / "origin.git", work / "shop-api"
    for d in (state, bin_):
        d.mkdir()
    log = work / "stub.log"
    log.touch()
    gh = bin_ / "gh"
    gh.write_text(gh_script().replace(f"#!{sys.executable}", f"#!{sys.executable}\nimport os, sys\n"
                  "if sys.argv[1:2] == ['auth']:\n    print('stub gh: asked for a login', file=sys.stderr)\n    sys.exit(97)\n", 1))
    claude = bin_ / "claude"
    claude.write_text(STUB_CLAUDE.format(py=sys.executable))
    for exe in (gh, claude):
        exe.chmod(0o755)
    gh_state = work / "gh.json"
    gh_state.write_text(json.dumps({
        "slug": SLUG, "issues": {"1": {"number": 1, "title": "a bug", "body": "it breaks", "state": "OPEN", "labels": ["triaged", "bug"],
                                       "assignees": [], "createdAt": "2026-11-01T08:00:00Z", "comments": []}},
        "prs": {}, "labels": [], "log": [], "events": [], "main": 0, "merge_delay": 0,
        "default_checks": [[{"name": "ci", "bucket": "pass"}]]}))
    gitcfg = work / "gitconfig"
    gitcfg.write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n[init]\n\tdefaultBranch = main\n")
    sh("git", "init", "-q", "--bare", "-b", "main", origin)
    shop.mkdir()
    env = {"PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "HOME": str(home), "XDG_STATE_HOME": str(state),
           "XDG_CONFIG_HOME": str(work / "config"), "GIT_CONFIG_GLOBAL": str(gitcfg), "GIT_CONFIG_NOSYSTEM": "1",
           "CLAUDE_CODE_OAUTH_TOKEN": "fake-oauth-token", "GH_TOKEN": "fake-gh-token", "FAKE_GH_STATE": str(gh_state),
           "STUB_LOG": str(log), "GIT_TERMINAL_PROMPT": "0", "LANG": "C.UTF-8"}
    url = f"https://github.com/{SLUG}.git"
    for args in (["init", "-q", "-b", "main"], ["remote", "add", "origin", url], ["config", f"url.{origin}.insteadOf", url]):
        sh("git", *args, cwd=shop, env=env)
    (shop / "README.md").write_text("shop-api\n")
    (shop / ".platform").mkdir()
    (shop / ".platform" / "dispatch.yml").write_text("slots: 1\nbudget:\n  mode: plan\n")
    (shop / ".claude").mkdir()
    (shop / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash(git status:*)"]}}))
    for args in (["add", "-A"], ["commit", "-qm", "init"], ["push", "-q", "-u", "origin", "main"], ["fetch", "-q", "origin"]):
        sh("git", *args, cwd=shop, env=env)

    server = HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env["GITHUB_API_URL"] = f"http://127.0.0.1:{server.server_port}"
    cplat = [sys.executable, str(repo_root / "scripts" / "cplat" / "cplat.py")]

    doctor = sh(*cplat, "platform", "doctor", "--unattended", "--repo", shop, cwd=shop, env=env, check=False)
    print(doctor.stdout + doctor.stderr)
    if doctor.returncode:
        raise SystemExit("FAIL: `cplat platform doctor --unattended` did not pass in a clean container")

    cycle = sh(*cplat, "dispatch", "start", "--once", "--repo", shop, cwd=shop, env=env, check=False)
    print(cycle.stdout + cycle.stderr)
    if cycle.returncode:
        raise SystemExit("FAIL: `cplat dispatch start --once` failed in a clean container")
    started = [ln for ln in cycle.stdout.splitlines() if ln.startswith("started ")]
    if len(started) != 1:
        raise SystemExit(f"FAIL: the cycle started {len(started)} units, expected one")

    deadline = time.monotonic() + 90      # the detached `cplat headless` of the unit reaches the stub `claude`
    calls: list[dict] = []
    while time.monotonic() < deadline and not any("--output-format" in c["argv"] for c in calls):
        time.sleep(0.5)
        calls = [json.loads(ln) for ln in log.read_text().splitlines() if ln]
    if not any("--output-format" in c["argv"] for c in calls):
        unit_logs = "\n".join(f"--- {p}\n{p.read_text()[-2000:]}" for p in state.rglob("*.log"))
        raise SystemExit(f"FAIL: the unit never ran `claude` headless\n{unit_logs}")
    gh_calls = [e["argv"] for e in json.loads(gh_state.read_text())["log"]]
    asked = [c for c in calls if any(a in ("/login", "login", "setup-token") for a in c["argv"]) or c["tty"]]
    asked += [a for a in gh_calls if a[:1] == ["auth"]]
    if asked:
        raise SystemExit(f"FAIL: something asked for a login or a terminal: {asked}")
    allowed = home / ".cache" / "sdlc-foundry"       # the headless run's session logs; any other file is a stored login or state
    stray = [p for p in home.rglob("*") if p.is_file() and allowed not in p.parents]
    if stray:
        raise SystemExit(f"FAIL: files appeared in the home directory (state belongs in XDG_STATE_HOME): {stray[:5]}")
    print("OK: doctor --unattended passed, dispatch start --once started one unit, the headless run reached the stub claude")
    return 0


def run(repo_root: Path) -> int:
    with tempfile.TemporaryDirectory() as ctx:
        Path(ctx, "Dockerfile").write_text(DOCKERFILE)
        sh("docker", "build", "-q", "-t", IMAGE, ctx)
    # /tmp:exec: Docker mounts a tmpfs noexec, and the stub gh and claude run from there
    # no -t (no TTY), no -i (no stdin), no mounted login: the checkout is read-only, home and state are the container's own
    argv = ["docker", "run", "--rm", "--read-only", "--tmpfs", "/tmp:exec", "--tmpfs", "/home/clean:uid=1000,gid=1000",
            "-v", f"{repo_root}:/platform:ro", "-w", "/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "TMPDIR=/tmp", IMAGE,
            "python", "/platform/scripts/headless-container-check.py", "inside", "--root", "/platform"]
    return subprocess.run(argv, stdin=subprocess.DEVNULL).returncode


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=("run", "inside"))
    ap.add_argument("--root", default=str(REPO))
    ns = ap.parse_args()
    return run(Path(ns.root)) if ns.mode == "run" else inside(Path(ns.root))


if __name__ == "__main__":
    sys.exit(main())
