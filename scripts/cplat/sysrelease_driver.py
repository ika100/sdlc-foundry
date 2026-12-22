"""The release driver of `cplat system release` (spec 237, design.md "The release driver"): `cplat system release --loop`.

One thread per component of the state. Each runs target, gates, wait-commit, tag, wait-tag, follow-up and issues as `cplat`, `git` and
`gh` subprocesses whose cwd is that component's clone (or a worktree under it), and stops at the first step that does not go on. A stop
of one component never stops another. The progress file `<git dir>/cplat-system-release-driver.json` is written only here, atomically,
under one lock. The follow-up step opens the PR and starts its detached merge waiter, without waiting for its checks. `run_cmd(component, cwd, argv)` is the single seam; it is looked up on the module at call time.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

import appship_driver
import core
import detached
import sysrelease
import sysrelease_followup
import sysrelease_waiter

RETRIES = 3          # calls of a step that answers exit 2 (a timeout)
MAX_LINES = 200


@dataclass
class Step:
    code: int
    out: str = ""
    err: str = ""


def run_cmd(component: object, cwd: Path | str, argv: list[str]) -> Step:
    """The seam: one captured subprocess in `cwd`, in an environment without the session variables."""
    env = {k: v for k, v in os.environ.items() if k not in appship_driver.SCRUBBED}
    if argv[:3] == ["gh", "pr", "create"]:      # tried again after a 5xx or a network error (journey 50)
        try:
            p = core.run(argv, cwd=cwd, check=False, env=env)
        except core.PlatformError as e:
            return Step(127, "", str(e))
        return Step(p.returncode, p.stdout, p.stderr)
    try:
        p = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL)
    except OSError as e:
        return Step(127, "", str(e))
    return Step(p.returncode, p.stdout, p.stderr)


def _lines(*texts: str) -> list[str]:
    return [ln.strip() for t in texts for ln in t.splitlines() if ln.strip()][:MAX_LINES]


def _first(step: Step) -> str:
    lines = _lines(step.out, step.err)
    return lines[0] if lines else f"exit {step.code}"


def _last(step: Step) -> str:
    lines = _lines(step.err, step.out)
    return lines[-1] if lines else f"exit {step.code}"


def _json(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def tag_job(green: str) -> str | None:
    """The id of the release job a `GREEN:` line of the tag wait names in its parentheses (`... (release-image (re-tag ...): success)`
    -> `release-image`); None without one. The job's display name has parentheses of its own, so the id is cut before them (#1384)."""
    m = re.search(r"\(\s*([A-Za-z0-9_.-]+)", green)
    return m.group(1) if m else None


class Stop(Exception):
    def __init__(self, step: str, reason: str, lines: list[str]):
        super().__init__(reason)
        self.step, self.reason, self.lines = step, reason, lines


class Driver:
    def __init__(self, gitops: Path, state: dict):
        self.gitops = gitops
        self.state = state
        self.lock = threading.Lock()
        drv = state.get("driver") or {}
        self.prog: dict = {"system": state.get("system"), "pid": os.getpid(), "sid": os.getsid(0), "log": drv.get("log"),
                           "started": sysrelease.now_iso(), "components": {}, "end": None}
        for e in state["components"]:
            self.prog["components"][e["name"]] = {"state": "running", "clone": e["clone"], "steps": [],
                                                  "result": {"version": e["version"], "commit": e["commit"], "tag_job": None,
                                                             "follow_up": None, "follow_up_pid": None,
                                                             "follow_up_log": None, "issues": []},
                                                  "stopped": None}

    def write(self) -> None:
        f = sysrelease.progress_path(self.gitops)
        tmp = f.with_name(f.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(self.prog, indent=2) + "\n")
        os.replace(tmp, f)

    def update(self, fn) -> None:
        with self.lock:
            fn()
            self.write()


