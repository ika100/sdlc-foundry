"""Spec 296: what binds a person's answer to one frozen file and one content.

A person-only refusal of `cplat spec test-diff --defer` asks one question naming the file, the changed lines and the sha256 of the
proposed content. The person's `approve` or `reject: <reason>` is a Changelog line with a suffix that binds it to that file and
content; spec 275's answer-commit rule decides whether the line counts. This module decides which refusal is person-only, builds
the ranges and the question, keeps the proposal, reads the bound answers, finds a proposal's bytes and records an applied approval.
`testdiff_defer` imports this module, so `spec`, `testdiff_defer` and `answer_records` are imported inside the functions.
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import re
import subprocess
import zlib
from dataclasses import dataclass
from pathlib import Path

import runs
from core import PlatformError

PERSON = ("new or deleted file", "test removed or renamed", "adds a skip", "fewer assertions", "criterion ids changed")
MAX_PROPOSAL = 262144
BOUND = re.compile(r"^(?P<text>.*) \((?P<file>[^()]+?), lines (?P<lines>[^()]+), sha256 (?P<sha>[0-9a-f]{64})\)$", re.S)
_REJECT = re.compile(r"reject\s*:\s*(\S.*)", re.I | re.S)


def person_only(why: str) -> bool:
    """Whether only the person can approve a refusal with this reason (AC-296.1)."""
    if why.startswith("criterion ids changed"):
        return why.startswith("criterion ids changed:") and "(no spec or answer records " not in why
    return why.startswith(PERSON)


def content_sha(raw: bytes | None) -> str:
    return hashlib.sha256(raw or b"").hexdigest()


def line_ranges(old: str | None, new: str | None) -> str:
    """The lines of the proposed content that differ from the last accepted one: `12-14, 40, after 52`."""
    if new is None:
        return "deleted"
    if old is None:
        return f"1-{len(new.splitlines())}"
    parts: list[str] = []
    ops = difflib.SequenceMatcher(None, old.splitlines(), new.splitlines(), autojunk=False).get_opcodes()
    for tag, _i1, _i2, j1, j2 in ops:
        if tag in ("replace", "insert"):
            parts.append(str(j1 + 1) if j2 == j1 + 1 else f"{j1 + 1}-{j2}")
        elif tag == "delete":
            parts.append(f"after {j1}")
    return ", ".join(parts)


def question(f: str, why: str, reason: str, summary: str, sha256: str, ranges: str) -> str:
    return f"Approve this change of {f}, lines {ranges} ({why}; {reason}; {summary}; sha256 {sha256[:12]})? (suggested: approve)"


def encode(raw: bytes | None) -> str | None:
    """The kept proposal: base64 of zlib; None for a deleted file or one too large to keep in a run record."""
    if raw is None:
        return None
    text = base64.b64encode(zlib.compress(raw)).decode()
    return text if len(text) <= MAX_PROPOSAL else None


def decode(text: str) -> bytes:
    return zlib.decompress(base64.b64decode(text))


def suffix(f: str, ranges: str, sha256: str) -> str:
    return f" ({f}, lines {ranges}, sha256 {sha256})"


@dataclass(frozen=True)
class Decision:
    verdict: str
    text: str
    reason: str
    date: str
    file: str
    lines: str
    sha256: str
    commit: str | None


def decisions(root: Path, red: str, f: str) -> list[Decision]:
    """The person's trusted approve or reject answers bound to `f`, newest first."""
    import answer_records
    sid = answer_records.spec_for_answers(root, red)
    if not sid:
        return []
    found: list[Decision] = []
    for e in answer_records.trusted_answer_lines(root, sid):
        m = BOUND.match(e["text"])
        if not m or m.group("file") != f:
            continue
        text = m.group("text")
        folded = " ".join(text.split())
        if folded.lower().startswith("approve"):
            verdict, reason = "approve", ""
        elif (r := _REJECT.fullmatch(folded)):
            verdict, reason = "reject", r.group(1).strip()
        else:
            continue
        found.append(Decision(verdict, text, reason, e["date"], f, m.group("lines"), m.group("sha"), e["commit"]))
    return found


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True)


def _ledger_blob(root: Path, d: Decision) -> str | None:
    import answer_records
    import testdiff_defer
    slug = testdiff_defer.repo_slug(root)
    with answer_records._lock():
        for e in answer_records._read():
            if e.get("repo") == slug and d.commit and e.get("commit") == d.commit and e.get("blob") and e.get("file") == d.file:
                return str(e["blob"])
    return None


def proposal(root: Path, d: Decision, blob: str | None = None) -> bytes | None:
    """The bytes the person approved: the kept blob, else the file at the answer commit, else at the default ref. Checked by sha256."""
    import answer_records
    if d.lines == "deleted":
        return b""
    sources: list[list[str]] = []
    if (b := blob or _ledger_blob(root, d)):
        sources.append(["cat-file", "blob", b])
    if d.commit:
        sources.append(["show", f"{d.commit}:{d.file}"])
    if (ref := answer_records.default_ref(root)):
        sources.append(["show", f"{ref}:{d.file}"])
    for args in sources:
        out = _git(root, *args)
        if out.returncode == 0 and content_sha(out.stdout) == d.sha256:
            return out.stdout
    return None


def record_applied(root: Path, red: str, f: str, raw: bytes | None, d: Decision, task: str | None) -> None:
    """Record an applied approval as approved by the user: the approvals file of the checkout and the run record."""
    import spec
    import testdiff_defer
    path = spec._approvals_path(root)
    if path is None:
        raise PlatformError(f"{root} is not a git checkout")
    try:
        data = json.loads(path.read_text())
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    at = testdiff_defer._now()
    reason = f"answer of {d.date}: {d.text}"
    rec: dict = {"sha256": None if raw is None else content_sha(raw), "reason": reason, "kind": "approved", "by": "answer",
                 "lines": d.lines, "at": at}
    if raw is None:
        rec["deleted"] = True
    else:
        rec["blob"] = testdiff_defer.store_blob(root, raw)
    data.setdefault(spec._red_sha(root, red), {})[f] = rec
    path.write_text(json.dumps(data, indent=2) + "\n")
    runs.add_to(runs.current_run(root), "approved_test_diffs",
                {"file": f, "task": task, "reason": reason, "kind": "answer", "sha256": d.sha256, "lines": d.lines, "at": at})


def passes(root: Path, red: str, f: str) -> str | None:
    """`cplat spec test-diff`: text when the person's newest decision for the file's current content is an approve."""
    target = root / f
    raw = target.read_bytes() if target.is_file() else None
    sha = content_sha(raw)
    for d in decisions(root, red, f):
        if d.sha256 == sha and (raw is not None or d.lines == "deleted"):
            if d.verdict == "approve":
                return f"approved by the user (recorded answer of {d.date}, lines {d.lines})"
            return None
    return None
