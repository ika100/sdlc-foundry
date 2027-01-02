"""Spec 300 support: a prepared state directory (record, loop lock, repo checkouts) and a way to run the session hook.

Nothing here imports a module the spec adds at import time, so a test fails on the missing behaviour and not on an import.
The hook is run in process (`stopnotice.main(["hook"])` with the event on stdin) or as the plain script.
"""
from __future__ import annotations

import fcntl
import io
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SLUG = "acme/shop-api"
URL = "https://github.com/acme/shop-api.git"
SILENT_ENV = ("CPLAT_UNIT", "CPLAT_HEADLESS", "CLAUDE_CODE_ENTRYPOINT")


def utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def stop(key: str, since: datetime, cause="decision", reason="which API do we use?", technical=None, questions=None) -> dict:
    """One stop of the record (design.md, Contract: record `stops.json`)."""
    if technical is None:
        technical = cause in ("environment", "platform")
    return {"id": f"{key}@{utc(since)}", "key": key, "since": utc(since), "cause": cause, "technical": technical,
            "unit": f"{key}.1", "reason": reason, "questions": questions or []}


def stops_at(n: int, start: datetime | None = None, **kw) -> list[dict]:
    """`n` question stops, spec-101 ... in ascending order of `since`, one minute apart, all in the past."""
    start = start or now_utc() - timedelta(hours=3)
    return [stop(f"spec-{101 + i}", start + timedelta(minutes=i), **kw) for i in range(n)]


