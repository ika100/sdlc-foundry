"""Spec 237: shared seams of the acceptance tests (not a test module).

The release modules (`sysrelease`, `sysrelease_driver`, `sysrelease_wait`) do not exist yet, so a test imports them through `mod(...)`
inside its body: a missing module fails that test with a message that names it. Nothing starts a process or reaches the network:
`World` builds a gitops-app repo and component clones with real local git, and `Fake` replaces the driver's single seam
`run_cmd(component, cwd, argv)`.

Assumptions beyond the Contract that the coders must meet (the tests read them from here):
- The driver entry point is `sysrelease_driver.loop(gitops) -> int` (the plan's t2 names it; the Contract only names `--loop`).
- Every command of the driver, including the follow-up's git, gh and `cplat pr wait` commands, goes through `sysrelease_driver.run_cmd`,
  looked up on the module at call time (`sysrelease_driver.run_cmd(...)`, never a reference bound at import), so that the tests' seam sees it.
- `component` passed to `run_cmd` is the component's name (a dict with `name` or an object with `.name` is accepted too).
"""
from __future__ import annotations

import datetime as dt
import importlib
import json
import subprocess
import threading
from pathlib import Path

import pytest

SYSTEM_YAML = """system: shop
owner: acme
environments:
  dev: {host: '{component}.dev.example.test'}
  staging: {}
  prod: {}
components:
  shop-api: {type: service, lang: python, repo: acme/shop-api, expose: true}
  shop-worker: {type: service, lang: python, repo: acme/shop-worker}
"""
COMMIT = {"shop-api": "a" * 40, "shop-worker": "b" * 40, "shop-web": "c" * 40}
STATE = "cplat-system-release.json"
PROGRESS = "cplat-system-release-driver.json"
DRIVER_PID = 4242


