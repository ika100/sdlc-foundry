"""cplat component build tests — the test command of one task, or of the build's load run (spec 172).

  cplat.py build tests <spec> <task> [--json] [--repo DIR]
  cplat.py build tests <spec> --load [--base REF] [--json] [--repo DIR]
  cplat.py build tests <spec> --red [--json] [--repo DIR]
  cplat.py build tests <spec> --restore [--json] [--repo DIR]

Prints exactly one line: `cplat quiet test-fast -- <the task's test files>` in the shape's runner form, or for `--load`
`cplat quiet test-fast --repeat 3 -- <files>`; a load run with nothing to repeat prints `none: <reason>`. `--red` prints
`cplat quiet test-fast --red [--spec <spec>] -- <the trace's test files>` (spec 205; `--spec` for a spec amended after a
build, AC-205.8; pytest, or the vitest, go, maven or dotnet runner of `red_runner`, #1490), or `none: <reason>` where
test-fast runs none of them; before it, in every shape, one
`<file>: test error — import '<spec>' resolves to <path>, …` line per relative import of an acceptance test or its local
helper that can never resolve (#1383, `red_imports`), then in the platform shape one `rules: <rule> <file>:<line>: <fix>`
line per finding of the four test-file rules over the test files the build changed, and their `on escalation:` line
(spec 240, `red_rules`), then one line per approved spec whose criteria the branch changed without a new approval and
per test file that no longer names another spec's criterion (#1512, `spec_approved`); the command line stays last. `--restore` (#1316) puts every tracked test file
(the repo's test globs) with uncommitted changes back to HEAD and prints `restored: <files>` or `none: <reason>`: a
tester's edits are discarded in a run whose allowlist refuses `git restore`, and no other file is touched.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import shlex
from pathlib import Path

import core
import settings
import spec as specmod
from core import PlatformError
from validate import matches

# shape -> (globs of the files test-fast runs, selection kind)
TEST_FAST: dict[str, tuple[list[str], str]] = {
    "platform": (["tests/cplat/**/test_*.py"], "paths"),
    "service-python": (["tests/**/test_*.py", "tests/**/*_test.py"], "paths"),
    "library-python": (["tests/**/test_*.py", "tests/**/*_test.py"], "paths"),
    "web-nextjs": (["tests/**/*.test.ts", "tests/**/*.test.tsx"], "paths"),
    "service-typescript": (["tests/**/*.test.ts"], "paths"),
    "library-typescript": (["tests/**/*.test.ts"], "paths"),
    "service-go": (["**/*_test.go"], "go"),
    "service-java": (["src/test/**/*Test.java", "src/test/**/Test*.java", "src/test/**/*Tests.java",
                      "src/test/**/*TestCase.java"], "java"),
    "service-dotnet": (["tests/**/*.cs"], "dotnet"),
}
TEST_FAST["library-dotnet"] = TEST_FAST["service-dotnet"]
TEST_FAST["library-java"] = TEST_FAST["service-java"]
GO_TEST = re.compile(r"^func (Test\w+)\(", re.M)
DOTNET_CLASS = re.compile(r"\b(?:class|record)\s+(\w+)")


def _task_paths(root: Path, entries: list) -> set[str]:
    out: set[str] = set()
    for e in entries:
        e = str(e).strip().rstrip("/")
        if not e:
            continue
        if any(c in e for c in "*?["):
            out |= {str(p.relative_to(root)) for p in root.glob(e) if p.is_file()}
        elif (root / e).is_dir():
            out |= {str(p.relative_to(root)) for p in (root / e).rglob("*") if p.is_file()}
        else:
            out.add(e)
    return out


def _args(root: Path, kind: str, files: list[str]) -> list[str]:
    if kind == "paths":
        return list(files)
    if kind == "go":
        names: list[str] = []
        for f in files:
            p = root / f
            if p.is_file():
                names += [n for n in GO_TEST.findall(p.read_text(errors="ignore")) if n not in names]
        return ["-run", "^(" + "|".join(names) + ")$"] if names else []
    if kind == "dotnet":
        classes: list[str] = []
        for f in files:
            p = root / f
            if p.is_file():
                classes += [n for n in DOTNET_CLASS.findall(p.read_text(errors="ignore")) if n not in classes]
        return ["--filter", "|".join(f"FullyQualifiedName~.{n}." for n in classes)] if classes else []
    stems = sorted({Path(f).stem for f in files})
    return [f"-Dtest={','.join(stems)}", "-Dsurefire.failIfNoSpecifiedTests=false"] if stems else []


def _git(root: Path, *args: str) -> str:
    p = core.run(["git", "-C", str(root), *args], check=False)
    if p.returncode != 0:
        raise PlatformError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout


def restore_tests(root: Path, ref: str) -> dict:
    """#1316: discard the uncommitted changes of tracked test files (staged and unstaged); untracked files and every
    file outside the repo's test globs stay as they are."""
    sp = specmod.find(root, ref)
    globs = specmod.repo_test_globs(root, specmod.spec_shape(sp, specmod.repo_shape(root)))
    changed = _git(root, "diff", "--name-only", "--no-renames", "HEAD", "--").splitlines()
    files = sorted(f for f in changed if f and matches(f, globs))
    doc: dict = {"spec": sp.id, "restore": True, "files": files, "command": None,
                 "reason": None if files else "no test file has uncommitted changes"}
    if files:
        _git(root, "restore", "--source=HEAD", "--staged", "--worktree", "--", *files)
    return doc


