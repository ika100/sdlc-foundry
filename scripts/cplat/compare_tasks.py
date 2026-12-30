"""Spec 291: the candidate tasks of a comparison, their statements, hashes and prompts per setup.

  load(name=None) -> list[Task]      the candidates of benchmark/compare/tasks.json, checked
  statement_sha / hidden_tests_sha   first 12 hex chars of a sha256
  permissions_sha(rules)             the same over canonical JSON
  common(task), prompts(task, setup, number), spec_text(task, number, slug, shape), next_number(clone)
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import compare_neutral
import core
from core import PlatformError

COMPARE = core.PLATFORM_ROOT / "scripts" / "cplat" / "benchmark" / "compare"
TASKS = COMPARE / "tasks.json"

PR_INSTRUCTION = ("When the change is complete, commit it on a new branch, push the branch and open a pull request against main "
                  "in this repository. Stop once the pull request is open.")
SECTIONS = ["## Problem", "## Acceptance criteria", "## Out of scope"]
FOUNDRY_WORDS = ("spec", "plan", "adr", "cplat", "foundry")
SLASH_RE = re.compile(r"(?:^|\s)(/[\w-]+:[\w-]+)")
AGENT_RE = re.compile(r"\b([\w-]+:[\w-]*(?:agent|coder|reviewer|architect|tester))\b", re.IGNORECASE)


@dataclass
class Task:
    name: str
    kind: str
    sample: dict
    statement: Path
    hidden_tests: Path
    reference: Path
    test_command: list[str]
    adoption: Path | None = None
    limits: dict = field(default_factory=dict)


def _path(raw: str) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    return core.PLATFORM_ROOT / p if raw.startswith("scripts/") else COMPARE / p


def check_statement(name: str, text: str) -> None:
    """Refuses a statement outside the format or with a foundry term, naming the word."""
    heads = [ln for ln in text.splitlines() if ln.startswith("#")]
    if not heads or not heads[0].startswith("# ") or heads[1:] != SECTIONS:
        raise PlatformError(f"statement of {name} is outside the format: # <title>, {', '.join(SECTIONS)}")
    body = text.split("## Acceptance criteria", 1)[1].split("## Out of scope", 1)[0]
    if not any(ln.startswith("- ") for ln in body.splitlines()):
        raise PlatformError(f"statement of {name} has no criterion bullet")
    for rx, what in ((SLASH_RE, "slash command"), (AGENT_RE, "agent name")):
        m = rx.search(text)
        if m:
            raise PlatformError(f'statement of {name} contains a {what} "{m.group(1)}"')
    for word in FOUNDRY_WORDS:
        if re.search(rf"(?<![A-Za-z]){word}s?(?![A-Za-z])", text, re.IGNORECASE):
            raise PlatformError(f'statement of {name} contains the word "{word}"')
    if re.search(r"AC-", text, re.IGNORECASE):
        raise PlatformError(f'statement of {name} contains "AC-"')
    found = compare_neutral.hits("statement", text, name, statement=True)
    if found:
        raise PlatformError(found[0])


def load(name: str | None = None) -> list[Task]:
    data = json.loads(Path(TASKS).read_text())
    limits = data.get("limits", {})
    entries = data["candidates"]
    if name is not None:
        entries = [c for c in entries if c["name"] == name]
        if not entries:
            names = ", ".join(c["name"] for c in data["candidates"])
            raise PlatformError(f"unknown task {name}; candidates: {names}")
    out: list[Task] = []
    for c in entries:
        statement = _path(c["statement"])
        if not statement.is_file():
            raise PlatformError(f"statement of {c['name']} is missing: {statement}")
        check_statement(c["name"], statement.read_text())
        out.append(Task(name=c["name"], kind=c["kind"], sample=c["sample"], statement=statement,
                        hidden_tests=_path(c["hidden_tests"]), reference=_path(c["reference"]),
                        test_command=list(c["test_command"]),
                        adoption=_path(c["adoption"]) if c.get("adoption") else None, limits=limits))
    return out


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def statement_sha(task: Task) -> str:
    return _sha(task.statement.read_bytes())


def hidden_tests_sha(task: Task) -> str:
    root = task.hidden_tests
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
    h = hashlib.sha256()
    for p in files:
        h.update(p.relative_to(root).as_posix().encode() if root.is_dir() else p.name.encode())
        h.update(b"\0")
        h.update(p.read_bytes())
        h.update(b"\0")
    return h.hexdigest()[:12]


def permissions_sha(rules: dict) -> str:
    return _sha(json.dumps(rules, sort_keys=True, separators=(",", ":")).encode())


def common(task: Task) -> str:
    return task.statement.read_text().strip() + "\n\n" + PR_INSTRUCTION


def prompts(task: Task, setup: str, number: int) -> list[tuple[str, str]]:
    text = common(task)
    if setup == "full":
        return [("plan", f"/component:plan {number}\n\n{text}"), ("build", f"/component:build {number}")]
    return [("session", text)]


def spec_text(task: Task, number: int, slug: str, shape: str) -> str:
    statement = task.statement.read_text().strip()
    title = statement.splitlines()[0].removeprefix("# ").strip()
    out: list[str] = []
    in_criteria, i = False, 0
    for line in statement.splitlines():
        if line.startswith("#"):
            in_criteria = line == "## Acceptance criteria"
        elif in_criteria and line.startswith("- "):
            i += 1
            line = f"- **AC-{number}.{i}** {line[2:]}"
        out.append(line)
    front = (f"---\nspec_id: {number}-{slug}\ntitle: {title}\nstatus: approved\npriority: P2\nshape: {shape}\n---\n")
    return front + "\n" + "\n".join(out) + "\n"


def next_number(clone: Path) -> int:
    specs = Path(clone) / "docs" / "specs"
    numbers = [int(m.group(1)) for p in specs.iterdir() if (m := re.match(r"(\d+)", p.name))] if specs.is_dir() else []
    return max(numbers, default=0) + 1
