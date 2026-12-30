"""Spec 292 (AC-292.6, AC-292.7): the read-only reviewer of a one-session build, its verdicts and `verification.md`.

  review(repo, sp, inputs) -> Review        one fresh `claude -p` process with `--tools Read,Glob,Grep`; ReviewFailed(why) when it fails
  judge(verdicts, active_ids, survivor_ids, change_ids, labels=None) -> (passed, findings)
  render_verification(...) -> str           the design.md format, `**Result:** pass|fail`

The prompt is built only from records (spec text, diff, checks, survivors, change items): no commit message, no session text.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import core

DIFF_CAP = 200_000       # bytes of diff in the prompt; above it the stat and "read the changed files"
TIMEOUT = 1800           # seconds
MAX_TURNS = "80"
TOOLS = "Read,Glob,Grep"
TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
REVIEWER_MD = Path(__file__).resolve().parents[2] / "plugins" / "svc" / "agents" / "reviewer.md"
DEFAULT_MODEL = "opus"

RULES = """You are an independent reviewer of a change that one session built, tests included. Decide whether the spec is met.
Rules:
- Judge only from the files of the repository (you may read them) and the sections below; you were not told what the builder did.
- Every test you name must assert what the criterion states; a test that asserts less is `not met`.
- A criterion is `met` only with the test (path::name) that proves it.
- A survivor is a fault the tests did not catch. Give each id its own verdict, also when several stand under one line. `not observable` holds only when no input, output, stored data or error could show the fault; give that reason. A doubtful one is a `gap`: a criterion needs a test that would catch it.
- A change item is a changed, removed or skipped test, or a loosened check: `allowed` only with the criterion that asks for it or a reason why the test still checks as much as before, else `refused`.
- Ids the sections do not list are ignored.
Reply with a short note, then as the last thing one JSON object:
{"criteria": [{"id": "AC-1.1", "verdict": "met|not met", "test": "tests/x.py::test_y", "reason": "<one line>"}],
 "survivors": [{"id": "F1", "verdict": "gap|not observable", "reason": "<one line>"}],
 "changes": [{"id": "C1", "verdict": "allowed|refused", "criterion": "AC-1.1", "reason": "<one line>"}]}"""


class ReviewFailed(Exception):
    """The reviewer process failed or its reply is not the schema; the driver retries once."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


@dataclass
class Inputs:
    spec_text: str
    diff: str                                    # `git diff <base>..HEAD`, or "" with `stat` set
    checks: list[dict]                           # {"name", "result"}
    survivors: list[dict] = field(default_factory=list)    # survivor_rows items: id, file, line, what, source, not_tried_again
    changes: list[dict] = field(default_factory=list)                 # onesession_changes items
    stat: str = ""


@dataclass
class Review:
    verdicts: dict
    passed: bool
    findings: list[str]
    tokens: int | None = None
    cost_usd: float | None = None
    model: str = DEFAULT_MODEL


def survivor_pairs(survivors: list[str]) -> list[tuple[str, str]]:
    """The survivors of the fault check as `F<n>` ids in order."""
    return [(f"F{i}", s) for i, s in enumerate(survivors, 1)]


def survivor_rows(survivors: list[dict]) -> list[dict]:
    """Every survivor sorted by file and line (stable), with ids `F1…` and `fault` text `<file>:<line> <what>`."""
    ordered = sorted(survivors, key=lambda s: (s["file"], s["line"]))
    return [{**s, "id": f"F{i}", "fault": f"{s['file']}:{s['line']} {s['what']}"} for i, s in enumerate(ordered, 1)]


def _what(s: dict) -> str:
    return f"{s['what']}{' (not tried again)' if s.get('not_tried_again') else ''}"


def _label(s: dict) -> str:
    return f"{s['id']} {s['file']}:{s['line']} {s['what']}"


def _survivor_section(survivors: list[dict]) -> str:
    out: list[str] = []
    last = None
    for s in survivors:
        if (s["file"], s["line"]) != last:
            last = (s["file"], s["line"])
            out.append(f"{s['file']}:{s['line']}  {s.get('source', '')}".rstrip())
        out.append(f"  {s['id']} {_what(s)}")
    return "\n".join(out) or "none"


