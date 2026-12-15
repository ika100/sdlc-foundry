"""Spec 241: ship-land handling of red code-scanning checks, and the reopen command (design.md, "Ship land output").

`handle` runs after the failure summary of a red land. It decides per alert (`codescan_decide.decide`), dismisses through
`codescan.dismiss`, records the dismissals in the ship state, the run record and the PR body, and tells `ship._land` what to do
next. `ship` is imported inside the functions: ship imports this module, and tests replace `ship.gh`.
"""
from __future__ import annotations

import datetime
import sys
from dataclasses import dataclass, field
from pathlib import Path

import codescan
import codescan_decide
import codescan_pr
import core
from codescan import Alert, Denied

STOP, RED, REWAIT, NONE = "STOP", "RED", "REWAIT", "NONE"
MAX_REWAITS = 2
BRIEF = ("restructure brief: make one change per alert above so the flagged pattern no longer applies; "
         "no suppression comment, no change to code-scanning configuration; never dismiss an alert: commit, push and land again")


@dataclass
class Outcome:
    kind: str
    lines: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)   # code-scanning checks whose alerts were all dismissed


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _record(st: dict) -> None:
    import runs
    block = st["code_scanning"]
    restructured, dismissed = list(block["restructured"]), list(block["dismissed"])

    def change(rec: dict) -> None:
        cs = rec.setdefault("code_scanning", {})
        cs["restructured"] = restructured
        cs["dismissed"] = dismissed
    runs.mutate(st.get("run_id"), change)


def _update_pr_body(repo: Path, st: dict, pr: str | int, lines: list[str]) -> None:
    import json

    import ship
    block = codescan_pr.section(st["code_scanning"]["dismissed"])
    if block is None:
        return
    try:
        body_file = repo / core.PR_BODY
        if body_file.is_file():
            body = body_file.read_text()
        else:
            body = (json.loads(ship.gh(["pr", "view", str(pr), "--json", "body"], cwd=repo, check=False) or "{}")).get("body") or ""
            body_file = repo / core.PR_BODY
        body_file.write_text(codescan_pr.apply(body, block))
        ship.gh(["pr", "edit", str(pr), "--body-file", core.PR_BODY], cwd=repo, check=False)
        err = ship.GH_ERRORS.get("pr edit", "")
        if err:
            lines.append(f"note: the PR body was not updated with the dismissed alerts: {ship.first_line(err)}")
    except (OSError, ValueError) as e:
        lines.append(f"note: the PR body was not updated with the dismissed alerts: {e}")


def _escalate(repo: Path, st: dict, reason: str, cause: str, evidence: str = "") -> None:
    import ship
    ship.save_state(repo, st)
    ship.escalate(repo, reason, cause, evidence=evidence, stage="ci")


def _entry(a: Alert, d: codescan_decide.Dismissal, text: str, slug: str, run_id: str) -> dict:
    return {"number": a.number, "repo": slug, "url": f"https://github.com/{slug}/security/code-scanning/{a.number}", "tool": a.tool,
            "rule": a.rule, "severity": a.severity, "path": a.path, "line": a.line, "reason": d.reason, "condition": d.condition,
            "condition_text": text, "at": _now(), "reopen": f"cplat component ship reopen-alert {slug} {a.number} --run {run_id}"}


def handle(repo: Path, st: dict, pr: str | int, failed: list[dict]) -> Outcome:
    import testdiff_select
    scanning = [c for c in failed if "_code_scanning" in c]
    if not scanning:
        return Outcome(NONE)
    block = st.setdefault("code_scanning", {})
    block.setdefault("restructured", [])
    block.setdefault("dismissed", [])
    block.setdefault("rewaits", 0)
    for c in scanning:
        if isinstance(c["_code_scanning"], Denied):
            _escalate(repo, st, codescan.denied_reason(c["_code_scanning"]), "environment")
            return Outcome(STOP)
    alerts: list[Alert] = []
    for c in scanning:
        alerts += [a for a in c["_code_scanning"] if a.number not in {x.number for x in alerts}]
    if not alerts:
        return Outcome(NONE)
    frozen = set(testdiff_select.frozen_set(repo))
    d = codescan_decide.decide(alerts, set(block["restructured"]), len(block["dismissed"]), frozen, "ship")
    if d.escalate:
        reason = codescan_decide.decision_reason(alerts, bool(block["restructured"]))
        _escalate(repo, st, reason, "decision", codescan_decide.evidence(alerts))
        return Outcome(STOP)
    out = Outcome(RED)
    slug = core.url_slug(str(st.get("pr") or pr)) or ""
    run_id = st.get("run_id") or "unknown"
    pr_url = str(st.get("pr") or pr)
    done: list[Alert] = []
    denied: Denied | None = None
    for dis in d.dismiss:
        a = dis.alert
        text = codescan_decide.condition_text(dis, frozen)
        try:
            codescan.dismiss(repo, slug, a, dis.reason, codescan_decide.comment(run_id, pr_url, text))
        except Denied as e:
            denied = e
            break
        entry = _entry(a, dis, text, slug, run_id)
        block["dismissed"].append(entry)
        done.append(a)
        _record(st)
        out.lines.append(f"dismissed: alert #{a.number} {a.rule} {a.severity} {a.path}:{a.line} ({dis.reason}, {text}): "
                         f"reopen with {entry['reopen']}")
    if done:
        _update_pr_body(repo, st, pr, out.lines)
    if denied is not None:
        _escalate(repo, st, codescan.denied_reason(denied), "environment")
        return Outcome(STOP, out.lines)
    if d.restructure:
        block["restructured"] += [k for k in dict.fromkeys(a.key() for a in d.restructure) if k not in block["restructured"]]
        _record(st)
        out.lines += [f"restructure: {a.line_text()}" for a in codescan.ordered(d.restructure)]
        out.lines.append(BRIEF)
    gone = {a.number for a in done}
    out.exclude = [c["name"] for c in scanning if c["_code_scanning"] and all(a.number in gone for a in c["_code_scanning"])]
    only_dismissed = bool(done) and not d.restructure and len(out.exclude) == len(failed)
    if only_dismissed and block["rewaits"] < MAX_REWAITS:
        block["rewaits"] += 1
        out.kind = REWAIT
    import ship
    ship.save_state(repo, st)
    return out


def reopen_command(slug: str, number: int, run_id: str, repo: Path | None = None) -> int:
    """`cplat component ship reopen-alert <owner>/<repo> <number> --run <run id>`; the exit code."""
    import runs
    err = codescan.reopen(repo or Path.cwd(), slug, number)
    if err is not None:
        print(f"ERROR: GitHub refused to reopen alert #{number} of {slug}: {err}", file=sys.stderr)
        return 1
    at = _now()

    def change(rec: dict) -> None:
        rec.setdefault("code_scanning", {}).setdefault("reopened", []).append({"repo": slug, "number": number, "at": at})
    if runs.mutate(run_id, change) != "ok":
        runs.code_scanning_followup(run_id, slug, number, at)
    print(f"reopened alert #{number} of {slug} (run {run_id})")
    return 0