def build_tests(root: Path, ref: str, task: str | None, load: bool, base: str | None, red: bool = False) -> dict:
    sp = specmod.find(root, ref)
    if red and (task or load):
        raise PlatformError("use one of a task, --load, --red", hint="cplat component build tests <spec> --red")
    if load and task:
        raise PlatformError("a task and --load cannot be used together", hint="use one or the other")
    repo_shape = specmod.repo_shape(root)
    trace = specmod.trace(root, sp, specmod.repo_test_globs(root, specmod.spec_shape(sp, repo_shape)))
    entry = TEST_FAST.get(repo_shape or "")
    doc: dict = {"spec": sp.id, "task": task, "load": load, "files": [], "args": [], "command": None, "reason": None}
    globs, kind = entry if entry else ([], "")
    override = settings.test_globs(root)                 # #1173: the repo's own test globs, with the runner's file names
    names = {g.rsplit("/", 1)[-1] for g in globs}

    def runnable(f: str) -> bool:
        if override:
            return matches(f, override) and any(fnmatch.fnmatch(Path(f).name, n) for n in names)
        return matches(f, globs)

    if red:
        import quiet_red
        import red_imports
        import red_runner
        import red_scope
        doc["red"] = True
        doc["imports"] = [b.line() for b in red_imports.for_spec(root, sp)]     # #1383: in every shape
        import red_rules
        found = red_rules.findings(root)                                          # spec 240: platform shape only
        doc["rules"] = [f.text() for f in found]
        doc["rules_escalation"] = red_rules.escalation_line(found)
        import spec_approved                                                      # #1512: approved criteria stay as approved
        doc["approved"] = spec_approved.findings(root, [sp, *specmod.judged_specs(root)])
        doc["amended"] = red_scope.amended(sp)
        doc["partial"] = red_scope.partly_delivered(sp)
        if not quiet_red.runs_pytest(root) and red_runner.runner(root) is None:     # #1490: vitest, go, maven, dotnet too
            doc["reason"] = ("test-fast runs no test runner the red check reads (pytest, or vitest, go, maven, dotnet "
                             "through scripts/gate.sh)")
        else:
            doc["files"] = sorted({f for fs in trace.values() for f in fs if runnable(f)})
            if doc["files"]:
                doc["args"] = list(doc["files"])
                scoped = f"--spec {shlex.quote(sp.id)} " if doc["amended"] or doc["partial"] else ""
                doc["command"] = f"cplat quiet test-fast --red {scoped}-- " + shlex.join(doc["args"])
            else:
                doc["reason"] = "no acceptance test files test-fast runs"
        return doc

    if load:
        if not entry:
            doc["reason"] = f"{repo_shape} runs no test runner in test-fast"
        elif kind == "java":
            doc["reason"] = f"{repo_shape} runs share target/, so they cannot run at once (ADR-094)"
        elif kind == "dotnet":
            doc["reason"] = f"{repo_shape} runs share bin/ and obj/, so they cannot run at once (ADR-094)"
        else:
            ref_base = base or _git(root, "merge-base", "main", "HEAD").strip()
            changed = {f for f in _git(root, "diff", "--name-only", f"{ref_base}..HEAD").splitlines()
                       if f and (root / f).is_file()}
            cands = {f for fs in trace.values() for f in fs} | changed
            doc["files"] = sorted(f for f in cands if runnable(f))
            if not doc["files"]:
                doc["reason"] = "no test files to repeat"
            else:
                doc["args"] = _args(root, kind, doc["files"])
                if not doc["args"]:
                    doc["reason"] = "no test files to repeat"
        if not doc["reason"]:
            doc["command"] = "cplat quiet test-fast --repeat 3 -- " + shlex.join(doc["args"])
        return doc

    if not task:
        raise PlatformError("name a task, --load or --red", hint="cplat component build tests <spec> <task>")
    tasks = [t for t in (sp.plan[0].get("tasks") or []) if isinstance(t, dict)] if sp.plan else []
    t = next((t for t in tasks if t.get("id") == task), None)
    if t is None:
        raise PlatformError(f"{sp.id} has no task '{task}'", hint="cplat component build schedule " + sp.number)
    if t.get("repo"):
        raise PlatformError(f"task {task} is a gitops task (repo: {t['repo']}); it has no test command")
    cands = {f for ac in t.get("covers") or [] for f in trace.get(ac, [])} | _task_paths(root, t.get("files") or [])
    doc["files"] = sorted(f for f in cands if runnable(f))
    doc["args"] = _args(root, kind, doc["files"]) if entry else []
    doc["command"] = "cplat quiet test-fast" + (" -- " + shlex.join(doc["args"]) if doc["args"] else "")
    return doc


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat component build tests", description=__doc__)
    ap.add_argument("spec")
    ap.add_argument("task", nargs="?")
    ap.add_argument("--load", action="store_true")
    ap.add_argument("--red", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--base")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo", default=".")
    ns = ap.parse_args(argv)
    root = Path(ns.repo).resolve()
    if ns.restore:
        if ns.task or ns.load or ns.red:
            raise PlatformError("--restore takes only the spec", hint="cplat component build tests <spec> --restore")
        doc = restore_tests(root, ns.spec)
        print(json.dumps(doc) if ns.json else ("restored: " + " ".join(doc["files"]) if doc["files"]
                                               else f"none: {doc['reason']}"))
        return 0
    doc = build_tests(root, ns.spec, ns.task, ns.load, ns.base, ns.red)
    if not ns.json:
        for line in doc.get("imports") or []:      # #1383: wrong failures the test run cannot show (a helper hides them)
            print(line)
        for line in doc.get("rules") or []:        # spec 240: findings of the repo's test-file rules (platform shape)
            print(line)
        if doc.get("rules_escalation"):
            print(doc["rules_escalation"])
        for line in doc.get("approved") or []:     # #1512: a changed approved spec or another spec's retagged tests
            print(line)
    print(json.dumps(doc) if ns.json else (doc["command"] or f"none: {doc['reason']}"))
    return 0
