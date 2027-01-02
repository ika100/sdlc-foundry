"""Spec 291: grade a PR head with a comparison task's hidden tests, and check a task's reference solution.

  grade(task, repo, pr_number, base_rev) -> dict   {passed, total, failing, failures, commit, error}
  check_reference(task, source, rev, label="")     (ok, line): the reference passes every test, the unmodified revision fails one
  exposed(transcript_paths, task) -> bool          a tool input names the hidden tests' or the reference's folder

`run(cmd, cwd, timeout)` is the seam for every git, gh and test call (tests replace it).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

TEST_TIMEOUT = 600
GIT_TIMEOUT = 300
OUTPUT_LIMIT = 2000
GRADED = "tests/_graded"


def run(cmd: list[str], cwd: Path | str | None = None, timeout: float | None = None) -> tuple[int, str, str]:   # tests replace this
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"
    except OSError as e:
        return 127, "", str(e)
    return p.returncode, p.stdout, p.stderr


def _timed_out(rc: int, err: str) -> bool:
    return rc == 124 and err.startswith("timeout")


def _clone_url(repo: str) -> str:
    return repo if repo.startswith(("/", ".", "file:", "git@")) or "://" in repo else f"https://github.com/{repo}.git"


def _copy_hidden(task, checkout: Path) -> Path:
    dest = checkout / GRADED
    if dest.exists():
        shutil.rmtree(dest)
    src = Path(task.hidden_tests)
    if src.is_dir():
        shutil.copytree(src, dest)
    else:
        dest.mkdir(parents=True)
        shutil.copy2(src, dest / src.name)
    return dest


def _command(task, junit: Path) -> list[str]:
    out: list[str] = []
    for a in task.test_command:
        out.append(a.replace("{junit}", str(junit)).replace("{tests}", GRADED))
    return out


def _parse_junit(path: Path) -> tuple[int, int, list[str], list[dict]]:
    root = ET.parse(path).getroot()
    total, failing, failures = 0, [], []
    for case in root.iter("testcase"):
        total += 1
        bad = case.find("failure")
        if bad is None:
            bad = case.find("error")
        if bad is None:
            continue
        name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
        text = (bad.get("message") or "") + ("\n" + bad.text if bad.text else "")
        failing.append(name)
        failures.append({"name": name, "output": text.strip()[:OUTPUT_LIMIT]})
    return total - len(failing), total, failing, failures


def _tests(task, checkout: Path, base_dir: Path | None) -> tuple[dict | None, str | None]:
    """Run the hidden tests in `checkout`; (result, error)."""
    _copy_hidden(task, checkout)
    junit = checkout / "_graded-junit.xml"
    cmd = _command(task, junit)
    if base_dir is not None:
        cmd = ["env", f"GRADE_BASE_DIR={base_dir}", *cmd]
    rc, _out, err = run(cmd, str(checkout), TEST_TIMEOUT)
    if _timed_out(rc, err):
        return None, f"tests exceeded {TEST_TIMEOUT} s"
    if not junit.is_file():
        return None, f"tests did not start: {(err or _out).strip()[-300:] or 'rc ' + str(rc)}"
    try:
        passed, total, failing, failures = _parse_junit(junit)
    except ET.ParseError as e:
        return None, f"unreadable test report: {e}"
    return {"passed": passed, "total": total, "failing": failing, "failures": failures}, None


def _git(args: list[str], cwd: Path) -> tuple[bool, str]:
    rc, out, err = run(["git", *args], str(cwd), GIT_TIMEOUT)
    return rc == 0, (out if rc == 0 else (err or out)).strip()


def _failed(error: str, commit: str | None = None) -> dict:
    return {"passed": 0, "total": 0, "failing": [], "failures": [], "commit": commit, "error": error}


def grade(task, repo: str, pr_number: int, base_rev: str) -> dict:
    """Hidden tests on a fresh clone of `repo` at the head of PR `pr_number`."""
    with tempfile.TemporaryDirectory(prefix="compare-grade-") as tmp:
        work = Path(tmp)
        checkout = work / "checkout"
        steps = [(["git", "clone", "--quiet", _clone_url(repo), str(checkout)], work)]
        for cmd, cwd in steps:
            rc, out, err = run(cmd, str(cwd), GIT_TIMEOUT)
            if rc != 0:
                return _failed(f"clone failed: {(err or out).strip()[-300:]}")
        ok, msg = _git(["fetch", "--quiet", "origin", f"pull/{pr_number}/head"], checkout)
        if not ok:
            return _failed(f"fetch of pull/{pr_number}/head failed: {msg[-300:]}")
        ok, msg = _git(["checkout", "--quiet", "--detach", "FETCH_HEAD"], checkout)
        if not ok:
            return _failed(f"checkout failed: {msg[-300:]}")
        _ok, commit = _git(["rev-parse", "HEAD"], checkout)
        base = work / "base"
        ok, msg = _git(["worktree", "add", "--quiet", "--detach", str(base), base_rev], checkout)
        if not ok:
            return _failed(f"worktree of {base_rev[:12]} failed: {msg[-300:]}", commit)
        result, error = _tests(task, checkout, base)
        if result is None:
            return _failed(error or "tests failed to run", commit)
        return {**result, "commit": commit, "error": None}


def _side(task, source: str, rev: str, work: Path, name: str, patch: Path | None) -> tuple[dict | None, str | None]:
    checkout = work / name
    rc, out, err = run(["git", "clone", "--quiet", _clone_url(source), str(checkout)], str(work), GIT_TIMEOUT)
    if rc != 0:
        return None, f"clone failed: {(err or out).strip()[-200:]}"
    ok, msg = _git(["checkout", "--quiet", "--detach", rev], checkout)
    if not ok:
        return None, f"checkout of {rev[:12]} failed: {msg[-200:]}"
    if patch is not None:
        ok, msg = _git(["apply", str(patch)], checkout)
        if not ok:
            return None, f"reference does not apply: {msg[-200:]}"
    base = work / f"{name}-base"
    ok, msg = _git(["worktree", "add", "--quiet", "--detach", str(base), rev], checkout)
    if not ok:
        return None, f"worktree failed: {msg[-200:]}"
    return _tests(task, checkout, base)


def check_reference(task, source: str | Path, rev: str, label: str = "") -> tuple[bool, str]:
    """The reference patch on a fresh checkout passes every test; the unmodified revision fails at least one."""
    name = f"{task.name}{' ' + label if label else ''}"
    with tempfile.TemporaryDirectory(prefix="compare-ref-") as tmp:
        work = Path(tmp)
        ref, ref_err = _side(task, str(source), rev, work, "reference", Path(task.reference).resolve())
        plain, plain_err = _side(task, str(source), rev, work, "plain", None)
    if ref is None or plain is None:
        reason = ref_err or plain_err
        return False, f"{name}: reference ? of ?; unmodified sample ? of ?: could not grade: {reason}"
    line = (f"{name}: reference {ref['passed']} of {ref['total']} passed; "
            f"unmodified sample {plain['passed']} of {plain['total']} passed")
    problems = []
    if ref["total"] == 0 or ref["passed"] != ref["total"]:
        problems.append("reference fails")
    if plain["total"] == 0 or plain["passed"] == plain["total"]:
        problems.append("unmodified sample passes every test")
    if problems:
        return False, f"{line}: {'; '.join(problems)}"
    return True, line


def _inputs(path: Path):
    """Every tool-use input of a transcript, as text."""
    try:
        text = Path(path).read_text()
    except OSError:
        return
    for raw in text.splitlines():
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        content = (rec.get("message") or {}).get("content") if isinstance(rec, dict) else None
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                yield json.dumps(part.get("input", {}))


def exposed(transcript_paths, task) -> bool:
    """A tool input names the folder of the hidden tests or the reference solution."""
    needles = set()
    for p in (Path(task.hidden_tests), Path(task.reference)):
        needles.add(str(p))
        posix = p.as_posix()
        needles.add(posix.split("benchmark/", 1)[-1] if "benchmark/" in posix else posix)
    for path in transcript_paths:
        for text in _inputs(Path(path)):
            if any(n in text for n in needles):
                return True
    return False
