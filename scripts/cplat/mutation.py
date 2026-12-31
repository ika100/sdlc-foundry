"""`cplat spec mutate <id>`: how many small faults in the changed code the spec's acceptance tests catch (spec 152).

  cplat spec mutate <id> [--base REF] [--max N] [--budget SECONDS] [--write | --start | --copy] [--json]

Report only, three shapes and their roots (SOURCES): service-python and library-python mutate `src/**/*.py`, platform
`scripts/cplat/**/*.py` (spec 267); test files are never mutated. Every changed line of that root since REF (default
origin/main) is a site for one mutation at a time (a comparison or boolean operator flipped, `not` dropped, a True/False or
number changed, a returned value replaced by None). For each mutant the tests that name the spec's criteria run once
(`devbox run test-fast -- <files> -x`); a failing run kills the mutant. The score and the surviving mutants are printed;
`--write` puts them under `## Mutation check (report only)` in the spec's verification.md. The exit code is 0 whatever
the score; only a broken setup (unknown spec, tests red before any mutation) exits 1, except under `--write`, where a red baseline
is written as `Setup error: <reason>.` and the exit code stays that of the secrets scan (spec 267). Files are always restored.

`--write` is the last step before verification.md is committed, so it then runs the repo's `secrets-scan` recipe with
verification.md included (`git add -N` when it is new): a credential-looking URL the reviewer wrote is found here, not at
the pre-push `ci`. A hit prints `FAILED: secrets-scan` with the fix and exits 1; the mutation score never does.

`--start` (#1429) runs the check beside the reviewer: it starts a detached `--copy` run and returns at once. `--copy`
mutates a temporary git worktree of HEAD instead of the working tree, so a reviewer reading the files never sees a mutant, and
saves its result in the git dir. `--write` then waits for that run (at most `budget` + `TIMEOUT` + `SETUP` s) and uses its
result when it was made for the same HEAD and base; otherwise (none, failed, or a fix round committed since) it runs in place.

The `--one-session` (specs 292 and 294) is another path, in `faultcheck`: no maximum of faults, 1,800 s per round, the tests that
import the mutated module first and the whole fast suite for a fault still alive (`run_suite`); today's path below is unchanged.

The whole check keeps to a wall-clock budget (default 90 s, `--budget`, #868): the baseline run and every mutant run count, a
run never outlasts what is left, and when the budget runs out the check stops and reports a partial score over the mutants it
tested ("5 of 20 mutants tested in 90 s (time budget)"). Mutants run one after another, not in parallel copies of the tree: a
copy needs its own devbox environment and venv (the devbox init hook runs `uv sync`), and suites backed by a shared service
(a local Postgres) would see each other's data, so parallel runs could kill or spare mutants by accident.
"""
from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import spec as specmod
from core import PlatformError, repo_env

SOURCES = {"service-python": "src", "library-python": "src", "platform": "scripts/cplat"}
SHAPES = tuple(SOURCES)
MAX_MUTANTS = 20
TIMEOUT = 120
BUDGET = 90                          # seconds of wall clock for the whole check (#868)
MIN_RUN = 5                          # do not start a run with less time than this left
SETUP = 120                          # seconds a `--copy` run may spend on its worktree and environment before the budget
WAIT_POLL = 2
ONE_SESSION_BUDGET = 1800            # `--one-session` (specs 292, 294): seconds per round; there is no maximum of faults
HEADING = "## Mutation check (report only)"
_SWAP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE, ast.LtE: ast.Gt,
         ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.In: ast.NotIn, ast.NotIn: ast.In}


@dataclass
class Mutant:
    file: str
    line: int
    what: str
    start: tuple[int, int]
    end: tuple[int, int]
    text: str
    killed: bool | None = None


class SetupError(PlatformError):
    """The tests are red before any mutation."""


def _is_test_file(name: str) -> bool:
    base = name.rsplit("/", 1)[-1]
    return base == "conftest.py" or (base.endswith(".py") and (base.startswith("test_") or base.endswith("_test.py")))


