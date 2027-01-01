"""The one-session run of the fault check (spec 294): every possible fault within a time limit, two stages per fault.

`mutation.mutate(..., all_tests=True)` hands over to `run`. Stage 1 runs the test files that import the mutated module; only a
fault still alive after it meets the whole fast suite, and only a fault that passed the whole suite is a survivor. A run that
hangs for the hang limit (`max(120 s, 2 x the baseline run)`) is caught; a run cut off by the time limit before that is not
tried. Faults run one after another; earlier survivors come first and unchanged catches are taken over (`faultcarry`).
"""
from __future__ import annotations

import ast
import subprocess
from pathlib import Path

import faultcarry
import mutation
import spec as specmod


def line(result: dict) -> str:
    """The one line of the check (AC-294.1, AC-294.3); a setup error counts as nothing tried."""
    if result["status"] == "skipped":
        return "fault check skipped: no changed source line"
    selected, tried, caught = result.get("selected", 0), result.get("tried", 0), result.get("caught", 0)
    head = f"fault check: {tried} of {selected} faults tried, {caught} caught"
    if result["status"] != "done" or tried < selected:
        head = f"fault check incomplete: {tried} of {selected} faults tried, {caught} caught"
    carried = result.get("carried", 0)
    return f"{head} ({carried} from an earlier round)" if carried else head


def _module_names(rel: str) -> tuple[str, bool]:
    """(dotted name of the module below its source root, whether it is a package `__init__`)."""
    for prefix in ("scripts/cplat/", "src/"):
        if rel.startswith(prefix):
            rel = rel[len(prefix):]
            break
    parts = rel[:-3].split("/") if rel.endswith(".py") else rel.split("/")
    package = parts[-1] == "__init__"
    return ".".join(parts[:-1] if package else parts), package


def _names_module(tree: ast.AST, dotted: str) -> bool:
    parent, _, last = dotted.rpartition(".")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == dotted or alias.name.startswith(dotted + "."):
                    return True
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module == dotted or node.module.startswith(dotted + "."):
                return True
            if parent and node.module == parent and any(a.name == last for a in node.names):
                return True
    return False


def reaching_tests(root: Path, shape: str, rel: str) -> list[str]:
    """Test files whose import statements name the module `rel` (never conftest.py), sorted."""
    dotted, _ = _module_names(rel)
    if not dotted:
        return []
    found: set[str] = set()
    for glob in specmod.repo_test_globs(root, shape):
        for path in root.glob(glob):
            name = path.relative_to(root).as_posix()
            if not path.is_file() or not mutation._is_test_file(name) or name.endswith("conftest.py"):
                continue
            try:
                tree = ast.parse(path.read_text())
            except (OSError, SyntaxError, ValueError):
                continue
            if _names_module(tree, dotted):
                found.add(name)
    return sorted(found)


def _changed_since(root: Path, commit: str) -> set[str] | None:
    p = subprocess.run(["git", "diff", "--name-only", commit, "HEAD"], cwd=root, text=True, capture_output=True, check=False)
    if p.returncode != 0:
        return None
    return {ln for ln in p.stdout.splitlines() if ln}


def _suite(root: Path, files: list[str], timeout: float) -> mutation.SuiteRun:
    got = mutation.run_suite(root, files, timeout)
    return got if isinstance(got, mutation.SuiteRun) else mutation.SuiteRun(got, None)


def _result(spec_id: str, status: str, faults: list[dict], carried: int, start: float, budget: float, baseline: float,
            hang: float, reason: str | None = None) -> dict:
    tried = sum(1 for f in faults if f["result"] in ("caught", "survivor") and not f["not_tried_again"])
    caught = sum(1 for f in faults if f["result"] == "caught")
    survivors = sorted((f for f in faults if f["result"] == "survivor"), key=lambda f: (f["file"], f["line"]))
    out = {"spec": spec_id, "status": status}
    if reason:
        out["reason"] = reason
    out.update({"selected": len(faults), "tried": tried, "caught": caught, "carried": carried, "mutants": len(faults),
                "tested": tried, "killed": caught, "score": round(caught / tried, 2) if tried else None,
                "budget_hit": tried < len(faults), "seconds": round(mutation.clock() - start), "budget": round(budget),
                "baseline_seconds": round(baseline), "hang": round(hang),
                "survivors": [f"{f['file']}:{f['line']} {f['what']}" for f in survivors], "faults": faults})
    return out


