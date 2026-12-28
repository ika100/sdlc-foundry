"""Spec 230: tests added to a frozen Python acceptance test file, and a new test file in the fallback selection.

`judge(old, new, name, active)` returns `"added tests only: <names>[; no assertion changed: <kinds>]"` or None (refused: the
caller keeps today's reason); `judge_new(new, name, active)` returns `"added test file: <names>"` or None. `active` holds
the ids of the active criteria of the judged specs. Design contract 3.
"""
import ast
import difflib
import re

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
    if name.lower().endswith(_JS_EXT):                  # AC-230.7
        return judge_js(old, new, name, active)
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


# ---------------- AC-230.7: added test(...) / it(...) calls in a frozen TypeScript or JavaScript file ----------------
# A small lexer (strings, template literals, regular expressions and comments are single tokens, so brackets inside them
# count for nothing). Anything it cannot read, or that is not clearly a whole call, is refused: the caller keeps its reason.

_JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mts", ".mjs")
_ID = re.compile(r"(?:[^\W\d]|\$)[\w$]*")
_NUM = re.compile(r"[0-9][\w.]*")
_REGEX_AFTER_WORD = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "else", "do", "yield", "await"}
_DESCRIBE_HEADS = {"describe", "test.describe"}
_MODIFIERS = {"skip", "only", "fixme", "todo", "fail", "slow"}
_PREFIXED = {"xit", "xtest", "xdescribe", "fit", "fdescribe", "ftest"}
_HOOKS = {"beforeEach", "afterEach", "beforeAll", "afterAll"}
_DIRECTIVE = re.compile(r"@ts-|eslint|istanbul|c8 |prettier|@jest|@vitest|@jsx|@vite", re.I)
_OPEN, _CLOSE = "({[", ")}]"
Tok = tuple[str, str, int, int]


def _skip_string(src: str, i: int) -> int:
    j = i + 1
    while j < len(src):
        c = src[j]
        if c == "\\":
            j += 2
        elif c == src[i]:
            return j + 1
        elif c == "\n":
            break
        else:
            j += 1
    raise ValueError("unterminated string")


def _skip_template(src: str, i: int) -> int:
    j = i + 1
    while j < len(src):
        c = src[j]
        if c == "\\":
            j += 2
        elif c == "`":
            return j + 1
        elif c == "$" and src[j + 1:j + 2] == "{":
            j = _skip_braces(src, j + 1)
        else:
            j += 1
    raise ValueError("unterminated template")


def _skip_braces(src: str, i: int) -> int:
    """`i` at the `{` of a template substitution; returns the index after its matching `}`."""
    depth, j = 0, i
    while j < len(src):
        c = src[j]
        if c in "'\"":
            j = _skip_string(src, j)
            continue
        if c == "`":
            j = _skip_template(src, j)
            continue
        if c == "/" and src[j + 1:j + 2] in ("/", "*"):
            raise ValueError("comment inside a template substitution")
        depth += (c == "{") - (c == "}")
        j += 1
        if depth == 0:
            return j
    raise ValueError("unterminated substitution")


def _skip_regex(src: str, i: int) -> int:
    j, in_class = i + 1, False
    while j < len(src) and src[j] != "\n":
        c = src[j]
        if c == "\\":
            j += 1
        elif c == "[":
            in_class = True
        elif c == "]":
            in_class = False
        elif c == "/" and not in_class:
            j += 1
            while j < len(src) and (src[j].isalnum() or src[j] == "_"):
                j += 1
            return j
        j += 1
    raise ValueError("unterminated regular expression")