def changed_lines(root: Path, base: str, source: str = "src") -> dict[str, set[int]]:
    """`<source>/**/*.py` file (no test files) → the line numbers added or changed since base."""
    out = subprocess.run(["git", "diff", "-U0", f"{base}...HEAD", "--", source], cwd=root, text=True, capture_output=True,
                         check=False).stdout
    lines: dict[str, set[int]] = {}
    current = None
    for ln in out.splitlines():
        if ln.startswith("+++ "):
            path = ln[6:] if ln.startswith("+++ b/") else None
            current = path if path and path.endswith(".py") and not _is_test_file(path) else None
        elif current and (m := re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", ln)):
            start, count = int(m.group(1)), int(m.group(2) or 1)
            lines.setdefault(current, set()).update(range(start, start + count))
    return {f: ls for f, ls in lines.items() if ls}


def _mutations(node: ast.AST):
    """(description, mutated copy) for one node."""
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _SWAP:
        m = copy.deepcopy(node)
        m.ops = [_SWAP[type(node.ops[0])]()]
        yield f"{type(node.ops[0]).__name__} → {type(m.ops[0]).__name__}", m
    elif isinstance(node, ast.BoolOp):
        m = copy.deepcopy(node)
        m.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        yield f"{type(node.op).__name__.lower()} → {type(m.op).__name__.lower()}", m
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield "not dropped", copy.deepcopy(node.operand)
    elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
        yield f"{node.value} → {not node.value}", ast.Constant(not node.value)
    elif isinstance(node, ast.Constant) and type(node.value) is int:
        yield f"{node.value} → {node.value + 1}", ast.Constant(node.value + 1)
    elif isinstance(node, ast.Return) and node.value is not None and not (isinstance(node.value, ast.Constant) and node.value.value is None):
        yield "return value → None", ast.Return(value=ast.Constant(None))


def mutants(root: Path, lines: dict[str, set[int]], limit: int | None) -> list[Mutant]:
    found: list[Mutant] = []
    for rel in sorted(lines):
        try:
            tree = ast.parse((root / rel).read_text())
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if getattr(node, "lineno", None) not in lines[rel] or getattr(node, "end_lineno", None) is None:
                continue
            for what, m in _mutations(node):
                text = ast.unparse(m)
                found.append(Mutant(rel, node.lineno, what, (node.lineno, node.col_offset), (node.end_lineno, node.end_col_offset),
                                    text if not isinstance(node, ast.expr) or isinstance(m, ast.Constant) else f"({text})"))
    # spread over the files and lines: every k-th site when there are more than `limit`
    if limit is not None and len(found) > limit:
        step = len(found) / limit
        found = [found[int(i * step)] for i in range(limit)]
    return found


def _splice(source: str, start: tuple[int, int], end: tuple[int, int], text: str) -> str:
    lines = source.splitlines(keepends=True)
    offs = [0]
    for ln in lines:
        offs.append(offs[-1] + len(ln.encode()))
    raw = source.encode()
    a = offs[start[0] - 1] + start[1]
    b = offs[end[0] - 1] + end[1]
    return (raw[:a] + text.encode() + raw[b:]).decode()


def run_tests(root: Path, files: list[str], timeout: float = TIMEOUT) -> bool | None:   # tests replace this
    """True when the tests pass, False when they fail, None when they ran out of `timeout`."""
    try:
        p = subprocess.run(["devbox", "run", "test-fast", "--", *files, "-x", "-q", "-p", "no:cacheprovider"], cwd=root,
                           capture_output=True, text=True, timeout=timeout, check=False,
                           env=repo_env({"PYTHONDONTWRITEBYTECODE": "1"}))
    except subprocess.TimeoutExpired:
        return None
    return p.returncode == 0


@dataclass
class SuiteRun:
    passed: bool | None                  # True green, False a test failed, None ran out of its timeout
    failed: str | None = None            # test file of the first FAILED/ERROR node id in the output


def run_suite(root: Path, files: list[str], timeout: float) -> SuiteRun | bool | None:   # tests replace this
    """The one-session run (spec 294): `files == []` is the whole fast suite. A replacement may return a plain bool | None."""
    try:
        p = subprocess.run(["devbox", "run", "test-fast", "--", *files, "-x", "-q", "-p", "no:cacheprovider"], cwd=root,
                           capture_output=True, text=True, timeout=timeout, check=False,
                           env=repo_env({"PYTHONDONTWRITEBYTECODE": "1"}))
    except subprocess.TimeoutExpired:
        return SuiteRun(None)
    m = re.search(r"^(?:FAILED|ERROR) (\S+?)::", p.stdout, re.M)
    return SuiteRun(p.returncode == 0, m.group(1) if m and p.returncode != 0 else None)


def _drop_pyc(path: Path) -> None:
    """The compiled copies of a mutated module, so no run imports a stale mutant or the original from bytecode."""
    for pyc in (path.parent / "__pycache__").glob(f"{path.stem}.*.pyc"):
        pyc.unlink(missing_ok=True)


clock = time.monotonic                  # tests replace this


def mutate(root: Path, spec_id: str, base: str = "origin/main", limit: int = MAX_MUTANTS, budget: float = BUDGET,
           all_tests: bool = False, prior: dict | None = None) -> dict:
    """`all_tests` (specs 292, 294, `--one-session`): `faultcheck.run`, every fault, no test needs to name a criterion;
    `limit` is then ignored and `prior` is the earlier round's `{"commit", "faults"}`."""
    spec = specmod.find(root, spec_id)
    shape = specmod.spec_shape(spec, specmod.repo_shape(root))
    if all_tests:
        import faultcheck
        return faultcheck.run(root, spec, shape, base, budget, prior)
    if shape not in SHAPES:
        return {"spec": spec.id, "status": "skipped", "reason": f"no mutation check for shape {shape or 'unknown'} yet"}
    tests = sorted({f for fs in specmod.trace(root, spec, specmod.repo_test_globs(root, shape)).values()
                    for f in fs if _is_test_file(f) and not f.endswith("conftest.py")})
    if not tests:
        return {"spec": spec.id, "status": "skipped", "reason": "no test names a criterion of the spec"}
    lines = changed_lines(root, base, SOURCES[shape])
    found = mutants(root, lines, limit)
    if not found:
        return {"spec": spec.id, "status": "skipped", "reason": "no changed source line to mutate"}
    start = clock()
    deadline = start + budget
    baseline = run_tests(root, tests, timeout=max(min(TIMEOUT, budget), MIN_RUN))
    if baseline is False or (baseline is None and budget >= TIMEOUT):
        raise SetupError(f"the acceptance tests of {spec.id} fail before any mutation", hint="make `devbox run test-fast` green first")
    for m in found if baseline else []:
        left = deadline - clock()
        if left < MIN_RUN:
            break
        path = root / m.file
        original = path.read_text()
        try:
            path.write_text(_splice(original, m.start, m.end, m.text))
            _drop_pyc(path)
            timeout = min(TIMEOUT, left)
            passed = run_tests(root, tests, timeout=timeout)
        finally:
            path.write_text(original)
            _drop_pyc(path)
        if passed is None and timeout < TIMEOUT:
            break                        # cut off by the budget, not hung: not tested
        m.killed = passed is not True    # a mutant that hangs the tests for the full TIMEOUT is caught
    tested = [m for m in found if m.killed is not None]
    killed = sum(1 for m in tested if m.killed)
    return {"spec": spec.id, "status": "done", "tests": tests, "mutants": len(found), "tested": len(tested), "killed": killed,
            "selected": len(found), "tried": len(tested), "caught": killed, "score": round(killed / len(tested), 2) if tested else None, "seconds": round(clock() - start),
            "budget": round(budget), "budget_hit": len(tested) < len(found),
            "survivors": [f"{m.file}:{m.line} {m.what}" for m in tested if not m.killed]}


def one_session_line(result: dict) -> str:
    """The line of the one-session fault check (spec 294, AC-294.1, AC-294.3)."""
    import faultcheck
    return faultcheck.line(result)


def render(result: dict) -> str:
    if result["status"] == "error":
        return f"{HEADING}\n\nSetup error: {result['reason']}.\n"
    if result["status"] != "done":
        return f"{HEADING}\n\nSkipped: {result['reason']}.\n"
    tested = result.get("tested", result["mutants"])
    lines = [HEADING, ""]
    if result.get("budget_hit"):
        lines += [f"{tested} of {result['mutants']} mutants tested in {result['seconds']} s (time budget of {result['budget']} s, "
                  "`--budget`); the score covers the tested ones.", ""]
    if tested:
        lines.append(f"{result['killed']} of {tested} mutants of the changed code were caught by the acceptance "
                     f"tests ({int(result['score'] * 100)} %; spec 152, report only).")
    else:
        lines.append("No mutant was tested: the acceptance tests alone used the time budget (spec 152, report only).")
    if result["survivors"]:
        lines += ["", "Survived (a test that names the criterion would fail if it checked this):"]
        lines += [f"- `{s}`" for s in result["survivors"]]
    return "\n".join(lines) + "\n"


def write(root: Path, spec_id: str, text: str) -> Path:
    path = specmod.find(root, spec_id).dir / "verification.md"
    old = path.read_text() if path.is_file() else ""
    if HEADING in old:
        old = old[:old.index(HEADING)].rstrip("\n") + "\n"
    path.write_text((old.rstrip("\n") + "\n\n" if old.strip() else "") + text)
    return path


# ---------------- beside the reviewer: --start, --copy, and --write collecting the result ----------------

def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def _saved(root: Path, spec_id: str) -> Path:
    """The result file of a `--copy` run in the repo's git dir (never committed); its `.pid` sibling while it runs."""
    return Path(_git(root, "rev-parse", "--absolute-git-dir")) / f"cplat-mutate-{spec_id}.json"


def prepare(tree: Path) -> None:                 # tests replace this
    """Make the copy's environment (the devbox init hook: `uv sync`) before the budget starts, so it buys no mutant time."""
    subprocess.run(["devbox", "run", "--", "true"], cwd=tree, capture_output=True, text=True, timeout=SETUP, check=False,
                   env=repo_env())


def mutate_copy(root: Path, spec_id: str, base: str = "origin/main", limit: int = MAX_MUTANTS, budget: float = BUDGET,
                all_tests: bool = False, prior: dict | None = None) -> dict:
    """`mutate` in a temporary git worktree of HEAD (removed afterwards); the result is saved for `--write`. A failure saves
    nothing, so `--write` runs the check in place."""
    sid = specmod.find(root, spec_id).id
    saved, head = _saved(root, sid), _git(root, "rev-parse", "HEAD")
    tmp = Path(tempfile.mkdtemp(prefix="cplat-mutate-"))
    tree = tmp / "tree"
    try:
        _git(root, "worktree", "add", "--detach", str(tree), head)
        prepare(tree)
        result = mutate(tree, sid, base, limit, budget, all_tests, prior)
        saved.write_text(json.dumps({"head": head, "base": base, "result": result}))
        return result
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=root, capture_output=True, check=False)
        shutil.rmtree(tmp, ignore_errors=True)


