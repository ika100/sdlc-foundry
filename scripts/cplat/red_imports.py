"""#1383: an acceptance test (or a local helper it imports) whose relative import can never resolve is a test error.

Journey 40: `tests/support/tasks.ts` had `load(path)` run `import(path)`, and the tests called `load("../app/page")`. The
import resolves against the helper's folder (`tests/support/`), so it pointed at `tests/app/page`, which no task ever
creates; the helper turned the failure into "module … is missing", which looks like a valid red failure, and the tests were
frozen. A missing module the feature will create is a valid red; one that cannot be created is not.

The rule for a relative import whose target does not exist (no file, no file with a code extension, no index file):
- outside the repository → test error;
- a plan task of a judged spec lists the target (file, extension-less file, directory or glob) → valid red;
- under a test root (`tests/`, the first part of a test glob) → test error: no task writes test code after the freeze;
- the same path exists or is planned elsewhere ("did you mean") → test error;
- otherwise valid red (the feature may create it).

Followed: static `import … from`, `import "…"`, `import("…")`, `require("…")`, `vi.mock`/`jest.mock` in TS/JS, relative
`from .x import y` in Python, and a helper function that runs `import(<its parameter>)` called with a relative literal
(resolved against the helper's folder, as the runtime does). Local helpers reached by a relative import are checked too.
"""
from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass
from pathlib import Path

JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
_JS_STATIC = re.compile(
    r"""(?:\bfrom\s*|\bimport\s*|\bimport\s*\(\s*(?:/\*.*?\*/\s*)?|\brequire\s*\(\s*|\b(?:vi|jest)\.(?:mock|doMock)\s*\(\s*)"""
    r"""(['"`])(\.{1,2}/[^'"`$\n]*)\1""")
_JS_FUNC = re.compile(r"(?:\bfunction\s+(\w+)\s*(?:<[^\n]*?>)?\s*\(\s*(\w+)"
                      r"|\b(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?\(\s*(\w+))")
_PY_REL = re.compile(r"^[ \t]*from[ \t]+(\.+)(\w[\w.]*)[ \t]+import\b", re.M)    # `from . import x` names no module path


@dataclass(frozen=True)
class Broken:
    file: str          # the repo-relative file with the import
    spec: str          # the specifier as written
    target: str        # where it resolves (repo-relative, or the absolute path outside the repo)
    why: str           # the test-error text after `test error — `

    def line(self) -> str:
        return f"{self.file}: test error — {self.why}"


def _exists_js(p: Path) -> bool:
    if p.is_file():
        return True
    if any(p.with_name(p.name + e).is_file() for e in JS_EXT + (".json",)):
        return True
    return p.is_dir() and any((p / f"index{e}").is_file() for e in JS_EXT)


def _exists_py(p: Path) -> bool:
    return p.with_name(p.name + ".py").is_file() or p.is_dir()      # a module, a package or a namespace package


def _planned(rel: str, plan: list[str]) -> bool:
    stem = os.path.splitext(rel)[0]
    for e in plan:
        e = e.strip()
        if not e:
            continue
        if e.endswith("/") and (rel + "/").startswith(e):
            return True
        if any(c in e for c in "*?[") and (fnmatch.fnmatch(rel, e) or any(fnmatch.fnmatch(rel + x, e) for x in JS_EXT + (".py",))):
            return True
        es = os.path.splitext(e)[0]
        if e == rel or es == rel or es == stem or es == rel + "/index" or e.rstrip("/") == rel:
            return True
    return False


def plan_files(root: Path) -> list[str]:
    import spec
    out: list[str] = []
    try:
        for s in spec.judged_specs(root):
            for t in (s.plan[0].get("tasks") or []) if s.plan else []:
                out += [str(f) for f in (t.get("files") or [])] if isinstance(t, dict) else []
    except Exception:  # noqa: BLE001  (a plan that cannot be read names nothing)
        pass
    return out


def _known(root: Path, plan: list[str]) -> list[str]:
    """Repo files (tracked or not, outside ignored folders) and planned files, extension-less, for 'did you mean'."""
    import spec
    names: set[str] = set()
    for dirpath, dirs, files in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "dist", "build", "out", "target")
                   and not spec._ignored(rel_dir / d)]
        for f in files:
            names.add(os.path.splitext((rel_dir / f).as_posix())[0])
    names |= {os.path.splitext(e.strip().rstrip("/"))[0] for e in plan if e.strip() and not any(c in e for c in "*?[")}
    return sorted(names)


def _suggest(rel: str, known: list[str], test_roots: set[str]) -> str | None:
    """The known path outside the test roots whose tail matches the longest tail of `rel` (at least the file name)."""
    parts = os.path.splitext(rel)[0].split("/")
    for n in range(len(parts) - 1, 0, -1):
        tail = "/".join(parts[-n:])
        hits = [k for k in known if (k == tail or k.endswith("/" + tail)) and k.split("/", 1)[0] not in test_roots
                and k != os.path.splitext(rel)[0]]
        if len(hits) == 1:
            return hits[0]
    return None