def _lex(src: str) -> tuple[list[Tok], list[tuple[int, int, str]]]:
    """Tokens `(kind, text, start, end)`, kind id/num/str/tmpl/re/p, and the comments `(start, end, text)`."""
    toks: list[Tok] = []
    comments: list[tuple[int, int, str]] = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c.isspace():
            i += 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            comments.append((i, j, src[i:j]))
            i = j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            if j < 0:
                raise ValueError("unterminated comment")
            comments.append((i, j + 2, src[i:j + 2]))
            i = j + 2
        elif c in "'\"`":
            j = _skip_string(src, i) if c != "`" else _skip_template(src, i)
            body = src[i + 1:j - 1]
            toks.append(("tmpl" if "${" in body and c == "`" else "str", body, i, j))
            i = j
        elif c == "/":
            prev = toks[-1] if toks else None
            if prev is None or (prev[0] == "p" and prev[1] not in ")]}") or (prev[0] == "id" and prev[1] in _REGEX_AFTER_WORD):
                j = _skip_regex(src, i)
                toks.append(("re", src[i:j], i, j))
                i = j
            elif prev[1] == "}":
                raise ValueError("a slash after a closing brace is ambiguous")
            else:
                toks.append(("p", "/", i, i + 1))
                i += 1
        elif c.isdigit():
            m = _NUM.match(src, i)
            toks.append(("num", m.group(0), i, m.end()))
            i = m.end()
        else:
            m = _ID.match(src, i)
            end = m.end() if m else i + 1
            toks.append(("id" if m else "p", src[i:end], i, end))
            i = end
    return toks, comments


def _pairs(toks: list[Tok]) -> dict[int, int]:
    pairs: dict[int, int] = {}
    stack: list[int] = []
    for k, (kind, text, _, _) in enumerate(toks):
        if kind != "p":
            continue
        if text in _OPEN:
            stack.append(k)
        elif text in _CLOSE:
            if not stack or _OPEN.index(toks[stack[-1]][1]) != _CLOSE.index(text):
                raise ValueError("unbalanced brackets")
            pairs[stack.pop()] = k
    if stack:
        raise ValueError("unbalanced brackets")
    return pairs


def _head(toks: list[Tok], k: int) -> str:
    """The member chain written just before token `k` (`test.describe` before `(`)."""
    parts: list[str] = []
    j = k - 1
    while j >= 0 and toks[j][0] == "id":
        parts.insert(0, toks[j][1])
        if j >= 1 and toks[j - 1][:2] == ("p", "."):
            j -= 2
        else:
            break
    return ".".join(parts)


def _context(toks: list[Tok], upto: int) -> list[tuple[str, str]]:
    stack: list[tuple[str, str]] = []
    for k in range(upto):
        kind, text, _, _ = toks[k]
        if kind == "p" and text in _OPEN:
            stack.append((text, _head(toks, k) if text == "(" else ""))
        elif kind == "p" and text in _CLOSE:
            stack.pop()
    return stack


def _body_ok(toks: list[Tok], lo: int, hi: int) -> bool:
    """No modifier, hook or nested test call in the body of an added test."""
    for k in range(lo, hi):
        kind, text, _, _ = toks[k]
        if kind != "id":
            continue
        after = toks[k + 1][1] if k + 1 < len(toks) else ""
        before = toks[k - 1][1] if k else ""
        if text in _HOOKS or text in _PREFIXED or text == "describe":
            return False
        if text in ("before", "after") and after == "(":
            return False
        if text in _MODIFIERS and before == ".":
            return False
        if text in ("test", "it") and not (after == "." and k + 2 < len(toks) and toks[k + 2][1] in ("step", "info")):
            return False
    return True