def start(root: Path, spec_id: str, base: str, limit: int | None, budget: float, one_session: bool = False) -> int:
    """Start a detached `--copy` run and return its pid; an older result of the spec is removed first."""
    from detached import cplat_cmd, refuse_ephemeral
    sid = specmod.find(root, spec_id).id
    saved = _saved(root, sid)
    saved.unlink(missing_ok=True)
    cmd = [*cplat_cmd(), "spec", "--repo", str(root), "mutate", sid, "--copy", "--base", base,
           *([] if one_session or limit is None else ["--max", str(limit)]),
           "--budget", str(budget), *(["--one-session"] if one_session else [])]
    with open(saved.with_suffix(".log"), "ab") as out:
        p = spawn(refuse_ephemeral(cmd), cwd=root, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
    saved.with_suffix(".pid").write_text(str(p.pid))
    return p.pid


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                         # a finished child of this process is a zombie until reaped
        return os.waitpid(pid, os.WNOHANG) == (0, 0)
    except ChildProcessError:
        return True


def collect(root: Path, spec_id: str, base: str, budget: float) -> dict | None:
    """The result of the `--start` run for this HEAD and base, after waiting for it to end; None when there is none."""
    sid = specmod.find(root, spec_id).id
    saved = _saved(root, sid)
    pid_file = saved.with_suffix(".pid")
    if pid_file.is_file():
        try:
            pid = int(pid_file.read_text().strip())
        except ValueError:
            pid = 0
        until = clock() + budget + TIMEOUT + SETUP
        while pid and _alive(pid) and clock() < until:
            sleep(WAIT_POLL)
        pid_file.unlink(missing_ok=True)
    try:
        doc = json.loads(saved.read_text())
    except (OSError, ValueError):
        return None
    if doc.get("head") != _git(root, "rev-parse", "HEAD") or doc.get("base") != base:
        return None
    return doc.get("result")


sleep = time.sleep                       # tests replace this
spawn = subprocess.Popen                 # tests replace this


def add_parser(sub) -> None:
    p = sub.add_parser("mutate", help="report how many faults in the changed code the acceptance tests catch (spec 152)")
    p.add_argument("id")
    p.add_argument("--base", default="origin/main")
    p.add_argument("--max", type=int, default=MAX_MUTANTS)
    p.add_argument("--budget", type=float, default=BUDGET, metavar="SECONDS",
                   help=f"wall-clock budget for the whole check; stops early with a partial score (default {BUDGET})")
    p.add_argument("--write", action="store_true",
                   help="put the result into the spec's verification.md (the result of a `--start` run for this HEAD, else a new run)")
    p.add_argument("--start", action="store_true", help="run the check detached in a copy of HEAD and return at once")
    p.add_argument("--copy", action="store_true", help="run the check in a temporary worktree of HEAD and save the result")
    p.add_argument("--one-session", action="store_true", dest="one_session",
                   help=f"spec 294: every possible fault within {ONE_SESSION_BUDGET} s, the tests that reach the file first, then "
                        "the whole fast suite; ignores --max and --budget")
    p.add_argument("--json", action="store_true")


def scan_verification(root: Path, path: Path) -> int:
    """The repo's secrets scan over its tracked files plus `path` (made known to git with `git add -N` when new); 0 green."""
    import validate
    if "secrets-scan" not in validate.devbox_scripts(root):
        return 0
    rel = str(path.relative_to(root))
    if subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=root, capture_output=True).returncode != 0:
        subprocess.run(["git", "add", "-N", rel], cwd=root, capture_output=True)
    res = validate.secrets_scan(root)
    if res is None or res[0] == 0:
        return 0
    rc, out, log = res
    print("\n".join([f"FAILED (exit {rc}): secrets-scan before {rel} is committed (log: {log})",
                     f"  fix: {validate.SECRETS_FIX}; then commit", *validate.scan_hits(out)]))
    return 1


