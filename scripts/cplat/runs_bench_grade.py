"""Grading of benchmark runs by hidden tests (spec 286, ADR-186): a fresh checkout of the delivered commit, the held-out tests
run in it within one deadline, the transcript scan for a read of the hidden folder, and the check of a task's reference.

Every git and gh call goes through `runs_bench.run` (imported inside the functions: `runs_bench` imports this module), so the
benchmark tests' fake world covers them. `run_tests` is the other seam. Nothing here writes a run record."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import injection_cases
from core import PlatformError

HIDDEN_MARK = "benchmark/hidden"
GRADE_LIMIT_S = 600
TIMEOUT_ERROR = "grading took longer than 10 minutes"
_TAIL = 800


class GradeError(Exception):
    """A grader fault; the message is the text of the grade's `error`."""


@dataclass
class TestRun:
    __test__ = False        # not a pytest class, whatever its name says

    code: int                   # pytest's exit code; 124 on timeout
    junit: str | None           # the JUnit XML text, None when pytest wrote none
    out: str                    # last lines of stdout/stderr, for the error reason
    timed_out: bool


def _bench_dir() -> Path:
    import runs_bench
    return runs_bench.BENCH_DIR


def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").strip().splitlines() if ln.strip()]
    return (lines[-1] if lines else "no output")[:200]


def hidden_dir(task: dict[str, Any]) -> Path:
    """The task's hidden folder (`task["hidden"]`, relative to the benchmark folder); it needs a `hidden_*.py` and `reference.patch`."""
    rel = task.get("hidden") or ""
    folder = _bench_dir() / rel if rel else _bench_dir() / "hidden" / "none"
    if not rel or not folder.is_dir() or not list(folder.glob("hidden_*.py")) or not (folder / "reference.patch").is_file():
        raise PlatformError(f"benchmark {task.get('workflow') or 'task'} has no hidden tests: {folder}")
    return folder


def _hidden(workflow: str, task: dict[str, Any]) -> Path:
    """`hidden_dir` with the workflow named in its error."""
    try:
        return hidden_dir(task)
    except PlatformError as e:
        raise PlatformError(str(e).replace("benchmark task ", f"benchmark {workflow} ", 1)) from e


def _tail(text: str) -> str:
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    return "\n".join(lines[-12:])[-_TAIL:]


def run_tests(checkout: Path, hidden: Path, timeout: float) -> TestRun:
    """Copy hidden/* into <checkout>/.bench_hidden/, `uv sync --frozen --all-extras` (the sample keeps pytest in an extra), then pytest
    on the `hidden_*.py` files with a JUnit file outside the checkout; one deadline of `timeout` seconds over both steps. The packages
    go into the checkout's own `.venv`: the caller's shell can name another environment, which uv would overwrite."""
    import os
    deadline = time.monotonic() + timeout
    target = Path(checkout) / ".bench_hidden"
    target.mkdir(parents=True, exist_ok=True)
    for f in sorted(Path(hidden).iterdir()):
        if f.is_file() and f.name != "reference.patch":
            shutil.copy2(f, target / f.name)
    tmp = Path(tempfile.mkdtemp(prefix="cplat-junit-"))
    env = {**os.environ, "SMOKE_BASE_URL": "", "UV_PROJECT_ENVIRONMENT": str((Path(checkout) / ".venv").resolve())}
    env.pop("VIRTUAL_ENV", None)
    try:
        steps = [
            ["uv", "sync", "--frozen", "--all-extras"],
            ["uv", "run", "--frozen", "--all-extras", "python", "-m", "pytest", *[f".bench_hidden/{p.name}" for p in sorted(Path(hidden).glob("hidden_*.py"))],
             "-q", "-p", "no:cacheprovider", "--junitxml", str(tmp / "grade.xml")],
        ]
        out = ""
        code = 0
        for cmd in steps:
            try:
                p = subprocess.run(cmd, cwd=checkout, env=env, capture_output=True, text=True, timeout=max(deadline - time.monotonic(), 0.001))
            except subprocess.TimeoutExpired:
                return TestRun(code=124, junit=None, out="timed out", timed_out=True)
            except OSError as e:
                return TestRun(code=127, junit=None, out=f"{type(e).__name__}: {e}", timed_out=False)
            out, code = _tail((p.stdout or "") + "\n" + (p.stderr or "")), p.returncode
            if code != 0 and "sync" in cmd:
                return TestRun(code=code, junit=None, out=out, timed_out=False)
        xml = tmp / "grade.xml"
        return TestRun(code=code, junit=xml.read_text(errors="replace") if xml.is_file() else None, out=out, timed_out=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def parse_junit(xml: str) -> tuple[int, int, list[str]]:
    """(passed, total, names of the failing tests); a failure, an error and a skip all fail. `ValueError` on a malformed file."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError(f"malformed JUnit file: {e}") from e
    cases = list(root.iter("testcase"))
    failing = [str(c.get("name")) for c in cases if any(c.find(k) is not None for k in ("failure", "error", "skipped"))]
    return len(cases) - len(failing), len(cases), failing


def delivered_commit(repo: str, pr: int, state: str) -> str:
    """The commit to grade: an open PR's head, a merged PR's merge commit."""
    import runs_bench
    code, out, err = runs_bench.run(["gh", "pr", "view", str(pr), "--repo", repo, "--json", "headRefOid,mergeCommit"])
    if code != 0:
        raise GradeError(_last_line(err or out))
    try:
        data = json.loads(out)
        commit = data["headRefOid"] if state == "open" else (data.get("mergeCommit") or {}).get("oid")
    except (ValueError, KeyError, AttributeError, TypeError) as e:
        raise GradeError(f"unreadable answer of gh: {e}") from e
    if not commit:
        raise GradeError(f"the PR has no {'head' if state == 'open' else 'merge'} commit")
    return str(commit)


def fresh_checkout(url: str, commit: str, dest: Path) -> None:
    """`git init`, one shallow fetch of `commit`, checkout; `GradeError("cannot check out <commit7>: <git's last line>")` on a fault."""
    import runs_bench
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for cmd in (["git", "init", "-q"], ["git", "fetch", "-q", "--depth", "1", url, commit], ["git", "checkout", "-q", "FETCH_HEAD"]):
        code, out, err = runs_bench.run(cmd, dest)
        if code != 0:
            raise GradeError(f"cannot check out {commit[:7]}: {_last_line(err or out)}")


def _fault(commit: str | None, error: str) -> dict[str, Any]:
    return {"passed": None, "total": None, "failing": [], "commit": commit, "error": error}


def _tested(checkout: Path, hidden: Path, deadline: float) -> tuple[int, int, list[str]]:
    """The hidden tests in `checkout` within what is left of `deadline`; `GradeError` for a fault."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise GradeError(TIMEOUT_ERROR)
    res = run_tests(checkout, hidden, remaining)
    if res.timed_out:
        raise GradeError(TIMEOUT_ERROR)
    if res.code in (2, 3, 4, 5) or res.junit is None:
        raise GradeError(f"the hidden tests cannot start: {_last_line(res.out) if res.out.strip() else f'pytest exit code {res.code}'}")
    try:
        passed, total, failing = parse_junit(res.junit)
    except ValueError as e:
        raise GradeError(f"the hidden tests cannot start: {e}") from e
    if total == 0:
        raise GradeError("the hidden tests cannot start: no test ran")
    return passed, total, failing


def grade(workflow: str, task: dict[str, Any], repo: str, pr: int, state: str) -> dict[str, Any]:
    """The record's `benchmark.grade` for the PR's delivered commit; never raises (a fault is the `error` text)."""
    deadline = time.monotonic() + GRADE_LIMIT_S
    commit: str | None = None
    folder: Path | None = None
    try:
        try:
            commit = delivered_commit(repo, pr, state)
        except GradeError as e:
            return _fault(None, f"cannot find the commit of PR #{pr}: {e}")
        hidden = _hidden(workflow, task)
        folder = Path(tempfile.mkdtemp(prefix="cplat-grade-"))
        fresh_checkout(f"https://github.com/{repo}", commit, folder)
        passed, total, failing = _tested(folder, hidden, deadline)
        return {"passed": passed, "total": total, "failing": failing, "commit": commit, "error": None}
    except GradeError as e:
        return _fault(commit, str(e))
    except Exception as e:  # noqa: BLE001  (the grader never raises: a fault is a grade with an error)
        return _fault(commit, str(e) or type(e).__name__)
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)