def mod(name: str):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as e:
        if e.name != name:
            raise
        pytest.fail(f"scripts/cplat/{name}.py does not exist yet (spec 237: plan tasks t1 to t3)")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class World:
    """A gitops-app repo with its system.yaml and one real git clone per component, next to each other."""

    def __init__(self, root: Path, names=("shop-api", "shop-worker"), shape="gitops-app"):
        self.root = root
        self.gitops = root / "shop-gitops"
        self.gitops.mkdir()
        git(self.gitops, "init", "-q", "-b", "main")
        (self.gitops / ".copier-answers.yml").write_text(
            f"_src_path: gh:ika100/sdlc-foundry/templates/{shape}\nproject_name: shop-gitops\n")
        (self.gitops / "applications" / "shop").mkdir(parents=True)
        (self.gitops / "applications" / "shop" / "system.yaml").write_text(SYSTEM_YAML)
        git(self.gitops, "add", "-A")
        git(self.gitops, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qm", "init")
        git(self.gitops, "remote", "add", "origin", "https://github.com/acme/shop-gitops.git")
        self.clones = {n: self.make_clone(n) for n in names}

    def make_clone(self, name: str) -> Path:
        c = self.root / name
        c.mkdir()
        git(c, "init", "-q", "-b", "main")
        (c / ".copier-answers.yml").write_text(f"_src_path: gh:ika100/sdlc-foundry/templates/service-python\nproject_name: {name}\n")
        git(c, "add", "-A")
        git(c, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qm", "init")
        git(c, "remote", "add", "origin", f"https://github.com/acme/{name}.git")
        return c

    def git_dir(self) -> Path:
        return self.gitops / ".git"

    def entry(self, name: str, **over) -> dict:
        e = {"name": name, "repo": f"acme/{name}", "clone": str(self.clones[name]), "commit": COMMIT[name], "version": "v0.4.0",
             "previous": "v0.3.1", "shape": "service-python", "subjects": ["feat: a thing", "fix: another thing"], "version_file": None}
        e.update(over)
        return e

    def write_state(self, components, skipped=(), driver=True) -> dict:
        st = {"system": "shop", "started": now(),
              "driver": {"pid": DRIVER_PID, "log": "/logs/driver.log", "started": now()} if driver else None,
              "components": list(components), "skipped": list(skipped)}
        (self.git_dir() / STATE).write_text(json.dumps(st))
        return st

    def write_progress(self, components: dict, end=None) -> dict:
        body = {"system": "shop", "pid": DRIVER_PID + 1, "sid": DRIVER_PID, "log": "/logs/driver.log", "started": now(),
                "components": components, "end": end}
        (self.git_dir() / PROGRESS).write_text(json.dumps(body))
        return body

    def progress(self) -> dict:
        return json.loads((self.git_dir() / PROGRESS).read_text())

    def state(self) -> dict:
        return json.loads((self.git_dir() / STATE).read_text())


def step(name, code=0, lines=(), cwd="/x"):
    return {"step": name, "cmds": [["cplat", "component", "release", name]], "cwd": cwd, "at": now(), "code": code,
            "lines": list(lines), "ended": now() if code is not None else None}


def norm(argv) -> tuple[str, ...]:
    """The logical form of a command: `cplat ...` for any cplat launcher prefix, git/gh/devbox as they are."""
    argv = [str(a) for a in argv]
    if argv and argv[0] in ("git", "gh", "devbox"):
        return tuple(argv)
    for i, a in enumerate(argv):
        if a in ("component", "pr", "system"):
            return ("cplat", *argv[i:])
    return tuple(argv)


def kind(argv) -> str:
    """The named step of AC-237.5 (or a follow-up command) that a command belongs to."""
    n = norm(argv)
    if n[:3] == ("cplat", "component", "release"):
        sub = n[3]
        if sub == "wait":
            return "wait-commit" if "--commit" in n else "wait-tag"
        return {"target": "target", "gates": "gates", "issues": "issues"}.get(sub, f"release-{sub}")
    if n[:2] == ("git", "tag"):
        return "tag"
    if n[:3] == ("git", "push", "origin") and len(n) == 4 and n[3].startswith("v"):
        return "tag-push"
    if n[:2] == ("cplat", "pr"):
        return "followup-merge"
    if n[:1] == ("git",) or n[:1] == ("gh",) or n[:1] == ("devbox",):
        return "followup"
    return "other"


class Fake:
    """`run_cmd(component, cwd, argv)` of the driver: every call is recorded, and a command is answered from the component's own world.

    A command whose cwd is not the component's clone, or a path under that clone's git dir, answers like a repo that does not know the
    commit (exit 1), and is recorded in `misplaced`; a commit that belongs to another component is looked up the same way."""

    def __init__(self, world: World, d, monkeypatch):
        self.w = world
        self.calls: list[tuple[str, str, tuple[str, ...]]] = []
        self.misplaced: list[tuple[str, str, tuple[str, ...]]] = []
        self.override: dict[tuple[str, str], list] = {}
        self.lock = threading.Lock()
        self.d = d
        self.spawned: list[tuple[list[str], Path, Path]] = []
        self.waiter_alive = False
        self.waiter_state: str | None = "open"
        monkeypatch.setattr(d, "run_cmd", self.run_cmd)
        monkeypatch.setattr("time.sleep", lambda s: None)
        # the merge waiter (spec 252): nothing starts a process or calls `gh`; a seam a test already replaced stays as it is
        monkeypatch.setenv("XDG_STATE_HOME", str(world.root / "state"))
        monkeypatch.setenv("XDG_CACHE_HOME", str(world.root / "cache"))
        sw = importlib.import_module("sysrelease_waiter")
        for seam, fake in (("spawn", self.spawn_waiter), ("alive", lambda pid: self.waiter_alive),
                           ("pr_state", lambda url: self.waiter_state)):
            if getattr(getattr(sw, seam), "__module__", "") == "sysrelease_waiter":
                monkeypatch.setattr(sw, seam, fake)

    def spawn_waiter(self, argv, cwd, log) -> int:
        with self.lock:
            self.spawned.append((list(argv), Path(cwd), Path(log)))
        return 7001

    def answer(self, name: str, step_kind: str, *results):
        """The next calls of `step_kind` of this component answer with `results` ((code, out, err) tuples); then the default."""
        self.override.setdefault((name, step_kind), []).extend(results)

    def run_cmd(self, component, cwd, argv):
        name = component if isinstance(component, str) else (component.get("name") if isinstance(component, dict) else component.name)
        argv = [str(a) for a in argv]
        k = kind(argv)
        clone = str(self.w.clones[name])
        place = str(cwd)
        with self.lock:
            self.calls.append((name, place, norm(argv)))
        inside = place == clone or place.startswith(clone + "/")
        foreign_commit = any(COMMIT[o] in " ".join(argv) for o in COMMIT if o != name)
        if not inside or foreign_commit:
            with self.lock:
                self.misplaced.append((name, place, norm(argv)))
            return self.d.Step(code=1, out="NO COMMIT: not found in this repo\n", err="")
        queue = self.override.get((name, k))
        if queue:
            code, out, *err = queue.pop(0)
            return self.d.Step(code=code, out=out, err=err[0] if err else "")
        return self.d.Step(code=0, out=self.default(name, k, argv), err="")

    def default(self, name, k, argv) -> str:
        n = norm(argv)
        if k == "target":
            return json.dumps({"ok": True, "commit": COMMIT[name], "version": "v0.4.0", "previous": "v0.3.1", "source": "main",
                               "subjects": ["feat: a thing", "fix: another thing"], "version_file": None, "shape": "service-python",
                               "main": COMMIT[name], "after": [], "staging": None, "why": "main"})
        if k == "wait-commit":
            return f"GREEN: ci passed on {COMMIT[name][:7]}\n"
        if k == "wait-tag":
            return ("GREEN: v0.4.0's ci run 7 passed (release-image (re-tag the image main already built and tested): success); the 0.4.0 "
                    "image (or package) is published, so the release is ready for prod promotion\n")
        if k == "issues":
            return json.dumps({"closed": ["#42"], "issues": ["#42"]})
        if n[:3] == ("gh", "pr", "create"):
            return f"https://github.com/acme/{name}/pull/9\n"
        if n[:3] == ("git", "worktree", "add"):
            Path(n[-2]).mkdir(parents=True, exist_ok=True)
        return ""

    def names(self, name: str) -> list[str]:
        """The kinds of the commands one component ran, in order."""
        return [kind(a) for c, _, a in self.calls if c == name]


def wait_clock(monkeypatch):
    class Clock:
        def __init__(self):
            self.t, self.slept, self.script = 5000.0, 0.0, []

        def sleep(self, s):
            self.t += s
            self.slept += s
            if self.script:
                self.script.pop(0)()

    c = Clock()
    monkeypatch.setattr("waits.now", lambda: c.t)
    monkeypatch.setattr("waits.sleep", c.sleep)
    return c