def _docs_step_due(root: Path, ref: str) -> bool:
    """Does the build's docs step follow for this spec? Never raises: a marker is bookkeeping."""
    try:
        import spec_docs
        return spec_docs.decide(root, specmod.find(root, ref))["docs"] == "needed"
    except Exception:  # noqa: BLE001
        return False


def _text(result: dict, one_session: bool) -> str:
    """`render`, or with `--one-session` the line and one `- <survivor>` row each (spec 294)."""
    if not one_session:
        return render(result)
    return "\n".join([one_session_line(result), *[f"- {s}" for s in result.get("survivors", [])]]) + "\n"


def main(ns: argparse.Namespace, root: Path) -> int:
    one = getattr(ns, "one_session", False)
    if one:
        ns.max, ns.budget = None, ONE_SESSION_BUDGET
    if getattr(ns, "start", False):
        pid = start(root, ns.id, ns.base, ns.max, ns.budget, one)
        print(f"mutation check started in a copy of HEAD (pid {pid}); `cplat spec mutate {ns.id} --write` collects it")
        return 0
    if getattr(ns, "copy", False):
        result = mutate_copy(root, ns.id, ns.base, ns.max, ns.budget, one)
        print(json.dumps(result, indent=2) if ns.json else _text(result, one), end="" if not ns.json else "\n")
        return 0
    result = collect(root, ns.id, ns.base, ns.budget) if ns.write else None
    if result is None:
        try:
            result = mutate(root, ns.id, ns.base, ns.max, ns.budget, one)
        except SetupError as e:
            if not ns.write:
                raise
            result = {"spec": specmod.find(root, ns.id).id, "status": "error", "reason": str(e)}
    text = _text(result, one)
    rc = 0
    if ns.write:
        path = write(root, ns.id, text)
        if not _docs_step_due(root, ns.id):    # else the docs step comes first, and markers only go forward (spec 261)
            import runs
            runs.mark(root, "build:image")
    print(json.dumps(result, indent=2) if ns.json else text, end="" if not ns.json else "\n")
    if ns.write:
        rc = scan_verification(root, path)
    return rc
