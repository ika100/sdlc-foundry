"""The PR title rule and the spec rule, shared by CI and the local checks (spec 126, AC-126.11/13/14).

Standard library only: `scripts/check-pr-title.py` and `scripts/check-spec-required.py` load this file by path in CI,
where nothing else of the platform is installed.
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
from pathlib import Path

TITLE_PATTERN = r"^(feat|fix|docs|style|refactor|perf|test|chore|ci|build|revert)(\(.+\))?!?: .{1,72}$"   # the pr-title job's pattern
MAX_SUBJECT = 72
NO_SPEC = "no-spec"
# A closing reference starts a line (`Closes #5`, `- Fixes: #5`), as the platform writes them; a mention inside a sentence
# ("which fixes #260") is not one (#283). CI asks GitHub which issues the PR closes and passes them as `closing`.
CLOSES = re.compile(r"^[ \t]*(?:[-*][ \t]+)?(close[sd]?|fix(e[sd])?|resolve[sd]?):?[ \t]+#\d+", re.I | re.M)
CODE = ("scripts/", "plugins/", "templates/")

_TYPES = "feat|fix|docs|style|refactor|perf|test|chore|ci|build|revert"
_SPLIT = re.compile(rf"^({_TYPES})(?:\(([^()]+)\))?(!)?: (.*)$", re.S)
_TRAIL = re.compile(r"\s+[-—–:;,.]+$")   # a separator left standing alone at the cut


def title_error(title: str) -> str | None:
    """None when the title passes the pr-title job, else the message CI prints after `ERROR: `."""
    if re.match(TITLE_PATTERN, title):
        return None
    return f"PR title does not follow Conventional Commits.\n  Got:     {title}\n  Pattern: type(scope): description (≤72 chars)"


def _fits(subject: str) -> bool:
    return 1 <= len(subject) <= MAX_SUBJECT and len(subject.encode()) <= MAX_SUBJECT


def fit(title: str) -> str:
    """A title the platform builds, shortened to 72 characters and 72 UTF-8 bytes of subject. ValueError when it has no type."""
    m = _SPLIT.match(title)
    if not m:
        raise ValueError(f"not a Conventional Commits title: {title!r}")
    kind, scope, bang, subject = m.groups()
    subject = " ".join(subject.split())
    if not subject:
        raise ValueError(f"title without a subject: {title!r}")
    if not _fits(subject):
        for k in range(len(subject), -1, -1):
            cut = _TRAIL.sub("", subject[:k].rstrip()).rstrip() + "..."
            if _fits(cut):
                subject = cut
                break
    return f"{kind}{f'({scope})' if scope else ''}{bang or ''}: {subject}"


def spec_error(body: str, labels: list[str], files: list[str], closing: list[int] | None = None) -> str | None:
    """None when the PR is fine, else the error message. `closing`: the issues GitHub says the PR closes, when known."""
    closes = bool(closing) if closing is not None else bool(CLOSES.search(body or ""))
    if NO_SPEC in labels or not closes:
        return None
    code = [f for f in files if f.startswith(CODE)]
    if not code or any(f.startswith("docs/specs/") for f in files):
        return None
    return (f"this PR closes an issue and changes {len(code)} platform file(s) ({', '.join(code[:3])}{' …' if len(code) > 3 else ''}) "
            "but no spec under docs/specs/. Write one with /component:spec (CLAUDE.md: platform changes start with a spec), "
            "or add the label `no-spec` for a one-line fix or docs.")


def changed_files(repo, base: str, head: str = "HEAD") -> list[str]:
    """The files `git diff --name-only <base>...<head>` lists in `repo`."""
    out = subprocess.run(["git", "diff", "--name-only", f"{base}...{head}"], cwd=repo, capture_output=True, text=True, check=True)
    return out.stdout.splitlines()


DOCS_PLACEHOLDER = "<reason>"
BREAKING_FRAGMENT = re.compile(r"^docs/changelog\.d/[^/]+\.breaking\.md$")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_DOCS_LINE = re.compile(r"^[ \t]*docs:[ \t]*none,[ \t]*(?P<reason>.*?)[ \t]*$", re.I | re.M)


def docs_reason(body: str) -> str | None:
    """The reason of the first valid `Docs: none, <reason>` line outside HTML comments, else None."""
    text = _COMMENT.sub("", body or "").split("<!--", 1)[0]
    for m in _DOCS_LINE.finditer(text):
        reason = m.group("reason")
        if reason and reason != DOCS_PLACEHOLDER:
            return reason
    return None


def with_docs_line(body: str, reason: str) -> str:
    """The body with one `Docs: none, <reason>` line added; unchanged when it already has a valid one."""
    reason = " ".join((reason or "").split())
    if not reason or reason == DOCS_PLACEHOLDER:
        raise ValueError("--docs-none needs a reason")
    if docs_reason(body) is not None:
        return body
    return f"{(body or '').rstrip(chr(10))}\n\nDocs: none, {reason}\n"


def docs_scope(title: str, files: list[str], added: list[str]) -> str | None:
    """`feat`, `breaking` or None: whether the docs rule applies to this PR."""
    m = _SPLIT.match(title or "")
    if not m or m.group(1) == "revert" or not any(f.startswith(CODE) for f in files):
        return None
    if m.group(1) == "feat":
        return "feat"
    if m.group(3) or any(BREAKING_FRAGMENT.match(f) for f in added):
        return "breaking"
    return None


def reader_paths(repo) -> set[str] | None:
    """The reader pages as POSIX paths relative to `repo`; None without the sync config that defines them."""
    root = Path(repo)
    if not (root / "site" / "scripts" / "sync-docs.mjs").is_file():
        return None
    path = Path(__file__).resolve().parent / "readerpages.py"
    spec = importlib.util.spec_from_file_location("_readerpages_by_path", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {p.relative_to(root).as_posix() for p in mod.reader_pages(root)}


def added_files(repo, base: str, head: str = "HEAD") -> list[str]:
    """The files `git diff --name-only --diff-filter=A <base>...<head>` lists in `repo`."""
    out = subprocess.run(["git", "diff", "--name-only", "--diff-filter=A", f"{base}...{head}"], cwd=repo,
                         capture_output=True, text=True, check=True)
    return out.stdout.splitlines()


def docs_error(title: str, body: str, files: list[str], added: list[str], readers: set[str] | None) -> str | None:
    """None when the docs rule is satisfied or does not apply, else the one-line message (starts with `docs:`)."""
    if readers is None:
        return None
    scope = docs_scope(title, files, added)
    if scope is None or any(f in readers for f in files) or docs_reason(body) is not None:
        return None
    code = [f for f in files if f.startswith(CODE)]
    return (f"docs: this {scope} PR changes {len(code)} platform file(s) ({', '.join(code[:3])}{' …' if len(code) > 3 else ''}) "
            "but no reader page: change a reader page (README.md, a guide under docs/ or a site page) that describes it, "
            "or add the line `Docs: none, <reason>` to the PR description")