class _Checker:
    def __init__(self, root: Path, test_roots: set[str]):
        self.root = root.resolve()
        self.test_roots = test_roots
        self.plan = plan_files(self.root)
        self._known: list[str] | None = None
        self.out: list[Broken] = []
        self.seen: set[Path] = set()

    def known(self) -> list[str]:
        if self._known is None:
            self._known = _known(self.root, self.plan)
        return self._known

    def rel(self, p: Path) -> str | None:
        try:
            return p.resolve().relative_to(self.root).as_posix() if p.is_absolute() else p.as_posix()
        except ValueError:
            return None

    def judge(self, src: Path, spec_text: str, base: Path, exists, note: str = "", target: str | None = None) -> Path | None:
        """Record a broken import of `src`; returns the existing target to follow, else None."""
        target = Path(os.path.normpath(base / (target or spec_text)))
        if exists(target):
            return target
        here = self.rel(src) or str(src)
        rel = self.rel(target)
        if rel is None or rel.startswith(".."):
            self.out.append(Broken(here, spec_text, str(target), f"import '{spec_text}'{note} resolves to {target}, outside "
                                   "the repository, so it can never exist"))
            return None
        if _planned(rel, self.plan):
            return None
        hint = _suggest(rel, self.known(), self.test_roots)
        if rel.split("/", 1)[0] in self.test_roots or hint:
            fix = ""
            if hint:
                want = os.path.relpath(self.root / hint, base).replace(os.sep, "/")
                fix = f"; did you mean '{want if want.startswith('.') else './' + want}' ({hint})?"
            self.out.append(Broken(here, spec_text, rel, f"import '{spec_text}'{note} resolves to {rel}, which does not exist "
                                   f"and no plan task creates it{fix}"))
        return None

    # -- TS/JS --
    def js(self, path: Path) -> None:
        if path in self.seen or not path.is_file():
            return
        self.seen.add(path)
        text = path.read_text(errors="ignore")
        follow: list[Path] = []
        for m in _JS_STATIC.finditer(text):
            if (t := self.judge(path, m.group(2), path.parent, _exists_js)) is not None:
                follow.append(t)
        for t in follow:
            f = t if t.is_file() else next((t.with_name(t.name + e) for e in JS_EXT if t.with_name(t.name + e).is_file()),
                                           next((t / f"index{e}" for e in JS_EXT if (t / f"index{e}").is_file()), None))
            if f is not None and f.suffix in JS_EXT and self.rel(f) and "node_modules" not in f.parts:
                self.js(f)
                self.calls(path, text, f)

    def calls(self, caller: Path, caller_text: str, helper: Path) -> None:
        """A helper function that runs `import(<its parameter>)`, called from `caller` with a relative literal."""
        htext = helper.read_text(errors="ignore")
        for m in _JS_FUNC.finditer(htext):
            name, param = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            body = htext[m.end():m.end() + 1500]
            nxt = _JS_FUNC.search(body)
            body = body[:nxt.start()] if nxt else body
            if not re.search(rf"\bimport\s*\(\s*(?:/\*.*?\*/\s*)?{re.escape(param)}\s*\)", body):
                continue
            for c in re.finditer(rf"\b{re.escape(name)}\b[^;\n]*?\(\s*(['\"`])(\.{{1,2}}/[^'\"`$\n]*)\1\s*[,)]", caller_text):
                self.judge(caller, c.group(2), helper.parent, _exists_js,
                           note=f" (run by {name}() in {self.rel(helper)}, so against its folder)")

    # -- Python --
    def py(self, path: Path) -> None:
        if path in self.seen or not path.is_file():
            return
        self.seen.add(path)
        for m in _PY_REL.finditer(path.read_text(errors="ignore")):
            base = path.parent
            for _ in range(len(m.group(1)) - 1):
                base = base.parent
            t = self.judge(path, m.group(1) + m.group(2), base, _exists_py, target=m.group(2).replace(".", "/"))
            if t is not None and (f := t.with_name(t.name + ".py")).is_file():
                self.py(f)


def broken(root: Path, files: list[str], test_globs: list[str]) -> list[Broken]:
    """The broken relative imports of the acceptance test `files` (repo-relative) and the local helpers they import."""
    roots = {g.split("/", 1)[0] for g in test_globs if "/" in g and not re.search(r"[*?\[]", g.split("/", 1)[0])}
    ch = _Checker(root, roots)
    for f in sorted(set(files)):
        p = ch.root / f
        if p.suffix in JS_EXT:
            ch.js(p)
        elif p.suffix == ".py":
            ch.py(p)
    seen: set[tuple[str, str]] = set()
    out = []
    for b in ch.out:
        if (b.file, b.spec) not in seen:
            seen.add((b.file, b.spec))
            out.append(b)
    return out


def for_spec(root: Path, sp) -> list[Broken]:
    import spec
    globs = spec.repo_test_globs(root, spec.spec_shape(sp, spec.repo_shape(root)))
    trace = spec.trace(root, sp, globs)
    return broken(root, sorted({f for fs in trace.values() for f in fs}), globs)
