"""#1490: the red check (spec 205) where test-fast runs no pytest: vitest, go, maven and dotnet.

`cplat quiet test-fast --red [--spec S] -- <test files>` takes the same test files in every shape. The runner is the one the
repo's devbox `test-fast` script names (`bash scripts/gate.sh tests test-fast <runner> -- …`, the template's declaration);
the files become that runner's selection (`buildtests._args`), and the runner's own report gives one row per test:

- vitest: a JSON report (`--reporter=json --outputFile.json=<log>.json`);
- go: the `-v` lines in the log (`--- PASS:` / `--- FAIL:` / `--- SKIP:`);
- maven: the surefire JUnit XML reports (`target/surefire-reports/TEST-*.xml`) the run wrote;
- dotnet: the console lines at normal verbosity (`Passed|Failed|Skipped <name> [<time>]`).

A failed test is `missing behaviour`, a passed one `passes`, a skipped one `test error` (a skip hides the behaviour). A
selected test file without results did not build or load: `missing behaviour` when the error names a missing module or
symbol (the code under test does not exist yet), else `test error` (the test itself is broken). The rows are judged and
recorded as in a pytest repo (`quiet_red.finish`), so the freeze gate reads the same record.
"""
from __future__ import annotations

import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import quiet_red

RUNNERS = {"vitest": "paths", "go": "go", "maven": "java", "dotnet": "dotnet"}   # runner -> buildtests selection kind
_GATE_RUNNER = re.compile(r"gate\.sh\s+tests\s+\S+\s+(\w+)\s+--")
# An error that names a module or symbol which does not exist yet: the code under test is missing, not the test broken.
MISSING_SYMBOL = re.compile(
    r"Failed to resolve import|Failed to load url|Cannot find module|does not provide an export|has no exported member|"
    r"\bundefined: |has no field or method|cannot find symbol|package \S+ does not exist|"
    r"\bCS(?:0103|0117|0234|0246|1061|7036)\b")
_GO_RESULT = re.compile(r"^\s*--- (PASS|FAIL|SKIP): (\S+)")
_GO_ERROR = re.compile(r"^(\S+\.go):\d+(?::\d+)?: (.+)$")
_JAVA_ERROR = re.compile(r"^\[ERROR\] (\S+\.java):\[\d+,\d+\] (.+)$")
_DOTNET_RESULT = re.compile(r"^\s*(Passed|Failed|Skipped)\s+(\S+?)(?:\(.*\))?\s+\[[^\]]*\]\s*$")
_DOTNET_ERROR = re.compile(r"^(\S+\.cs)\(\d+,\d+\): error (CS\d+: .+?)(?: \[[^\]]*\])?$")
_DOTNET_TEST = re.compile(r"\[(?:Fact|Theory|Test|TestMethod|TestCase)\b[^\]]*\]\s*(?:\[[^\]]*\]\s*)*"
                          r"public\s+(?:async\s+)?[\w<>\[\],.? ]+?\s+(\w+)\s*\(")
_JAVA_TEST = re.compile(r"@(?:Test|ParameterizedTest|RepeatedTest)\b(?:\s*@\w+(?:\([^)]*\))?)*\s*"
                        r"(?:(?:public|protected|private)\s+)?void\s+(\w+)\s*\(")
_TS_TEST = re.compile(r"\b(?:it|test)(?:\.(?:concurrent|only|each\([^)]*\)))?\(\s*([\"'`])(.+?)\1")

Result = tuple[str, str, str, str]          # (repo-relative file, test name, passed|failed|skipped, message)


