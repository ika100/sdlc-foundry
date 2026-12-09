"""Spec 230: tests added to a frozen Python acceptance test file, and a new test file in the fallback selection.

`judge(old, new, name, active)` returns `"added tests only: <names>[; no assertion changed: <kinds>]"` or None (refused: the
caller keeps today's reason); `judge_new(new, name, active)` returns `"added test file: <names>"` or None. `active` holds
the ids of the active criteria of the judged specs. Design contract 3.
"""
import ast

_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _is_fixture(dec: ast.expr) -> bool:
    target = dec.func if isinstance(dec, ast.Call) else dec
    return (isinstance(target, ast.Name) and target.id == "fixture") or (
        isinstance(target, ast.Attribute) and target.attr == "fixture")


def _autouse(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if not isinstance(node, _DEFS):
            continue
        for dec in node.decorator_list:
            if _is_fixture(dec) and isinstance(dec, ast.Call):
                for kw in dec.keywords:
                    if kw.arg == "autouse" and not (isinstance(kw.value, ast.Constant) and kw.value.value is False):
                        return True
    return False


def _refers_to(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.keyword) and node.arg:
            names.add(node.arg)
        elif isinstance(node, _DEFS):
            names.add(node.name)
        elif isinstance(node, ast.alias):
            names.add((node.asname or node.name).split(".")[0])
            names.add(node.name.split(".")[0])
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.isidentifier():
            names.add(node.value)
    return names


def _defined(tree: ast.AST) -> set[str]:
    return {n.name for n in ast.walk(tree) if isinstance(n, _DEFS)}


def _start(node: ast.AST, lines: list[str]) -> int:
    """First line (1-based) of a definition's block: the comment lines directly above its first decorator or `def`."""
    first = min([node.lineno] + [d.lineno for d in node.decorator_list])
    while first > 1 and lines[first - 2].strip().startswith("#"):
        first -= 1
    return first


def _text(node: ast.AST, lines: list[str]) -> str:
    return "\n".join(lines[_start(node, lines) - 1:node.end_lineno])


def _is_test(node: ast.AST) -> bool:
    return isinstance(node, _FUNCS) and node.name.startswith("test")


def _class_header(cls: ast.ClassDef, lines: list[str]) -> str:
    first = cls.body[0]
    is_doc = isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)
    end = first.end_lineno if is_doc else first.lineno - 1
    return "\n".join(lines[_start(cls, lines) - 1:max(end, cls.lineno)])


def _parse(src: str) -> ast.Module | None:
    try:
        return ast.parse(src)
    except (SyntaxError, ValueError):
        return None


def judge(old: str, new: str, name: str, active: set[str]) -> str | None:
    import spec
    import testdiff_neutral
    if not name.lower().endswith(".py"):
        return None
    old_tree, new_tree = _parse(old), _parse(new)
    if old_tree is None or new_tree is None:
        return None
    lines = new.splitlines()
    old_places = {n.name for n in old_tree.body if isinstance(n, _DEFS)}
    old_classes = {n.name: {m.name for m in n.body if isinstance(m, _DEFS)}
                   for n in old_tree.body if isinstance(n, ast.ClassDef)}
    added: list[tuple[ast.AST, str | None]] = []        # (node, class name when a method of an existing class)
    for node in new_tree.body:
        if isinstance(node, _DEFS) and node.name not in old_places:
            added.append((node, None))
        elif isinstance(node, ast.ClassDef) and node.name in old_classes and node.name.startswith("Test"):
            added.extend((m, node.name) for m in node.body if isinstance(m, _DEFS) and m.name not in old_classes[node.name])
    if not added:
        return None
    taken = _defined(old_tree) | _refers_to(old_tree)
    seen: set[str] = set()
    for node, _ in added:
        if node.name in taken or node.name in seen:
            return None
        seen.add(node.name)
    tests: list[tuple[int, str]] = []
    for node, owner in added:
        block = _text(node, lines)
        if _autouse(node) or spec._SKIPS.search(block):
            return None
        if isinstance(node, ast.ClassDef):
            if not node.name.startswith("Test"):
                continue
            header = _class_header(node, lines)
            for m in node.body:
                if _is_test(m):
                    if not set(spec.AC_ANY.findall(_text(m, lines) + "\n" + header)) & active:
                        return None
                    tests.append((m.lineno, f"{node.name}::{m.name}"))
        elif _is_test(node):
            if not set(spec.AC_ANY.findall(block)) & active:
                return None
            tests.append((node.lineno, f"{owner}::{node.name}" if owner else node.name))
    if not tests:
        return None
    drop: set[int] = set()
    for node, _ in added:
        drop.update(range(_start(node, lines), node.end_lineno + 1))
    remainder = "\n".join(ln for i, ln in enumerate(lines, 1) if i not in drop) + "\n"
    rem_tree = _parse(remainder)
    if rem_tree is None:
        return None
    label = "added tests only: " + ", ".join(n for _, n in sorted(tests))
    try:
        (pa, ca), (pb, cb) = testdiff_neutral._py_parts(old), testdiff_neutral._py_parts(remainder)
    except Exception:       # tokenize errors; the caller keeps its old reason
        return None
    if ast.dump(old_tree) == ast.dump(rem_tree) and pa["comments"] == pb["comments"] and pa["directives"] == pb["directives"]:
        return label
    verdict = testdiff_neutral.judge(old, remainder, name)
    return f"{label}; {verdict}" if verdict else None


def judge_new(new: str, name: str, active: set[str]) -> str | None:
    import spec
    if not name.lower().endswith(".py"):
        return None
    tree = _parse(new)
    if tree is None or _autouse(tree):
        return None
    tests: list[tuple[int, str]] = []
    for node in tree.body:
        if _is_test(node):
            tests.append((node.lineno, node.name))
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            tests.extend((m.lineno, f"{node.name}::{m.name}") for m in node.body if _is_test(m))
    if not tests or not set(spec.AC_ANY.findall(new)) & active:
        return None
    return "added test file: " + ", ".join(n for _, n in sorted(tests))

