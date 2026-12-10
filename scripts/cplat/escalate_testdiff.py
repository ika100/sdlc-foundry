"""#1383: an escalation that asks for a test change `cplat spec test-diff` accepts without approval is refused.

Journey 40: a build unit escalated with cause `decision` to ask whether it may fix a test helper's import paths
(`tests/support/tasks.ts`); the resumed session made the fix and test-diff said "no acceptance test changed" — the helper
path (#624) never needed the user. So `cplat component ship escalate` judges the change the escalation is about before it
records the stop:

- the files: the test files with uncommitted changes, plus the test helpers the reason or questions name (a file under the
  test globs or a test root that is no frozen acceptance test, or that defines no test). A frozen test file that defines
  tests and is unchanged is what fails, not what changes, and is left out;
- each file is accepted when it is no frozen acceptance test (test-diff does not judge it), when test-diff accepts its
  change, or when it is a helper or type-only change that keeps every test and assertion (`--tighten` records it);
- every file accepted → the escalation is refused with "test-diff accepts this change: commit it and go on". One refused
  file, no file, no red-tests commit, or a reason about something else → the escalation goes ahead.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ABOUT_TESTS = re.compile(r"helper|acceptance test|frozen|test-diff|approved test|test change|"
                         r"change (?:to|of|in) (?:the |an |a )?(?:approved |frozen )?tests?\b", re.I)
_PATH = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z]{1,5})(?![\w/-])")
SKIP_CAUSES = ("platform", "environment")


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def _is_test_path(f: str, globs: list[str], roots: set[str]) -> bool:
    import quiet_red
    return any(quiet_red._glob_match(Path(f), g) for g in globs) or f.split("/", 1)[0] in roots


def judge(root: Path, text: str) -> list[str] | None:
    """The lines that refuse the escalation, or None when it goes ahead. Never raises."""
    try:
        return _judge(root.resolve(), text)
    except Exception:  # noqa: BLE001  (an escalation is never blocked by a failing check)
        return None


def _judge(root: Path, text: str) -> list[str] | None:
    if not ABOUT_TESTS.search(text):
        return None
    import spec
    import testdiff_base
    import testdiff_select
    try:
        base, _ = testdiff_base.resolve(root)
    except testdiff_base.NoBase:
        return None
    base = spec.frozen_base(root, base)
    globs = spec.repo_test_globs(root, spec.repo_shape(root))
    roots = {g.split("/", 1)[0] for g in globs if "/" in g and not re.search(r"[*?\[]", g.split("/", 1)[0])}
    building = spec.judged_specs(root)
    frozen = testdiff_select.frozen_files(root, base, base, building)
    if frozen is None:                     # fallback (as test_diff): the test files at base that name a judged criterion
        ids = {a.id for s in building for a in s.acs()}
        listed = _git(root, "ls-tree", "-r", "--name-only", base).stdout.split()
        frozen = {f for f in listed if _is_test_path(f, globs, roots)
                  and set(spec.AC_ANY.findall(_git(root, "show", f"{base}:{f}").stdout)) & ids}
    dirty = {f for f in _git(root, "diff", "--name-only", "HEAD").stdout.split() if _is_test_path(f, globs, roots)}
    dirty |= {f for f in _git(root, "ls-files", "--others", "--exclude-standard").stdout.split() if _is_test_path(f, globs, roots)}
    named = set()
    for m in _PATH.finditer(text):
        f = m.group(1).lstrip("./")
        if f in dirty or not _is_test_path(f, globs, roots) or not (root / f).is_file():
            continue
        if f in frozen and spec._test_names((root / f).read_text(errors="ignore")):
            continue                       # a frozen test that fails, not the file to change
        named.add(f)
    files = sorted(dirty | named)
    if not files:
        return None
    lines = []
    for f in files:
        if f not in frozen:
            lines.append(f"  {f}: no frozen acceptance test: test-diff does not judge it")
            continue
        verdict = spec.test_diff(root, base, [f]).get(f)
        if verdict is None:
            return None
        ok, why = verdict
        if ok:
            lines.append(f"  {f}: {why or 'formatting only'}")
            continue
        if not (why.startswith("test helper") or why.startswith("type-only")):
            return None
        old = _git(root, "show", f"{base}:{f}").stdout
        new = (root / f).read_text(errors="ignore") if (root / f).is_file() else ""
        if old != new and not spec.tightening(old, new, f)[0]:
            return None
        lines.append(f"  {f}: {why.split(':', 1)[0]}: record it with `cplat spec test-diff --tighten {f} --task <task> "
                     "--reason '<the defect>'` (no approval)")
    return (["test-diff accepts this change: commit it and go on (#1383); the escalation is not recorded"] + lines +
            ["  fix: make the change if it is not made yet, run `cplat spec test-diff`, commit it and go on; escalate only "
             "when test-diff refuses a file (a `changed —` line that is no `test helper` or `type-only` line)"])