def run(root: Path, spec: specmod.Spec, shape: str | None, base: str, budget: float, prior: dict | None) -> dict:
    """One round of the one-session fault check (design.md "faultcheck.run")."""
    if shape not in mutation.SHAPES:
        return {"spec": spec.id, "status": "skipped", "reason": f"no mutation check for shape {shape or 'unknown'} yet"}
    lines = mutation.changed_lines(root, base, mutation.SOURCES[shape])
    found = sorted(mutation.mutants(root, lines, None), key=lambda m: (m.file, m.line, m.start))
    faults = faultcarry.keyed(root, found)          # same order as `found`
    sites = {f["key"]: m for f, m in zip(faults, found)}
    if not faults:
        return {"spec": spec.id, "status": "skipped", "reason": "no changed source line to mutate"}
    start = mutation.clock()
    deadline = start + budget
    baseline = _suite(root, [], budget)
    baseline_secs = mutation.clock() - start
    if baseline.passed is not True:
        reason = ("the fast test suite fails before any fault" if baseline.passed is False
                  else f"the fast test suite did not finish within {round(budget)} s")
        return _result(spec.id, "error", faults, 0, start, budget, baseline_secs, mutation.TIMEOUT, reason)
    hang = max(mutation.TIMEOUT, 2 * baseline_secs)
    changed: set[str] = set()
    if prior and prior.get("commit"):
        diff = _changed_since(root, prior["commit"])
        if diff is None:
            prior = None                     # git cannot diff the commit: nothing is taken over
        else:
            changed = diff
    roots = faultcarry.test_roots(specmod.repo_test_globs(root, shape))
    setup_changed = any(faultcarry.is_setup_file(p, roots) for p in changed)
    queue, carried = faultcarry.plan(faults, prior, changed, setup_changed)
    reaching: dict[str, list[str]] = {}
    earlier = {f.get("key") for f in (prior or {}).get("faults", []) if f.get("result") == "survivor"}
    longest = 0.0                            # the slowest finished fault so far: one that cannot finish in what is left is not started
    for fault in queue:
        began = mutation.clock()
        if deadline - began < max(mutation.MIN_RUN, longest):
            break
        verdict = _try(root, shape, sites[fault["key"]], reaching, hang, deadline)
        if verdict is not None and verdict != ("caught", None):   # a hang says nothing of how long a fault takes
            longest = max(longest, mutation.clock() - began)
        if verdict is None:
            break                            # cut off by the time limit, not hung: this fault is not tried
        fault["result"], fault["by"] = verdict
    for fault in queue:
        if fault["result"] == "untried" and fault["key"] in earlier:
            fault.update(result="survivor", not_tried_again=True)
    return _result(spec.id, "done", faults, len(carried), start, budget, baseline_secs, hang)


def _stage(root: Path, files: list[str], hang: float, deadline: float) -> tuple[str, str | None] | None:
    """("caught", by) or ("green", None) for one run; None when the time limit cut it off before `hang`."""
    timeout = min(hang, deadline - mutation.clock())
    got = _suite(root, files, timeout)
    if got.passed is False:
        return "caught", got.failed
    if got.passed is None:
        return ("caught", None) if timeout >= hang else None
    return "green", None


def _try(root: Path, shape: str, site: mutation.Mutant, reaching: dict[str, list[str]], hang: float,
         deadline: float) -> tuple[str, str | None] | None:
    """Splice one fault in and run its two stages; (result, by), or None when the time limit ended the attempt."""
    path = root / site.file
    original = path.read_text()
    try:
        path.write_text(mutation._splice(original, site.start, site.end, site.text))
        mutation._drop_pyc(path)
        if site.file not in reaching:
            reaching[site.file] = reaching_tests(root, shape, site.file)
        if reaching[site.file]:
            first = _stage(root, reaching[site.file], hang, deadline)
            if first is None or first[0] == "caught":
                return first
        second = _stage(root, [], hang, deadline)
        if second is None:
            return None
        return ("survivor", None) if second[0] == "green" else second
    finally:
        path.write_text(original)
        mutation._drop_pyc(path)
