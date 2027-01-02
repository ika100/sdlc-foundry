"""Spec 287: the reviewer session, one read-only `claude -p` call on a temporary copy of a run's transcripts.

`review_session(entry, model)` returns `Accepted`, `Rejected`, `Failed` or `Unreviewable` (design: Reviewer session). The copy
folder holds only transcripts, is the working folder of the reviewer, and is removed afterwards. Every string of the answer is
redacted before any check, so a rejection message never echoes a secret. Nothing here writes a record: `runs_review` does.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import feedback
import runs_usage
import transcripts
from runs_review_select import CLASSES

FINDING_LIMIT = 300
MAX_TURNS = "40"
_NO_CREDENTIAL = re.compile(r"login|api key|credential|unauthori[sz]ed|not logged in", re.I)
_PRIVATE_ENV = ("GH_TOKEN", "GITHUB_TOKEN", "CLAUDE_CODE_SESSION_ID")

DEFINITIONS = {
    "platform-defect": "a script, command, template or agent of the platform itself misbehaved",
    "agent-behaviour": "the agent chose badly: a wrong plan, a skipped rule, a loop or an ignored instruction",
    "wrong-result": "the work ran to the end but the result is wrong or fails its check",
    "spec-gap": "the spec or task was unclear, incomplete or contradictory",
    "environment": "the machine, runner, cluster, network or a secret was the problem",
    "external": "a service outside the platform (GitHub, a registry, the model API) failed",
    "slow": "nothing broke, the run only used too much time or money",
    "unknown": "the transcripts do not show the cause",
}


@dataclass(frozen=True)
class Accepted:
    klass: str
    evidence: str
    finding: str
    tokens: int | None = None
    cost_usd: float | None = None


@dataclass(frozen=True)
class Rejected:
    why: str


@dataclass(frozen=True)
class Failed:
    why: str


@dataclass(frozen=True)
class Unreviewable:
    why: str


def _copy(entry: dict, dest: Path) -> dict[str, list[str]]:
    """Copy each readable session transcript (and its subagents) into `dest`; returns the copied file names per session."""
    copied: dict[str, list[str]] = {}
    root = runs_usage.projects_root()
    for sid in entry.get("sessions") or []:
        try:
            main = transcripts.find(str(sid), root)
            if main is None or not main.is_file():
                continue
            shutil.copyfile(main, dest / f"{sid}.jsonl")
            names = [f"{sid}.jsonl"]
            subs = main.parent / str(sid) / "subagents"
            if subs.is_dir():
                target = dest / str(sid) / "subagents"
                target.mkdir(parents=True, exist_ok=True)
                for src in sorted(subs.iterdir()):
                    if src.is_file():
                        shutil.copyfile(src, target / src.name)
                        names.append(f"{sid}/subagents/{src.name}")
            copied[str(sid)] = names
        except OSError:
            continue
    return copied


def _prompt(entry: dict, copied: dict[str, list[str]]) -> str:
    lines = ["You review one finished unattended run of a software platform and name why it failed or broke its limits.",
             "Read the transcript files in this folder (JSON lines, one per message) with Read, Grep and Glob only.", "",
             "Cause classes (pick exactly one):"]
    lines += [f"- {name}: {DEFINITIONS[name]}" for name in CLASSES]
    facts = json.dumps(entry.get("facts") or {}, sort_keys=True, default=str)
    lines += ["", f"Run kind: {entry.get('kind')}; mode: {entry.get('mode')}; outcome: {entry.get('outcome')}.", f"Facts: {facts}", "",
              "Steps (UTC windows):"]
    steps = entry.get("steps") or []
    lines += [f"- {s.get('name')}: {s.get('started_at')} to {s.get('ended_at')}" for s in steps] or ["- (none recorded)"]
    lines += ["- unphased: anything outside these windows", "", "Transcript files per session:"]
    for sid, names in copied.items():
        lines.append(f"- session {sid}: {', '.join(names)}")
    lines += ["", "Reply with a short explanation, and as the last thing one JSON object on its own line:",
              '{"class": "<one class above>", "session": "<one session id above>", "step": "<a step name above or unphased>", '
              '"finding": "<one or two sentences: what went wrong and where>"}']
    return "\n".join(lines)


def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").strip().splitlines() if ln.strip()]
    return feedback.redact(lines[-1])[:200] if lines else "no output"


def _last_object(text: str) -> dict | None:
    """The last JSON object in `text`, or None."""
    decoder = json.JSONDecoder()
    found = None
    pos = text.find("{")
    while pos != -1:
        try:
            value, end = decoder.raw_decode(text, pos)
        except ValueError:
            pos = text.find("{", pos + 1)
            continue
        if isinstance(value, dict):
            found = value
        pos = text.find("{", end)
    return found


def _check(obj: dict | None, entry: dict, usage: tuple[int | None, float | None]) -> Accepted | Rejected:
    if obj is None:
        return Rejected("the answer holds no review object")
    clean = {k: feedback.redact(v) if isinstance(v, str) else v for k, v in obj.items()}
    klass, session, step, finding = (clean.get(k) for k in ("class", "session", "step", "finding"))
    if klass not in CLASSES:
        return Rejected(f'class "{klass}" is not a cause class')
    if not (isinstance(session, str) and session.strip() and isinstance(step, str) and step.strip()):
        return Rejected("no evidence pointer")
    if session not in [str(s) for s in entry.get("sessions") or []]:
        return Rejected(f"session {session} is not one of the run's sessions")
    names = {str(s.get("name")) for s in entry.get("steps") or [] if isinstance(s, dict)} | {"unphased"}
    if step not in names:
        return Rejected(f'step "{step}" is not a phase or stage of the run')
    if not (isinstance(finding, str) and finding.strip()):
        return Rejected("no finding")
    return Accepted(klass, f"{session} {step}", finding.strip()[:FINDING_LIMIT], usage[0], usage[1])


def _usage(result: dict) -> tuple[int | None, float | None]:
    use, cost = result.get("usage"), result.get("total_cost_usd")
    tokens = None
    if isinstance(use, dict) and any(isinstance(use.get(k), int) for k in ("input_tokens", "output_tokens")):
        tokens = sum(v for k, v in use.items() if k.endswith("_tokens") and isinstance(v, int) and not isinstance(v, bool))
    return tokens, float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None


def review_session(entry: dict, model: str, *, timeout_s: int = 600) -> Accepted | Rejected | Failed | Unreviewable:
    """One reviewer session on a copy of the run's transcripts; starts no process when there is nothing to read."""
    if not entry.get("sessions"):
        return Unreviewable("no session recorded")
    work = Path(tempfile.mkdtemp(prefix="cplat-review-"))
    try:
        copied = _copy(entry, work)
        if not copied:
            found = any(transcripts.find(str(s), runs_usage.projects_root()) for s in entry["sessions"])
            return Unreviewable("transcript unreadable" if found else "transcript not found")
        import headless   # late: `headless` itself reaches this module through `runs_review.after`
        cmd = [os.environ.get("CPLAT_CLAUDE") or "claude", "-p", _prompt(entry, copied), "--model", model,
               "--tools", "Read,Grep,Glob", "--permission-mode", "dontAsk", "--setting-sources", "project",
               *headless.NO_MCP, "--output-format", "json", "--max-turns", MAX_TURNS]
        env = {k: v for k, v in os.environ.items() if k not in _PRIVATE_ENV and not k.startswith("CPLAT_")}
        try:
            done = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=timeout_s, check=False)
        except subprocess.TimeoutExpired:
            return Failed(f"reviewer timed out after {timeout_s // 60} min")
        except FileNotFoundError:
            return Failed("claude is not installed")
        except OSError as exc:
            return Failed(f"reviewer failed: {type(exc).__name__}")
        output = (done.stdout or "") + ("\n" + done.stderr if done.stderr else "")
        if done.returncode != 0:
            last = _last_line(done.stderr or done.stdout)
            if _NO_CREDENTIAL.search(output):
                return Failed(f"no Claude credential: {last}")
            return Failed(f"reviewer failed: {last}")
        try:
            result = json.loads(done.stdout)
        except ValueError:
            result = None
        if not isinstance(result, dict):
            return Failed(f"reviewer failed: {_last_line(done.stdout)}")
        text = result.get("result")
        return _check(_last_object(text) if isinstance(text, str) else None, entry, _usage(result))
    finally:
        shutil.rmtree(work, ignore_errors=True)
