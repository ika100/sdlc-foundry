"""Spec 292 (AC-292.7): the tests and checks a one-session build changed, from `git diff base..rev`.

`collect(repo, base, rev)` lists every Python test of `base` that is removed, changed or skipped at `rev`, and every loosened
check (lower coverage limit, excluded tests or paths, disabled or suppressed rules, type-check switches turned off). Tests
only added are never listed. The items are `{"id": "C<n>", "kind", "file", "line", "detail"}`, ordered by file and line.
Pure apart from git show and git diff.
"""
import ast
import copy
import json
import re
import textwrap
import tomllib
from pathlib import Path

import core
import spec
import testdiff_neutral
import validate

CONFIG_FILES = ("pyproject.toml", "setup.cfg", ".coveragerc", "pytest.ini", "devbox.json", "scripts/ci-local.sh",
                "tox.ini", "mypy.ini", "ruff.toml", ".ruff.toml", ".bandit")
SKIP = re.compile(r"pytest\.mark\.(?:skip|skipif|xfail)\b|pytest\.(?:skip|xfail)\(|unittest\.skip\w*|skipTest\(")
COVERAGE = re.compile(r"(?:fail[_-]under|cov-fail-under)\s*[=\s]\s*[\"']?(\d+(?:\.\d+)?)")
TEST_EXCLUDED = re.compile(r"--ignore\b|--deselect\b|-k\s+\\?[\"']?not\b|^\s*norecursedirs\s*=")
PATH_EXCLUDED = re.compile(r"^\s*(?:omit|exclude|extend-exclude|exclude_dirs|exclude-dirs)\s*[=:]\s*(.*)")
RULE_DISABLED = re.compile(r"^\s*(?:ignore|extend-ignore|per-file-ignores|extend-per-file-ignores|disable_error_code|"
                           r"ignore_errors|skips)\s*[=:]\s*(.*)")
SUPPRESSION = re.compile(r"#\s*(?:noqa\b|type:\s*ignore\b|nosec\b|pragma:\s*no cover\b|pylint:\s*disable\b)")
SWITCH = re.compile(r"^\s*(strict\w*|disallow_\w+|check_untyped_defs|warn_\w+|no_implicit_\w+)\s*[=:]\s*(true|false)\b", re.I)
SWITCH_OFF = re.compile(r"^\s*(ignore_missing_imports|implicit_\w+|allow_(?:untyped|redefinition)\w*)\s*[=:]\s*true\b", re.I)
SELECTS = ("select", "extend-select")
TESTPATHS = re.compile(r"^\s*testpaths\s*[=:]\s*(.*)")
EMPTY = {"", "[", "{", "[]", "{}", "false", "none"}

Item = dict
Diff = dict[str, tuple[list[tuple[int, str]], list[tuple[int, str]]]]   # file -> (added, removed) as (line, text)


def _git(repo: Path, *args: str) -> str | None:
    p = core.run(["git", "-c", "core.quotepath=off", *args], cwd=repo, check=False)
    return p.stdout if p.returncode == 0 else None


def _parse_diff(text: str) -> Diff:
    out: Diff = {}
    old = new = 0
    name = ""
    in_hunk = False
    for line in text.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
        elif not in_hunk and line.startswith("--- "):
            name = line[4:].removeprefix("a/") if line != "--- /dev/null" else name
        elif not in_hunk and line.startswith("+++ "):
            if line != "+++ /dev/null":
                name = line[4:].removeprefix("b/")
            out.setdefault(name, ([], []))
        elif line.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
            if m:
                old, new, in_hunk = int(m.group(1)), int(m.group(2)), True
        elif in_hunk and line.startswith("+"):
            out[name][0].append((new, line[1:]))
            new += 1
        elif in_hunk and line.startswith("-"):
            out[name][1].append((old, line[1:]))
            old += 1
    return out


# ---------------- tests ----------------