def build_inputs(repo: Path, sp, base: str, checks: list[dict], survivors: list[dict], changes: list[dict]) -> Inputs:
    """The reviewer's records: spec.md verbatim and the diff against `base` (the stat above DIFF_CAP bytes)."""
    text = (Path(sp.dir) / "spec.md").read_text()
    diff = core.run(["git", "diff", f"{base}..HEAD"], cwd=repo, check=False).stdout or ""
    stat = ""
    if len(diff.encode()) > DIFF_CAP:
        stat = core.run(["git", "diff", "--stat", f"{base}..HEAD"], cwd=repo, check=False).stdout or ""
        diff = ""
    return Inputs(text, diff, checks, survivors, changes, stat)


def model_of(path: Path = REVIEWER_MD) -> str:
    """The `model:` of the reviewer agent's front matter."""
    try:
        head = path.read_text().split("---", 2)[1]
    except (OSError, IndexError):
        return DEFAULT_MODEL
    m = re.search(r"(?m)^model:\s*(\S+)", head)
    return m.group(1) if m else DEFAULT_MODEL


def change_line(item: dict) -> str:
    return f"{item['id']} {item['kind']} {item['file']}:{item.get('line', 0)} {item.get('detail', '')}".rstrip()


def prompt(inputs: Inputs) -> str:
    checks = "\n".join(f"- {c['name']}: {c['result']}" for c in inputs.checks) or "none"
    survivors = _survivor_section(inputs.survivors)
    changes = "\n".join(change_line(c) for c in inputs.changes) or "none"
    diff = inputs.diff if inputs.diff or not inputs.stat else (
        f"The diff is too large to show; read the changed files.\n{inputs.stat}")
    return "\n\n".join([RULES, f"## SPEC\n{inputs.spec_text}", f"## DIFF\n{diff}", f"## CHECKS\n{checks}",
                        f"## SURVIVORS\n{survivors}", f"## CHANGES\n{changes}"])


# ---------------- the call ----------------

def _result_of(stdout: str) -> dict | None:
    for line in reversed(stdout.splitlines()):
        if line.startswith("{"):
            try:
                doc = json.loads(line)
            except ValueError:
                continue
            if isinstance(doc, dict) and doc.get("type") == "result":
                return doc
    return None


def _last_object(text: str) -> dict | None:
    """The last JSON object of the reply that holds a `criteria` list."""
    dec, found = json.JSONDecoder(), None
    for i, ch in enumerate(text):
        if ch == "{":
            try:
                doc, _ = dec.raw_decode(text[i:])
            except ValueError:
                continue
            if isinstance(doc, dict) and isinstance(doc.get("criteria"), list):
                found = doc
    return found


def ask(repo: Path, text: str, model: str) -> tuple[dict, int | None, float | None]:
    exe = os.environ.get("CPLAT_CLAUDE") or "claude"
    cmd = [exe, "-p", text, "--output-format", "stream-json", "--verbose", "--model", model, "--tools", TOOLS,
           "--max-turns", MAX_TURNS]
    env = {k: v for k, v in os.environ.items() if k != "CPLAT_UNIT"}
    try:
        p = subprocess.run(cmd, cwd=repo, env=env, text=True, capture_output=True, timeout=TIMEOUT)
    except FileNotFoundError:
        raise ReviewFailed("`claude` is not installed") from None
    except subprocess.TimeoutExpired:
        raise ReviewFailed(f"the reviewer ran longer than {TIMEOUT} s") from None
    if p.returncode != 0:
        raise ReviewFailed(f"claude exited {p.returncode}: {(p.stderr or '').strip()[-200:]}")
    doc = _result_of(p.stdout or "")
    if doc is None or doc.get("is_error") or not isinstance(doc.get("result"), str):
        raise ReviewFailed("claude answered no result")
    reply = _last_object(doc["result"])
    if reply is None:
        raise ReviewFailed("the reply holds no verdict object")
    usage = doc.get("usage")
    tokens = None
    if isinstance(usage, dict):
        tokens = sum(v for k in TOKEN_FIELDS if isinstance(v := usage.get(k), int) and not isinstance(v, bool))
    cost = doc.get("total_cost_usd")
    cost_usd = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
    return reply, tokens, cost_usd


def review(repo: Path, sp, inputs: Inputs) -> Review:
    """One new reviewer over `inputs`; its verdicts judged. ReviewFailed when the call fails or is not the schema."""
    model = model_of()
    reply, tokens, cost = ask(repo, prompt(inputs), model)
    active = sp.active_acs()
    passed, findings = judge(reply, active, [s["id"] for s in inputs.survivors], [c["id"] for c in inputs.changes],
                             labels={**{s["id"]: _label(s) for s in inputs.survivors},
                                     **{c["id"]: change_line_short(c) for c in inputs.changes}})
    return Review(reply, passed, findings, tokens, cost, model)


# ---------------- judging ----------------

