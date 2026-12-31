"""Spec 292 acceptance tests: fixtures shared by the `test_292_*` files (not a test file).

A real git repo under tmp_path holds the spec `007-price-alerts` (any shape, any number of active criteria). `devbox` and
`claude` are replaced by scripts: the fake `devbox` logs `run <recipe>` and is red for the recipes in $FAKE_DEVBOX_RED; the
fake `claude` (`CPLAT_CLAUDE`) logs its argv, environment and prompt, and answers with the JSON of $FAKE_CLAUDE_REPLY.
`mutation.mutate_copy` is replaced by a recorder. Nothing here starts a real session or reaches the network.

The modules of spec 292 are imported inside the tests, so a missing module fails only the tests that need it.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import cplat
import mutation
import spec
from waiting import with_prelude

SID = "007-price-alerts"
MARKER = "Build-path: one-session"

SPEC_TEXT = """---
spec_id: 007-price-alerts
title: Price alerts
status: {status}
priority: P1
shape: {shape}
{extra}---

# 007 — Price alerts

## Problem

Traders miss moves.

## Acceptance criteria

{criteria}

## Non-goals

- SMS

## Open questions

None.

## Changelog

- 2026-10-01 created
"""

FAKE_DEVBOX = """#!/bin/sh
echo "$*" >> "$FAKE_DEVBOX_LOG"
for r in $FAKE_DEVBOX_RED; do
  if [ "$2" = "$r" ]; then
    echo "FAILED $r: 1 failed"
    exit 1
  fi
done
exit 0
"""

FAKE_CLAUDE = """#!%(py)s
import json, os, sys
d = os.environ["FAKE_CLAUDE_DIR"]
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1] if "-p" in argv else ""
with open(os.path.join(d, "calls.jsonl"), "a") as f:
    f.write(json.dumps({"argv": argv, "prompt": prompt, "env": dict(os.environ)}) + "\\n")
reply = open(os.path.join(d, "reply.json")).read()
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": reply, "total_cost_usd": 0.5,
                  "usage": {"input_tokens": 10, "output_tokens": 5}}))
"""


def git(repo, *args, check=True):
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {r.stderr}")
    return r.stdout.strip()


def commit(repo, msg: str, files: dict[str, str] | None = None) -> str:
    for name, text in (files or {}).items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def criteria(n: int) -> str:
    return "\n".join(f"- **AC-007.{i}** Given a rule {i}, when it crosses, then thing {i} happens." for i in range(1, n + 1))


def test_file(n: int, ids=None) -> str:
    ids = ids or range(1, n + 1)
    return "".join(f"def test_thing_{i}():  # AC-007.{i}\n    assert True\n\n" for i in ids)


def make_repo(tmp_path: Path, monkeypatch, *, shape="library-python", status="approved", n=2, extra="", plan=False) -> Path:
    for var, value in (("GIT_AUTHOR_NAME", "Tester"), ("GIT_AUTHOR_EMAIL", "tester@example.test"),
                       ("GIT_COMMITTER_NAME", "Tester"), ("GIT_COMMITTER_EMAIL", "tester@example.test")):
        monkeypatch.setenv(var, value)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    (tmp_path / "gitconfig").write_text("")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    # a ship runs with the per-run grant (ADR-076): `gh pr create` is allowed there
    monkeypatch.setenv("CPLAT_RUN_ALLOWLIST", '["Bash(gh pr create *)"]')
    monkeypatch.setattr(spec, "repo_shape", lambda root: shape)
    repo = tmp_path / "work"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    d = repo / "docs" / "specs" / SID
    d.mkdir(parents=True)
    (d / "spec.md").write_text(SPEC_TEXT.format(status=status, shape=shape, extra=extra, criteria=criteria(n)))
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("def is_adult(age):\n    return False\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_base.py").write_text("def test_base():\n    assert True\n")
    (repo / "pyproject.toml").write_text("[tool.coverage.report]\nfail_under = 80\n")
    (repo / "docs" / "backlog.md").write_text(f"# Backlog\n\n{spec.START}\n{spec.END}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    if plan:
        (d / "plan.md").write_text(f"---\nspec_id: {SID}\nshape: {shape}\nspec_hash: x\ntasks: []\n---\n")
        commit(repo, "docs(plan): plan")
    return repo


def snapshot(repo: Path) -> dict:
    """What a refused command must leave as it was: branch, HEAD, every ref, the status, the spec file and the file list."""
    return {"branch": git(repo, "rev-parse", "--abbrev-ref", "HEAD"), "head": git(repo, "rev-parse", "HEAD"),
            "refs": git(repo, "for-each-ref"), "status": git(repo, "status", "--porcelain"),
            "spec": (repo / "docs" / "specs" / SID / "spec.md").read_text(),
            "files": sorted(str(p.relative_to(repo)) for p in repo.rglob("*") if ".git" not in p.parts and p.is_file())}


def mark(repo: Path, rounds: int | None = None) -> str:
    """Today's start of a one-session build by hand: feature branch, status building, the marker commit."""
    git(repo, "checkout", "-q", "-b", f"feature/{SID}")
    p = repo / "docs" / "specs" / SID / "spec.md"
    p.write_text(p.read_text().replace("status: approved", "status: building"))
    msg = f"docs(spec): start building {SID}\n\n{MARKER}\n"
    sha = commit(repo, msg)
    if rounds:
        sha = commit(repo, f"docs(spec): verify {SID} (one-session round {rounds})\n\nOne-session-round: {rounds}\n",
                     {"notes.md": f"round {rounds}\n"})
    return sha


