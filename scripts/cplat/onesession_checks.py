"""The checks of the one-session path (spec 292, AC-292.4): `cplat`, not the building session, runs them on one commit.

Each check is `devbox run <recipe>` with its output in a log as `cplat quiet` writes it; the result is recorded in the
one-session state under the commit, and a check that already has a result for that commit is not run again.
"""
from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import core
import failsum
import onesession_state as state
import quiet
import shapecmd
import spec as specmod

CHECKS = {
    "service-python": ("lint", "typecheck", "test", "security", "image-build", "trace"),
    "library-python": ("lint", "typecheck", "test", "security", "trace"),
    "platform": ("ci", "trace"),
}
PATCH_HINT = "; try `cplat deps patch` first"


class TreeChanged(core.PlatformError):
    """HEAD or the working tree changed while a check ran: the run is discarded."""

    def __init__(self) -> None:
        super().__init__("changed during the checks: submit again")


@dataclass
class CheckResult:
    name: str
    result: str          # "green" | "red"
    summary: str
    log: str

    def as_dict(self) -> dict:
        return asdict(self)


def _run_recipe(repo: Path, recipe: str, log: Path) -> int:
    """Run `devbox run <recipe>` with its output in `log`; the exit code."""
    with log.open("wb") as fh:
        return subprocess.run(["devbox", "run", recipe], cwd=repo, stdout=fh, stderr=subprocess.STDOUT,
                              env=core.repo_env()).returncode


RUNNER: Callable[[Path, str, Path], int] = _run_recipe     # tests replace it: no real devbox in unit tests


def check_names(repo: Path, sp: specmod.Spec) -> tuple[str, ...]:
    shape = specmod.spec_shape(sp, specmod.repo_shape(repo))
    if shape not in CHECKS:
        raise core.PlatformError(f"shape {shape} has no one-session checks")
    names = CHECKS[shape]
    if shape == "service-python":
        try:
            deployable = bool(shapecmd.route(repo)["deployable"])
        except core.PlatformError:
            deployable = True           # service-python is a deployable shape in the registry
        if not deployable:
            names = tuple(n for n in names if n != "image-build")
    return names


def _snapshot(repo: Path) -> tuple[str, str]:
    head = core.run(["git", "rev-parse", "HEAD"], cwd=repo, check=False).stdout.strip()
    dirty = core.run(["git", "status", "--porcelain"], cwd=repo, check=False).stdout
    return head, dirty


def _summary(repo: Path, recipe: str, rc: int, log: Path) -> str:
    """One line for a red check: the first entry of the failure summary, else the last non-empty log line."""
    text = log.read_text(errors="replace")
    title = f"FAILED (exit {rc}): devbox run {recipe}"
    try:
        s = failsum.summarize(text, title=title, check=recipe, command=f"devbox run {recipe}", exit_code=rc, log=log, root=repo)
        body = [ln.strip() for ln in s.render().splitlines()[1:] if ln.strip() and not ln.startswith("== check:")]
    except Exception:  # noqa: BLE001  (a summary is a courtesy; the log has everything)
        body = []
    tail = [ln.strip() for ln in text.splitlines() if ln.strip()]
    line = (body or tail[-1:] or [""])[0]
    return f"exit {rc}: {line}" if line else f"exit {rc}"


def _trace(repo: Path, sp: specmod.Spec) -> tuple[str, str, Path]:
    shape = specmod.spec_shape(sp, specmod.repo_shape(repo))
    traced = specmod.trace(repo, sp, specmod.repo_test_globs(repo, shape))
    untested = [ac for ac in sp.active_acs() if not traced.get(ac)]
    log = quiet._log_path(repo, "trace")
    if untested:
        summary = f"no test names {', '.join(untested)}"
        log.write_text(summary + "\n")
        return "red", summary, log
    summary = f"all {len(sp.active_acs())} criteria have a test"
    log.write_text(summary + "\n")
    return "green", summary, log


def _check(repo: Path, sp: specmod.Spec, name: str) -> CheckResult:
    if name == "trace":
        result, summary, log = _trace(repo, sp)
        return CheckResult(name, result, summary, str(log))
    log = quiet._log_path(repo, name)
    rc = RUNNER(repo, name, log)
    if rc == 0:
        lines = log.read_text(errors="replace").splitlines()
        return CheckResult(name, "green", f"{len(lines)} lines", str(log))
    summary = _summary(repo, name, rc, log)
    if name == "security":
        summary += PATCH_HINT
    return CheckResult(name, "red", summary, str(log))


def run(repo: Path, sp: specmod.Spec, sha: str) -> list[CheckResult]:
    """The checks of the repo's shape on commit `sha`, in order; every result is recorded, a recorded one is not run again.

    Raises TreeChanged when HEAD is not `sha`, or HEAD or the working tree change during a check."""
    results: list[CheckResult] = []
    for name in check_names(repo, sp):
        cached = state.cached_check(repo, sp.id, sha, name)
        if cached:
            results.append(CheckResult(name, cached["result"], cached.get("summary", ""), cached.get("log", "")))
            continue
        before = _snapshot(repo)
        if before[0] != sha:
            raise TreeChanged()
        res = _check(repo, sp, name)
        if _snapshot(repo) != before:
            raise TreeChanged()
        state.put_check(repo, sp.id, sha, name, {"result": res.result, "summary": res.summary, "log": res.log})
        results.append(res)
    return results