def _block(new: str, toks: list[Tok], comments: list[tuple[int, int, str]], pairs: dict[int, int],
           cs: int, ce: int, active: set[str]) -> list[str] | None:
    """Titles of the whole calls in new[cs:ce], or None when it is not only whole test calls and imports."""
    import spec
    if any(t[2] < ce and t[3] > cs and not (t[2] >= cs and t[3] <= ce) for t in toks):
        return None
    for s, e, text in comments:
        if s < ce and e > cs and (not (s >= cs and e <= ce) or _DIRECTIVE.search(text)):
            return None
    inside = [k for k, t in enumerate(toks) if t[2] >= cs and t[3] <= ce]
    if not inside:
        return []
    first, last = inside[0], inside[-1]
    ctx = _context(toks, first)
    top = not ctx
    if not top and not (len(ctx) == 2 and ctx[0][0] == "(" and ctx[0][1] in _DESCRIBE_HEADS and ctx[1][0] == "{"):
        return None
    prev = toks[first - 1][1] if first else ";"
    if prev not in (";", "}", ")") and not (prev == "{" and not top):
        return None
    if last + 1 < len(toks):
        nxt = toks[last + 1]
        if not (nxt[1] == "}" or (nxt[0] == "id" and nxt[1] not in ("in", "instanceof", "of", "as", "satisfies"))):
            return None
    names: list[str] = []
    i, unit_from = first, cs
    while i <= last:
        kind, text, _, _ = toks[i]
        if kind == "id" and text == "import" and top:
            k = next((k for k in range(i + 1, last + 1) if toks[k][0] == "str" and toks[k - 1][1] == "from"), None)
            if k is None or any(t[0] not in ("id", "p") or (t[0] == "p" and t[1] not in "{},*") for t in toks[i + 1:k - 1]):
                return None
            i = k + 1
            if i <= last and toks[i][1] == ";":
                i += 1
            unit_from = toks[i - 1][3]
        elif kind == "id" and text in ("test", "it") and i + 3 <= last and toks[i + 1][:2] == ("p", "("):
            close = pairs[i + 1]
            title, comma = toks[i + 2], toks[i + 3]
            if close > last or title[0] != "str" or "\\" in title[1] or comma[1] != "," or not _body_ok(toks, i + 4, close):
                return None
            if close + 1 <= last and toks[close + 1][1] == ";":
                close += 1
            end = toks[close][3]
            if not set(spec.AC_ANY.findall(new[unit_from:end])) & active:
                return None
            names.append(title[1])
            i, unit_from = close + 1, end
        else:
            return None
    return names


def _slides(lines: list[str], a: int, b: int) -> list[tuple[int, int]]:
    """Every position of an inserted block that leaves the same remainder (identical lines let it slide)."""
    n, out = b - a, [(a, b)]
    k = a
    while k > 0 and lines[k - 1] == lines[k - 1 + n]:
        k -= 1
        out.append((k, k + n))
    k = a
    while k + n < len(lines) and lines[k] == lines[k + n]:
        k += 1
        out.append((k, k + n))
    return out


def judge_js(old: str, new: str, name: str, active: set[str]) -> str | None:
    if not name.lower().endswith(_JS_EXT) or old.endswith("\n") != new.endswith("\n"):
        return None
    try:
        otoks, _ = _lex(old)
        ntoks, ncom = _lex(new)
        _pairs(otoks)
        npairs = _pairs(ntoks)
    except ValueError:
        return None
    olines, nlines = old.splitlines(), new.splitlines()
    blocks: list[tuple[int, int]] = []
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, olines, nlines, autojunk=False).get_opcodes():
        if tag == "insert":
            blocks.append((j1, j2))
        elif tag != "equal":
            return None
    if not blocks:
        return None
    starts, pos = [], 0
    for ln in new.splitlines(keepends=True):
        starts.append(pos)
        pos += len(ln)
    starts.append(pos)
    names: list[str] = []
    for a, b in blocks:
        got = None
        for ca, cb in _slides(nlines, a, b):
            try:
                got = _block(new, ntoks, ncom, npairs, starts[ca], starts[cb], active)
            except (ValueError, IndexError):
                got = None
            if got is not None:
                break
        if got is None:
            return None
        names.extend(got)
    taken = {t[1] for t in otoks if t[0] in ("str", "tmpl")}
    if not names or len(set(names)) != len(names) or any(n in taken for n in names):
        return None
    return "added tests only: " + ", ".join(names)