def _tests(src: str | None) -> dict[str, tuple[int, str, str]]:
    """name -> (line, comparable form without docstring, source text with decorators of the function and its class)."""
    if src is None:
        return {}
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {}
    lines = src.splitlines()

    def text(node: ast.AST) -> str:
        first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        return "\n".join(lines[first - 1:node.end_lineno])

    def form(fn: ast.AST) -> str:
        body = fn.body
        if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                and isinstance(body[0].value.value, str):
            fn = copy.copy(fn)
            fn.body = body[1:] or [ast.Pass()]
        return ast.dump(fn)

    out: dict[str, tuple[int, str, str]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            out[node.name] = (node.lineno, form(node), text(node))
        elif isinstance(node, ast.ClassDef):
            head = "\n".join(lines[d.lineno - 1:d.end_lineno] for d in node.decorator_list)
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test"):
                    out[f"{node.name}.{sub.name}"] = (sub.lineno, form(sub), head + "\n" + text(sub))
    return out


def _test_items(repo: Path, base: str, rev: str, files: list[str]) -> list[Item]:
    shape = spec.repo_shape(repo)
    globs = spec.repo_test_globs(repo, shape)
    items: list[Item] = []
    for f in files:
        if not f.endswith(".py") or not validate.matches(f, globs):
            continue
        old = _tests(_git(repo, "show", f"{base}:{f}"))
        if not old:
            continue
        new = _tests(_git(repo, "show", f"{rev}:{f}"))
        for name, (line, shape_old, text_old) in old.items():
            if name not in new:
                items.append({"kind": "test removed", "file": f, "line": line, "detail": f"{name} is gone"})
                continue
            line_new, shape_new, text_new = new[name]
            if len(SKIP.findall(text_new)) > len(SKIP.findall(text_old)):
                items.append({"kind": "test skipped", "file": f, "line": line_new, "detail": f"{name} gains a skip or xfail"})
            elif shape_old != shape_new and not testdiff_neutral.judge(textwrap.dedent(text_old), textwrap.dedent(text_new), f):
                items.append({"kind": "test changed", "file": f, "line": line_new, "detail": f"{name} has a changed body"})
    return items


# ---------------- checks ----------------

def _bare(added: list[tuple[int, str]], new_text: str | None) -> list[tuple[int, str]]:
    """Added lines as (line, text); an entry line of a multi-line list gets its key line in front."""
    if new_text is None:
        return added
    src = new_text.splitlines()
    out = []
    for n, text in added:
        s = text.strip()
        if s and "=" not in s and ":" not in s and not s.startswith(("[", "#", "{", "]", "}")) and n <= len(src):
            for k in range(n - 2, -1, -1):
                if re.match(r"^\s*[\w.-]+\s*[=:]", src[k]):
                    text = src[k].split("=")[0].split(":")[0] + "= " + text
                    break
        out.append((n, text))
    return out


def _value(m: re.Match) -> str:
    return m.group(1).strip().lower()


def _switches(fresh: list[tuple[int, str]], added: list[tuple[int, str]], removed: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Type-check switches (mypy) that are turned off or taken out, as (line, detail)."""
    out = []
    off = set()
    for n, t in fresh:
        m = SWITCH.match(t)
        if (m and m.group(2).lower() == "false") or SWITCH_OFF.match(t):
            out.append((n, f"a check is loosened: {t.strip()}"))
            off.add(m.group(1) if m else "")
    kept = [m.group(1) for _, t in added if (m := SWITCH.match(t)) and m.group(2).lower() == "true"]
    for n, t in removed:
        m = SWITCH.match(t)
        if not m or m.group(2).lower() != "true" or m.group(1) in off:
            continue
        if m.group(1) in kept:
            kept.remove(m.group(1))
        else:
            out.append((n, f"a check is removed: {t.strip()}"))
    return out


def _selected(text: str | None) -> set[str]:
    """The rules ruff selects in a pyproject.toml or ruff.toml."""
    try:
        data = tomllib.loads(text or "")
    except tomllib.TOMLDecodeError:
        return set()
    ruff = (data.get("tool") or {}).get("ruff") or data
    tables = [ruff, ruff.get("lint") or {}]
    return {r for t in tables for key in SELECTS if isinstance(t.get(key), list) for r in t[key] if isinstance(r, str)}


def _narrowed_select(repo: Path, base: str, rev: str, f: str) -> list[Item]:
    if not f.endswith(".toml"):
        return []
    text = _git(repo, "show", f"{rev}:{f}") or ""
    new = _selected(text)
    gone = sorted(r for r in _selected(_git(repo, "show", f"{base}:{f}"))
                  if "ALL" not in new and not any(r.startswith(n) for n in new))
    if not gone:
        return []
    line = next((i for i, t in enumerate(text.splitlines(), 1) if re.match(r"^\s*(?:extend-)?select\s*=", t)), 1)
    return [{"kind": "rule disabled", "file": f, "line": line, "detail": f"no longer selected: {', '.join(gone)}"}]


def _config_items(repo: Path, base: str, rev: str, f: str, added: list[tuple[int, str]],
                  removed: list[tuple[int, str]]) -> list[Item]:
    items: list[Item] = []
    gone = [t.strip() for _, t in removed]
    fresh = []
    for n, t in _bare(added, _git(repo, "show", f"{rev}:{f}")):
        if t.strip() in gone:
            gone.remove(t.strip())
        else:
            fresh.append((n, t))

    def add(kind: str, line: int, detail: str) -> None:
        items.append({"kind": kind, "file": f, "line": line, "detail": detail})

    old_limits = [float(m.group(1)) for _, t in removed for m in COVERAGE.finditer(t)]
    new_limits = [(n, float(m.group(1))) for n, t in added for m in COVERAGE.finditer(t)]
    for i, old in enumerate(old_limits):
        if i >= len(new_limits):
            add("coverage lowered", removed[0][0], f"the coverage limit {old:g} is removed")
        elif new_limits[i][1] < old:
            add("coverage lowered", new_limits[i][0], f"the coverage limit goes from {old:g} to {new_limits[i][1]:g}")
    for n, t in fresh:
        s = t.strip()
        if TEST_EXCLUDED.search(t):
            add("test excluded", n, f"tests are excluded: {s}")
        m = PATH_EXCLUDED.match(t)
        if m and _value(m) not in EMPTY:
            add("path excluded", n, f"a path is excluded: {s}")
        m = RULE_DISABLED.match(t)
        if m and _value(m) not in EMPTY:
            add("rule disabled", n, f"a rule is disabled: {s}")
    items += [{"kind": "rule disabled", "file": f, "line": n, "detail": d} for n, d in _switches(fresh, added, removed)]
    items += _narrowed_select(repo, base, rev, f)
    old_paths = {p for _, t in removed if (m := TESTPATHS.match(t)) for p in re.findall(r"[\w./-]+", m.group(1))}
    for n, t in added:
        m = TESTPATHS.match(t)
        if m and old_paths - set(re.findall(r"[\w./-]+", m.group(1))):
            add("test excluded", n, f"testpaths is narrowed: {t.strip()}")
    return items


def _commands(text: str | None) -> list[str]:
    try:
        scripts = json.loads(text or "")["shell"]["scripts"]
    except (ValueError, KeyError, TypeError):
        return []
    out: list[str] = []
    for value in scripts.values():
        out += [value] if isinstance(value, str) else [c for c in value if isinstance(c, str)]
    return out


def _step_items(repo: Path, base: str, rev: str, f: str, removed: list[tuple[int, str]],
                added: list[tuple[int, str]]) -> list[Item]:
    """A check step that the recipe or the CI script had at `base` and no longer has."""
    if f == "devbox.json":
        old_text = _git(repo, "show", f"{base}:{f}")
        left = _commands(_git(repo, "show", f"{rev}:{f}"))
        lines = (old_text or "").splitlines()
        return [{"kind": "rule disabled", "file": f,
                 "line": next((i for i, ln in enumerate(lines, 1) if c in ln), 1), "detail": f"the step `{c}` is removed"}
                for c in _commands(old_text) if c not in left]
    kept = {t.split()[0] for _, t in added if t.split()}      # a line whose command is still there was edited, not removed
    return [{"kind": "rule disabled", "file": f, "line": n, "detail": f"the step `{t.strip()}` is removed"}
            for n, t in removed if t.strip() and not t.strip().startswith("#") and t.split()[0] not in kept]


def _suppressions(f: str, added: list[tuple[int, str]], removed: list[tuple[int, str]]) -> list[Item]:
    gone = [t.strip() for _, t in removed]
    items = []
    for n, t in added:
        if t.strip() in gone:
            gone.remove(t.strip())
        elif m := SUPPRESSION.search(t):
            items.append({"kind": "rule suppressed", "file": f, "line": n, "detail": f"a suppression is added: {t[m.start():].strip()}"})
    return items


def collect(repo: Path, base: str, rev: str) -> list[Item]:
    repo = Path(repo)
    diff = _parse_diff(_git(repo, "diff", "-U0", "--no-renames", f"{base}..{rev}") or "")
    names = _git(repo, "diff", "--name-only", "--no-renames", f"{base}..{rev}") or ""
    files = sorted(set(names.splitlines()) | set(diff))
    items = _test_items(repo, base, rev, files)
    for f in files:
        added, removed = diff.get(f, ([], []))
        if f in CONFIG_FILES:
            items += _config_items(repo, base, rev, f, added, removed)
            if f in ("devbox.json", "scripts/ci-local.sh"):
                items += _step_items(repo, base, rev, f, removed, added)
        if f.endswith(".py"):
            items += _suppressions(f, added, removed)
    items.sort(key=lambda i: (i["file"], i["line"]))
    return [{"id": f"C{n}", **i} for n, i in enumerate(items, 1)]