def change_line_short(item: dict) -> str:
    return f"{item['id']} {item['kind']} {item['file']}:{item.get('line', 0)}"


def _entries(verdicts: dict, key: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for e in verdicts.get(key) or []:
        if isinstance(e, dict) and isinstance(e.get("id"), str):
            out[e["id"]] = e
    return out


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def judge(verdicts: dict, active_ids: list[str], survivor_ids: list[str], change_ids: list[str],
          labels: dict[str, str] | None = None) -> tuple[bool, list[str]]:
    """(passed, finding lines). Refused when an active criterion has no entry, is `not met` or is `met` without a test; a survivor
    has no entry, is a `gap` or is `not observable` without a reason; a change item has no entry, is `refused` or is `allowed`
    with neither a criterion nor a reason. Ids the input did not list are ignored."""
    labels = labels or {}
    findings: list[str] = []
    crit, surv, chg = (_entries(verdicts, k) for k in ("criteria", "survivors", "changes"))
    for i in active_ids:
        e = crit.get(i)
        if e is None:
            findings.append(f"- {i}: no verdict")
        elif e.get("verdict") != "met":
            findings.append(f"- {i}: not met — {_text(e.get('reason')) or 'no reason given'}")
        elif not _text(e.get("test")):
            findings.append(f"- {i}: not met — the verdict names no test")
    for i in survivor_ids:
        e, name = surv.get(i), labels.get(i, i)
        if e is None:
            findings.append(f"- {i}: no verdict")
        elif e.get("verdict") == "gap":
            findings.append(f"- {name}: gap — {_text(e.get('reason')) or 'no reason given'}")
        elif e.get("verdict") != "not observable" or not _text(e.get("reason")):
            findings.append(f"- {name}: gap — not observable needs a reason")
    for i in change_ids:
        e, name = chg.get(i), labels.get(i, i)
        if e is None:
            findings.append(f"- {i}: no judgement (counts as refused)")
        elif e.get("verdict") != "allowed":
            findings.append(f"- {name}: refused — {_text(e.get('reason')) or 'no reason given'}")
        elif not (_text(e.get("criterion")) or _text(e.get("reason"))):
            findings.append(f"- {name}: refused — allowed without a criterion or a reason")
    return not findings, findings


# ---------------- verification.md ----------------

def _cell(s) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def render_verification(spec_id: str, verdicts: dict, passed: bool, *, rounds: int, sha: str, active_ids: list[str],
                        survivors: list[dict], changes: list[dict], checks: list[dict], fault_line: str) -> str:
    """`verification.md` in the design.md format; `fault_line` is the AC-292.5 line, verbatim."""
    crit, surv, chg = (_entries(verdicts, k) for k in ("criteria", "survivors", "changes"))
    out = [f"# Verification — {spec_id}", "", f"**Result:** {'pass' if passed else 'fail'}",
           f"**Build path:** one-session · rounds {rounds} of 3 · reviewed {sha[:7]}", "", "## Criteria",
           "| Criterion | Verdict | Test | Reason |", "|---|---|---|---|"]
    for i in active_ids:
        e = crit.get(i) or {}
        out.append(f"| {i} | {_cell(e.get('verdict') or 'no verdict')} | {_cell(e.get('test'))} | {_cell(e.get('reason'))} |")
    out += ["", "## Changed tests and checks"]
    if changes:
        out += ["| Item | Kind | Where | Judgement | Reason |", "|---|---|---|---|---|"]
        for c in changes:
            e = chg.get(c["id"]) or {}
            reason = _cell(e.get("reason")) or (f"criterion {_cell(e.get('criterion'))}" if e.get("criterion") else "")
            out.append(f"| {c['id']} | {_cell(c['kind'])} | {_cell(c['file'])}:{c.get('line', 0)} | "
                       f"{_cell(e.get('verdict') or 'no judgement')} | {reason} |")
    else:
        out.append("None listed.")
    out += ["", "## Fault check", fault_line]
    if survivors:
        out += ["| Fault | Verdict | Reason |", "|---|---|---|"]
        for s in survivors:
            e = surv.get(s["id"]) or {}
            fault = _cell(s["file"] + ":" + str(s["line"]) + " " + _what(s))
            out.append(f"| {s['id']} {fault} | {_cell(e.get('verdict') or 'no verdict')} | {_cell(e.get('reason'))} |")
    out += ["", "## Checks", "| Check | Result |", "|---|---|"]
    out += [f"| {_cell(c['name'])} | {_cell(c['result'])} |" for c in checks]
    return "\n".join(out) + "\n"