class Env:
    """A state home with one repo checkout whose origin is `acme/shop-api`."""

    def __init__(self, tmp_path: Path, monkeypatch):
        self.mp = monkeypatch
        self.state_home = tmp_path / "state"
        self.state_home.mkdir()
        monkeypatch.setenv("XDG_STATE_HOME", str(self.state_home))
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        for name in SILENT_ENV:
            monkeypatch.delenv(name, raising=False)
        self.repo = self.checkout(tmp_path / "repo", URL)
        self.base = self.state_home / "sdlc-foundry" / "dispatch" / "acme__shop-api"
        self.base.mkdir(parents=True)
        self._lock = None

    @staticmethod
    def checkout(path: Path, url: str | None) -> Path:
        git = path / ".git"
        git.mkdir(parents=True)
        cfg = "[core]\n\trepositoryformatversion = 0\n"
        if url:
            cfg += f'[remote "origin"]\n\turl = {url}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n'
        (git / "config").write_text(cfg)
        (git / "HEAD").write_text("ref: refs/heads/main\n")
        return path

    def worktree(self, path: Path) -> Path:
        """A linked worktree of `self.repo` as git lays it out (`.git` file, `gitdir`, `commondir`)."""
        admin = self.repo / ".git" / "worktrees" / path.name
        admin.mkdir(parents=True)
        (admin / "commondir").write_text("../..\n")
        (admin / "HEAD").write_text("ref: refs/heads/other\n")
        path.mkdir(parents=True)
        (path / ".git").write_text(f"gitdir: {admin}\n")
        return path

    def loop(self, running: bool = True):
        """The dispatcher loop holds `loop.lock` (a flock on an open file of this process)."""
        if self._lock is not None:
            self._lock.close()
            self._lock = None
        path = self.base / "loop.lock"
        path.write_text("4711\n")
        if running:
            self._lock = open(path, "a+")
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def close(self):
        if self._lock is not None:
            self._lock.close()
            self._lock = None

    def real_repo(self) -> Path:
        """A real git checkout of `acme/shop-api` (the dispatch commands ask `git config`) holding spec 007."""
        from units131_support import spec_text
        path = self.base.parent.parent.parent / "real-checkout"
        if path.exists():
            return path
        (path / "docs" / "specs" / "007-price-alerts").mkdir(parents=True)
        (path / "docs" / "specs" / "007-price-alerts" / "spec.md").write_text(spec_text(2))
        env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
        for args in (["init", "-q", "-b", "main"], ["remote", "add", "origin", URL]):
            subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, env=env)
        return path

    def stopped_unit(self, key: str, questions: int = 0) -> Path:
        """A real escalated unit in a real git worktree at `dispatch_state.worktree_path` (what `cplat dispatch answer` reads).

        `issue-<n>`: a fix unit. `spec-<nnn>`: a ship unit of spec 007 (approved, committed) whose ship state holds `questions`
        unnumbered questions. Nothing reaches GitHub (the caller replaces `dispatch_units.gh`).
        """
        import dispatch_state as ds
        wt = ds.worktree_path(SLUG, key)
        wt.mkdir(parents=True)
        ident = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
                 "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            ident.pop(var, None)

        def git(*args: str) -> None:
            subprocess.run(["git", *args], cwd=wt, check=True, capture_output=True, env=ident)
        git("init", "-q", "-b", "main")
        # a repo-local identity: the later `git commit -s` of `cplat dispatch answer` runs in the ambient environment
        git("config", "user.name", "t")
        git("config", "user.email", "t@example.com")
        ended = utc(now_utc() - timedelta(hours=1))
        if key.startswith("issue-"):
            (wt / "f.txt").write_text("x\n")
            unit = {"kind": "fix", "status": "escalated", "item": f"#{key[6:]}", "unit": f"{key}.1", "reason": "which API?",
                    "ended_at": ended}
        else:
            from units131_support import spec_text
            spec_dir = wt / "docs" / "specs" / "007-price-alerts"
            spec_dir.mkdir(parents=True)
            (spec_dir / "spec.md").write_text(spec_text(2))
            unit = {"kind": "ship", "status": "escalated", "item": key, "unit": f"{key}.1", "spec": "007-price-alerts",
                    "reason": "two questions", "ended_at": ended}
        git("add", "-A")
        git("commit", "-q", "-m", "init")
        ds.write_unit(wt, unit)
        if questions:
            gd = ds.unit_git_dir(wt)
            (gd / "cplat-ship.json").write_text(json.dumps({"phase": "build", "questions": [{"text": f"question {i}?"}
                                                                                            for i in range(1, questions + 1)]}))
        return wt

    def record(self, stops: list[dict], at: datetime | None = None, slug: str = SLUG) -> None:
        doc = {"schema": 1, "repo": slug, "at": utc(at or now_utc()), "stops": stops}
        (self.base / "stops.json").write_text(json.dumps(doc))

    def store(self) -> Path:
        d = self.base / "stops"
        d.mkdir(exist_ok=True)
        return d

    def event(self, name="UserPromptSubmit", sid="s1", cwd: Path | None = None, **extra) -> dict:
        return {"session_id": sid, "hook_event_name": name, "cwd": str(cwd or self.repo), "transcript_path": "/tmp/t.jsonl", **extra}

    def hook(self, capsys, name="UserPromptSubmit", sid="s1", cwd=None, **extra):
        """(exit code, parsed stdout or None, stderr) of the hook, in process."""
        import stopnotice
        self.mp.setattr(sys, "stdin", io.StringIO(json.dumps(self.event(name, sid, cwd, **extra))))
        try:
            rc = stopnotice.main(["hook"]) or 0
        except SystemExit as e:
            rc = e.code or 0
        cap = capsys.readouterr()
        out = cap.out.strip()
        return rc, (json.loads(out) if out else None), cap.err

    def script(self, event: dict, env_extra: dict | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k not in SILENT_ENV}
        env.update(env_extra or {})
        return subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "cplat" / "stopnotice.py"), "hook"], input=json.dumps(event),
                              capture_output=True, text=True, env=env, cwd=cwd or self.repo, timeout=30)


def notice(out: dict) -> str:
    return out["hookSpecificOutput"]["additionalContext"]


def listed(text: str) -> list[str]:
    """The item keys of the numbered stop lines of a notice, in order."""
    import re
    return [m.group(1) for ln in text.splitlines() if (m := re.match(r"\d+\. (issue-\d+|spec-\d+) waits since ", ln))]


def block(text: str, key: str) -> str:
    """The lines of one listed stop (from its numbered line to the next numbered line, the `and m more` line or a blank line)."""
    import re
    lines, out, on = text.splitlines(), [], False
    for ln in lines:
        if re.match(rf"\d+\. {key} waits since ", ln):
            on = True
            out.append(ln)
        elif on and (re.match(r"\d+\. ", ln) or ln.startswith("and ") or not ln.strip()):
            break
        elif on:
            out.append(ln)
    return "\n".join(out)
