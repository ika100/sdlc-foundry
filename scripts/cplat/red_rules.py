"""The repo's test-file rules over the acceptance tests a build changed, before they freeze (spec 240).

  red_rules.findings(root) -> [Finding]       # platform shape only; [] in every other shape

`cplat component build tests <spec> --red` prints one `rules: <rule> <file>:<line>: <fix>` line per finding and an
`on escalation:` line naming them; `cplat component build reviewed` refuses while one remains. Only the four test-file
rules of `cplat platform rules check` run (no register, prompt, byte or link check), only over the Python test files
that `git diff` lists as added or modified since the merge base with main, and only `git` is started.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import changelogpins
import core
import promptpins
import spec as specmod

RULES = ("sentence-pin", "short-interface", "stray-interface", "changelog-glob")
FIXES = {
    "sentence-pin": promptpins.PIN_MESSAGE,
    "short-interface": "give the `# interface:` reason 3 or more words",
    "stray-interface": "remove the mark, because no literal on that line or the line below occurs in a prompt",
    "changelog-glob": changelogpins.MESSAGE,
}


@dataclass(frozen=True)
class Finding:
    rule: str
    file: str
    line: int

    def text(self) -> str:
        return f"rules: {self.rule} {self.file}:{self.line}: {FIXES[self.rule]}"

    def name(self) -> str:
        return f"{self.rule} {self.file}:{self.line}"


def _git(root: Path, *args: str) -> tuple[int, str]:
    proc = core.run(["git", "-C", str(root), *args], check=False)
    return proc.returncode, proc.stdout.strip()


def base(root: Path) -> str | None:
    """The merge base of main (else origin/main) and HEAD; None when neither exists."""
    for ref in ("main", "origin/main"):
        code, out = _git(root, "merge-base", ref, "HEAD")
        if code == 0 and out:
            return out
    return None


def changed_tests(root: Path) -> list[str]:
    """Python files under tests/ that the build added or modified since its base."""
    sha = base(root)
    if not sha:
        return []
    code, out = _git(root, "diff", "--no-renames", "--diff-filter=AM", "--name-only", sha, "HEAD")
    if code != 0:
        return []
    return sorted(f for f in out.splitlines() if f.startswith("tests/") and f.endswith(".py"))


def findings(root: Path, files: list[str] | None = None) -> list[Finding]:
    root = Path(root)
    if specmod.repo_shape(root) != "platform":
        return []
    names = changed_tests(root) if files is None else files
    names = [f for f in names if f.startswith("tests/") and f.endswith(".py") and (root / f).is_file()]
    if not names:
        return []
    found = {Finding(kind, file, line) for kind, file, line, _, _ in promptpins.scan(root, names).failures}
    found |= {Finding("changelog-glob", file, line) for file, line, _ in changelogpins.scan(root, names)}
    return sorted(found, key=lambda f: (f.file, f.line, f.rule))


def escalation_line(found: list[Finding]) -> str | None:
    if not found:
        return None
    return "on escalation: rules findings after 2 tester rounds: " + "; ".join(f.name() for f in found)