def runner(cwd: Path) -> str | None:
    """The runner the devbox `test-fast` script hands to gate.sh, when the red check reads it and the shape selects by it."""
    import buildtests
    import spec
    try:
        script = json.loads((cwd / "devbox.json").read_text())["shell"]["scripts"]["test-fast"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    m = _GATE_RUNNER.search(" ".join(script) if isinstance(script, list) else str(script))
    entry = buildtests.TEST_FAST.get(spec.repo_shape(cwd.resolve()) or "")
    if not m or m.group(1) not in RUNNERS or not entry or entry[1] != RUNNERS[m.group(1)]:
        return None
    return m.group(1)


def _first(text: str) -> str:
    line = next((ln.strip() for ln in (text or "").splitlines() if ln.strip()), "")
    return line[:quiet_red._MAX_LINE]


def _rel(cwd: Path, path: str) -> str:
    p = Path(path)
    try:
        return (p if p.is_absolute() else cwd / p).resolve().relative_to(cwd.resolve()).as_posix()
    except (ValueError, OSError):
        return p.as_posix()


def _names(runner_name: str, text: str) -> list[str]:
    rx = {"vitest": _TS_TEST, "go": re.compile(r"^func\s+(Test\w+)\s*\(", re.M), "maven": _JAVA_TEST,
          "dotnet": _DOTNET_TEST}[runner_name]
    return list(dict.fromkeys(m.group(m.lastindex) for m in rx.finditer(text)))


def parse_vitest(cwd: Path, report: Path) -> tuple[list[Result], dict[str, str]]:
    """Per-test results and per-file load errors of a vitest (jest-format) JSON report."""
    try:
        doc = json.loads(report.read_text())
    except (OSError, ValueError):
        return [], {}
    results: list[Result] = []
    errors: dict[str, str] = {}
    for tf in doc.get("testResults") or []:
        f = _rel(cwd, str(tf.get("name", "")))
        tests = tf.get("assertionResults") or []
        if not tests and tf.get("status") == "failed":
            errors[f] = _first(tf.get("message", "")) or "the file did not load"
        for a in tests:
            status = {"passed": "passed", "failed": "failed"}.get(a.get("status"), "skipped")
            name = " > ".join([*(a.get("ancestorTitles") or []), a.get("title", "")]).strip(" >")
            results.append((f, name, status, _first("\n".join(a.get("failureMessages") or []))))
    return results, errors


def parse_go(cwd: Path, log_text: str, files: list[str]) -> tuple[list[Result], dict[str, str]]:
    """`go test -v` results (top-level tests, mapped to the selected file that defines them) and build errors per file."""
    owner: dict[str, str] = {}
    for f in files:
        for n in _names("go", (cwd / f).read_text(errors="ignore") if (cwd / f).is_file() else ""):
            owner.setdefault(n, f)
    results: list[Result] = []
    errors: dict[str, str] = {}
    lines = log_text.splitlines()
    for i, ln in enumerate(lines):
        if m := _GO_RESULT.match(ln):
            name = m.group(2)
            if "/" in name or name not in owner:
                continue
            msg = ""
            if m.group(1) == "FAIL":      # the failure lines come before the result line (`foo_test.go:12: …`)
                msg = next((x.strip() for x in reversed(lines[max(0, i - 20):i]) if re.search(r"_test\.go:\d+:", x)), "")
            results.append((owner[name], name, {"PASS": "passed", "FAIL": "failed"}[m.group(1)] if m.group(1) != "SKIP"
                            else "skipped", msg[:quiet_red._MAX_LINE]))
        elif m := _GO_ERROR.match(ln.strip()):
            _file_error(cwd, errors, files, m.group(1), m.group(2))
    return results, errors


def parse_maven(cwd: Path, log_text: str, files: list[str], since: float) -> tuple[list[Result], dict[str, str]]:
    """Surefire JUnit XML written since `since` (classes mapped to the selected files by name) and compile errors per file."""
    stems = {Path(f).stem: f for f in files}
    results: list[Result] = []
    for xml in sorted((cwd / "target" / "surefire-reports").glob("TEST-*.xml")):
        try:
            if xml.stat().st_mtime < since:
                continue
            root = ET.parse(xml).getroot()
        except (OSError, ET.ParseError):
            continue
        for case in root.iter("testcase"):
            stem = str(case.get("classname", "")).rsplit(".", 1)[-1].split("$", 1)[0]
            if stem not in stems:
                continue
            name = str(case.get("name", "")).split("(", 1)[0]
            bad = case.find("failure") if case.find("failure") is not None else case.find("error")
            if bad is not None:
                results.append((stems[stem], name, "failed", _first(bad.get("message") or bad.text or "")))
            elif case.find("skipped") is not None:
                results.append((stems[stem], name, "skipped", ""))
            else:
                results.append((stems[stem], name, "passed", ""))
    errors: dict[str, str] = {}
    for ln in log_text.splitlines():
        if m := _JAVA_ERROR.match(ln.strip()):
            _file_error(cwd, errors, files, m.group(1), m.group(2))
    return results, errors


def parse_dotnet(cwd: Path, log_text: str, files: list[str]) -> tuple[list[Result], dict[str, str]]:
    """`dotnet test` console lines at normal verbosity (classes mapped to the selected files) and compile errors per file."""
    import buildtests
    owner: dict[str, str] = {}
    for f in files:
        text = (cwd / f).read_text(errors="ignore") if (cwd / f).is_file() else ""
        for c in buildtests.DOTNET_CLASS.findall(text):
            owner.setdefault(c, f)
    results: list[Result] = []
    errors: dict[str, str] = {}
    lines = log_text.splitlines()
    for i, ln in enumerate(lines):
        if m := _DOTNET_RESULT.match(ln):
            parts = m.group(2).split(".")
            if len(parts) < 2 or parts[-2] not in owner:
                continue
            msg = ""
            if m.group(1) == "Failed":
                after = lines[i + 1:i + 4]
                k = next((j for j, x in enumerate(after) if x.strip() == "Error Message:"), None)
                msg = after[k + 1].strip() if k is not None and k + 1 < len(after) else ""
            results.append((owner[parts[-2]], parts[-1], m.group(1).lower(), msg[:quiet_red._MAX_LINE]))
        elif m := _DOTNET_ERROR.match(ln.strip()):
            _file_error(cwd, errors, files, m.group(1), m.group(2))
    return results, errors


def _file_error(cwd: Path, errors: dict[str, str], files: list[str], path: str, message: str) -> None:
    """Keep the first build error per selected file; an error in another file (the code under test) goes to every selected
    file under the key "" (the build as a whole failed)."""
    rel = _rel(cwd, path)
    own = next((f for f in files if rel == f or rel.endswith("/" + f) or f.endswith("/" + rel)), None)
    errors.setdefault(own or "", f"{Path(rel).name}: {message}"[:quiet_red._MAX_LINE])


def rows(cwd: Path, runner_name: str, files: list[str], results: list[Result], errors: dict[str, str],
         exit_code: int) -> list[tuple[str, str, str]]:
    """(node id, class, line) per test of the selected files."""
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for f, name, status, msg in results:
        if f not in files:
            continue
        seen.add(f)
        cls = {"passed": quiet_red.PASSES, "failed": quiet_red.MISSING}.get(status, quiet_red.ERROR)
        out.append((f"{f}::{name}", cls, msg if status != "skipped" else "skipped"))
    for f in files:
        if f in seen:
            continue
        text = (cwd / f).read_text(errors="ignore") if (cwd / f).is_file() else ""
        names = _names(runner_name, text)
        why = errors.get(f) or errors.get("")
        if not names and not why:
            continue                      # a helper file (no test definition) that built
        why = why or ("the run failed before this file's tests ran: see the log" if exit_code else "no test of this file ran")
        cls = quiet_red.MISSING if MISSING_SYMBOL.search(why) else quiet_red.ERROR
        for n in names or [""]:
            out.append((f"{f}::{n}" if n else f, cls, why))
    return sorted(out)


def run(cwd: Path, runner_name: str, args: list[str], *, spec_ref: str | None = None) -> int:
    import buildtests
    import core
    import quiet
    sc = None
    if spec_ref is not None:
        try:
            sc = quiet_red._scope(cwd, spec_ref)
        except core.PlatformError as e:
            print(f"red check: {e}", file=sys.stderr)
            return 2
    root = cwd.resolve()
    files = sorted({_rel(cwd, f) for f in quiet_red._file_args(cwd, args)})
    if not files:
        print(quiet.USAGE, file=sys.stderr)
        return 2
    log = quiet._log_path(cwd, "test-fast-red")
    report = Path(f"{log}.json")
    report.unlink(missing_ok=True)
    targs = buildtests._args(root, RUNNERS[runner_name], files)
    if runner_name == "vitest":
        targs += ["--reporter=default", "--reporter=json", f"--outputFile.json={report}"]
    elif runner_name == "dotnet":
        targs += ["--logger", "console;verbosity=normal"]
    started = time.time() - 1
    code = quiet_red.execute(cwd, ["devbox", "run", "test-fast", "--", *targs], {}, log, Path(f"{log}.progress"), None)
    if code is None:
        return 124
    text = log.read_text(errors="replace") if log.exists() else ""
    if runner_name == "vitest":
        results, errors = parse_vitest(cwd, report)
    elif runner_name == "go":
        results, errors = parse_go(cwd, text, files)
    elif runner_name == "maven":
        results, errors = parse_maven(cwd, text, files, started)
    else:
        results, errors = parse_dotnet(cwd, text, files)
    return quiet_red.finish(cwd, rows(cwd, runner_name, files, results, errors, code),
                            [str(root / f) for f in files], sc, spec_ref, log)