def build_commit(repo: Path, i: int = 1, *, tests_for=None, msg=None) -> str:
    """The builder's work: a source change and tests that name the criteria (all of them by default)."""
    body = f"def is_adult(age):\n    return age >= {17 + i}\n"
    n = len(spec.find(repo, SID).active_acs())
    return commit(repo, msg or f"feat(app): is_adult {i}", {
        "src/app.py": body, "tests/test_app.py": test_file(n, tests_for) + f"# round {i}\n"})


class World:
    """The fakes of one test: PATH with `devbox`, CPLAT_CLAUDE, and a recorder for the fault check."""

    def __init__(self, tmp_path: Path, monkeypatch, repo: Path):
        self.repo, self.mp = repo, monkeypatch
        self.dir = tmp_path / "fakes"
        self.dir.mkdir()
        bin_ = self.dir / "bin"
        bin_.mkdir()
        dev = bin_ / "devbox"
        dev.write_text(with_prelude(FAKE_DEVBOX))
        dev.chmod(dev.stat().st_mode | stat.S_IEXEC)
        claude = bin_ / "claude"
        claude.write_text(with_prelude(FAKE_CLAUDE % {"py": sys.executable}))
        claude.chmod(claude.stat().st_mode | stat.S_IEXEC)
        self.devbox_log = self.dir / "devbox.log"
        monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("FAKE_DEVBOX_LOG", str(self.devbox_log))
        monkeypatch.setenv("FAKE_CLAUDE_DIR", str(self.dir))
        monkeypatch.setenv("CPLAT_CLAUDE", str(claude))
        monkeypatch.delenv("CPLAT_UNIT", raising=False)
        monkeypatch.delenv("FAKE_DEVBOX_RED", raising=False)
        monkeypatch.chdir(repo)
        self.fault_calls: list[dict] = []
        self.fault_result = self.fault(selected=2, tried=2, caught=2)
        monkeypatch.setattr(mutation, "mutate_copy", self._mutate_copy)
        self.reply(self.good_reply())

    # ---- the fake fault check
    @staticmethod
    def fault(selected=2, tried=2, caught=2, survivors=(), carried=0, faults=None):
        """A result of the fault check in the shape of spec 294: `survivors` as `<file>:<line> <what>`, one fault record each."""
        recs = faults if faults is not None else [
            {"key": f"{i:016x}", "file": s.split(":")[0], "line": int(s.split(":")[1].split(" ")[0]), "what": s.split(" ", 1)[1],
             "source": "return age >= 18", "result": "survivor", "by": None, "carried": False, "not_tried_again": False}
            for i, s in enumerate(survivors, 1)]
        return {"spec": SID, "status": "done", "mutants": selected, "selected": selected, "tested": tried, "tried": tried,
                "killed": caught, "caught": caught, "carried": carried, "survivors": list(survivors), "faults": recs, "score": 1.0,
                "budget_hit": tried < selected, "seconds": 3, "budget": 1800}

    def _mutate_copy(self, root, spec_id, base="origin/main", limit=20, budget=90, **kw):
        self.fault_calls.append({"limit": limit, "budget": budget, **kw})
        return self.fault_result

    # ---- the fake reviewer
    def good_reply(self, n=2, changes=(), survivors=()):
        return {"criteria": [{"id": f"AC-007.{i}", "verdict": "met", "test": f"tests/test_app.py::test_thing_{i}",
                              "reason": "asserts it"} for i in range(1, n + 1)],
                "survivors": [{"id": s, "verdict": "not observable", "reason": "no output shows it"} for s in survivors],
                "changes": [{"id": c, "verdict": "allowed", "criterion": "AC-007.1", "reason": "the criterion asks for it"}
                            for c in changes]}

    def reply(self, doc) -> None:
        (self.dir / "reply.json").write_text(doc if isinstance(doc, str) else json.dumps(doc))

    def reviews(self) -> list[dict]:
        f = self.dir / "calls.jsonl"
        return [json.loads(ln) for ln in f.read_text().splitlines()] if f.is_file() else []

    def devbox_runs(self) -> list[str]:
        return self.devbox_log.read_text().splitlines() if self.devbox_log.is_file() else []

    def red(self, *recipes: str) -> None:
        self.mp.setenv("FAKE_DEVBOX_RED", " ".join(recipes))

    # ---- the commands
    def run(self, capsys, *argv: str) -> tuple[int, str, str]:
        capsys.readouterr()
        rc = cplat.main(["component", "build", "one-session", *argv])       # the repo is the working directory
        cap = capsys.readouterr()
        return rc, cap.out, cap.err

    def drive(self, capsys, sha: str | None = None) -> tuple[int, str, str]:
        """One driver run for a commit (the detached process of `submit`, in this process), then the `wait` that reports it."""
        sha = sha or git(self.repo, "rev-parse", "HEAD")
        self.run(capsys, "drive", SID, "--commit", sha)
        return self.run(capsys, "wait", SID, "--timeout", "5")

    def status(self, capsys) -> dict:
        rc, out, err = self.run(capsys, "status", SID, "--json")
        assert rc == 0, out + err
        return json.loads(out)


def verification(repo: Path) -> str:
    p = repo / "docs" / "specs" / SID / "verification.md"
    return p.read_text() if p.is_file() else ""