class Release:
    """The steps of one component."""

    def __init__(self, drv: Driver, entry: dict):
        self.drv, self.e = drv, entry
        self.name, self.clone = entry["name"], Path(entry["clone"])
        self.rec = drv.prog["components"][self.name]
        self.commit, self.version = entry["commit"], entry["version"]
        self.accepted: str | None = None

    # ---- commands ----

    def begin(self, name: str, cwd: Path) -> dict:
        step = {"step": name, "cmds": [], "cwd": str(cwd), "at": sysrelease.now_iso(), "code": None, "lines": [], "ended": None}
        self.drv.update(lambda: self.rec["steps"].append(step))
        return step

    def run(self, step: dict, logical: list[str], cwd: Path) -> Step:
        """Runs one command of `step` (`cplat ...` gets the launcher prefix) and logs it; a cwd outside the clone raises."""
        cwd = Path(cwd)
        if cwd != self.clone and self.clone not in cwd.parents:
            raise RuntimeError(f"refusing to run {logical[0]} for {self.name} outside its clone: {cwd}")
        argv = [*detached.cplat_cmd(), *logical[1:]] if logical[0] == "cplat" else list(logical)
        print(f"=== {sysrelease.now_iso()[11:]} {self.name} {step['step']}: {' '.join(logical)}", flush=True)
        res = run_cmd(self.name, cwd, argv)
        print(f"{res.out}{res.err}=== exit {res.code}", flush=True)

        def note() -> None:
            step["cmds"].append(list(logical))
            step["lines"] = [*step["lines"], *_lines(res.out, res.err)][:MAX_LINES]
            if step["code"] in (None, 0):
                step["code"] = res.code
        self.drv.update(note)
        return res

    def end(self, step: dict) -> None:
        def note() -> None:
            step["ended"] = sysrelease.now_iso()
            if step["code"] is None:
                step["code"] = 0
        self.drv.update(note)

    def call(self, name: str, logical: list[str], retry: bool = False) -> tuple[Step, dict]:
        """One step by name: up to RETRIES calls while it answers exit 2 (when `retry`); every call is a record of its own."""
        for n in range(RETRIES if retry else 1):
            step = self.begin(name, self.clone)
            res = self.run(step, logical, self.clone)
            self.end(step)
            if res.code != 2:
                break
        return res, step

    def stop(self, name: str, reason: str, step: dict | None = None, lines: list[str] | None = None) -> Stop:
        return Stop(name, reason, lines if lines is not None else list((step or {}).get("lines") or []))

    # ---- the steps ----

    def release(self) -> None:
        c, v, clone = self.commit, self.version, str(self.clone)
        res, st = self.call("target", ["cplat", "component", "release", "target", "--json", "--repo", clone])
        t = _json(res.out)
        if res.code != 0 or not t.get("ok", res.code == 0):
            raise self.stop("target", f"target refused: {t.get('reason') or _first(res)}", st)
        if t.get("commit") != c or t.get("version") != v:
            raise self.stop("target", f"target changed to {t.get('version')} on {t.get('commit')}; run cplat system release again", st)

        res, st = self.call("gates", ["cplat", "component", "release", "gates", "--commit", c, "--repo", clone], retry=True)
        if res.code != 0:
            raise self.stop("gates", f"gates need agents: run /component:release in {clone}", st)

        res, st = self.call("wait-commit", ["cplat", "component", "release", "wait", "--commit", c, "--repo", clone], retry=True)
        self.check_wait("wait-commit", res, st)
        self.accepted = next((ln for ln in _lines(res.out) if ln.startswith("ACCEPTED:")), None)

        step = self.begin("tag", self.clone)
        for argv in (["git", "tag", "-a", v, c, "-m", f"Release {v}"], ["git", "push", "origin", v]):
            res = self.run(step, argv, self.clone)
            if res.code != 0:
                self.end(step)
                raise self.stop("tag", f"tag failed: {_last(res)}", step)
        self.end(step)

        res, st = self.call("wait-tag", ["cplat", "component", "release", "wait", "--tag", v, "--repo", clone], retry=True)
        self.check_wait("wait-tag", res, st)
        green = next((ln for ln in _lines(res.out) if ln.startswith("GREEN:")), "")
        if job := tag_job(green):
            self.drv.update(lambda: self.rec["result"].update(tag_job=job))

        self.follow_up()

        logical = ["cplat", "component", "release", "issues", "--version", v]
        if self.e.get("previous"):
            logical += ["--previous", self.e["previous"]]
        res, st = self.call("issues", [*logical, "--repo", clone, "--json"])
        if res.code != 0:
            raise self.stop("issues", f"issues: {_first(res)}", st)
        got = _json(res.out)
        self.drv.update(lambda: self.rec["result"].update(issues=list(got.get("closed") or got.get("issues") or [])))

    def check_wait(self, name: str, res: Step, st: dict) -> None:
        if res.code == 0:
            return
        if res.code == 2:
            raise self.stop(name, f"{_first(res)} (cause environment)", st)
        raise self.stop(name, _first(res), st)

    def follow_up(self) -> None:
        step = self.begin("follow-up", self.clone)

        def run(argv: list[str], cwd: Path) -> Step:
            return self.run(step, argv, cwd)

        url, err = sysrelease_followup.write(run, self.e, self.accepted)
        if err or not url:
            self.end(step)
            raise self.stop("follow-up", f"follow-up PR {url or 'not opened'}: {err}", step)
        wt = sysrelease_followup.worktree(self.e)
        try:
            rec = sysrelease_waiter.start(self.drv.gitops, self.e, url, wt)
        except OSError as e:
            run(["git", "worktree", "remove", "--force", str(wt)], self.clone)
            self.end(step)
            raise self.stop("follow-up", f"follow-up PR {url}: cannot start its merge waiter: {e}", step) from e
        waiter = ["cplat", "pr", "wait", url, "--merge", "-R", self.e["repo"]]
        self.drv.update(lambda: step["cmds"].append(waiter))
        self.end(step)
        self.drv.update(lambda: self.rec["result"].update(follow_up=url, follow_up_pid=rec["pid"], follow_up_log=rec["log"]))


def release_one(drv: Driver, entry: dict) -> None:
    rel = Release(drv, entry)
    try:
        rel.release()
    except Stop as s:
        drv.update(lambda: rel.rec.update(state="stopped", stopped={"step": s.step, "reason": s.reason, "lines": s.lines}))
        return
    except Exception as e:  # a failure of one component never stops the others
        last = (rel.rec["steps"] or [{"step": "target"}])[-1]["step"]
        drv.update(lambda: rel.rec.update(state="stopped", stopped={"step": last, "reason": f"{type(e).__name__}: {e}", "lines": []}))
        return
    drv.update(lambda: rel.rec.update(state="released"))


def loop(gitops: Path) -> int:
    gitops = Path(gitops)
    state = sysrelease.load_state(gitops)
    if not state or not state.get("components"):
        print("no release state recorded here; start one with cplat system release")
        return 1
    drv = Driver(gitops, state)
    drv.update(lambda: None)
    threads = [threading.Thread(target=release_one, args=(drv, e), name=e["name"]) for e in state["components"]]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    drv.update(lambda: drv.prog.update(end={"kind": "done", "at": sysrelease.now_iso()}))
    return 0