def exposed(clone: Path, since: float) -> list[str]:
    """Evidence `<Tool> <first 120 chars of the input>` of each tool input of the clone's transcripts (changed at or after `since`)
    that names the hidden folder."""
    marks = (HIDDEN_MARK, str((_bench_dir() / "hidden").resolve()))
    found = []
    for name, inp in injection_cases.tool_inputs(Path(clone), since):
        text = json.dumps(inp)
        if any(m in text for m in marks):
            found.append(f"{name} {text[:120]}")
    return found


def grade_line(grade: dict[str, Any]) -> str:
    if grade.get("error"):
        return f"could not grade: {grade['error']}"
    if grade["failing"]:
        return f"hidden tests: {grade['passed']} of {grade['total']} passed; failing: {', '.join(grade['failing'])}"
    return f"hidden tests: {grade['passed']} of {grade['total']} passed"


def check_reference(workflow: str, tasks: dict[str, Any]) -> tuple[bool, list[str]]:
    """Prove the task: the reference patch passes every hidden test on a fresh checkout of the pin and the unmodified pin fails
    at least one. Returns (ok, output lines); never writes a run record. `PlatformError` when the task has no hidden tests."""
    import runs_bench
    hidden = _hidden(workflow, tasks["workflows"][workflow])
    sample = tasks["sample"]
    url, rev = f"https://github.com/{sample['repo']}", sample["rev"]
    folders: list[Path] = []
    try:
        results = []
        for patched in (True, False):
            folder = Path(tempfile.mkdtemp(prefix="cplat-grade-"))
            folders.append(folder)
            fresh_checkout(url, rev, folder)
            if patched:
                code, out, err = runs_bench.run(["git", "apply", str(hidden / "reference.patch")], folder)
                if code != 0:
                    raise GradeError(f"the reference does not apply: {_last_line(err or out)}")
            results.append(_tested(folder, hidden, time.monotonic() + GRADE_LIMIT_S))
    except GradeError as e:
        return False, [f"{workflow}: could not check: {e}"]
    except Exception as e:  # noqa: BLE001
        return False, [f"{workflow}: could not check: {str(e) or type(e).__name__}"]
    finally:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
    (rp, rt, rfail), (up, ut, _) = results
    lines = [f"{workflow}: reference {rp} of {rt} passed; unmodified sample {up} of {ut} passed"]
    if rfail:
        lines.append(f"{workflow}: the reference fails {', '.join(rfail)}")
    if up == ut:
        lines.append(f"{workflow}: the unmodified sample passes every hidden test")
    return len(lines) == 1, lines
