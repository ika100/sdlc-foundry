"""The `Failure causes` section of the weekly retro (spec 287, AC-287.6, AC-287.7): pure, no I/O.

`section` counts the reviewed runs per cause class for the covered week and the week before; `render` gives the private
or the public text (counts and run ids only); `private_texts` names the review texts that must never reach the public issue.
"""
from __future__ import annotations

import re

import retro_report
import runs_review_select

CLASSES = list(runs_review_select.CLASSES)
NO_DATA = "no data for this week"
WEEKLY_LIMIT = "weekly limit"
_UNKNOWN = "unknown"


def _in(value, bounds) -> bool:
    ts = retro_report.runs_report._ts(value)
    return ts is not None and bounds[0] <= ts < bounds[1]


def _newest(followups: list[dict]) -> dict[str, dict]:
    newest: dict[str, dict] = {}
    for f in followups or []:
        if not isinstance(f, dict) or f.get("followup") != "review" or not isinstance(f.get("run_id"), str):
            continue
        old = newest.get(f["run_id"])
        if old is None or str(f.get("at") or "") >= str(old.get("at") or ""):
            newest[f["run_id"]] = f
    return newest


def _text(v) -> str:
    return v if isinstance(v, str) else ""


def section(records: list[dict], followups: list[dict], week: str) -> dict:
    bounds = {"current": retro_report.week_bounds(week), "previous": retro_report.week_bounds(retro_report.previous_week(week))}
    reviews = _newest(followups)
    by_id = {r["run_id"]: r for r in records if isinstance(r, dict) and isinstance(r.get("run_id"), str)}

    def child_selected(run_id: str) -> bool:
        rec = by_id.get(run_id)
        return rec is not None and runs_review_select.select(rec, lambda _: False) is not None

    zero = lambda: {"current": 0, "previous": 0}  # noqa: E731
    counts = {k: {"current": 0, "previous": 0} for k in CLASSES}
    reviewed, unreviewable, not_reviewed, limited = zero(), zero(), zero(), zero()
    run_ids: dict[str, list[str]] = {}
    runs: dict[str, list[dict]] = {}
    for rid, rev in sorted(reviews.items()):
        for side, b in bounds.items():
            if not _in(rev.get("run_ended_at"), b):
                continue
            if rev.get("status") == "unreviewable":
                unreviewable[side] += 1
            elif rev.get("status") == "reviewed":
                klass = rev.get("class") if rev.get("class") in CLASSES else _UNKNOWN
                counts[klass][side] += 1
                reviewed[side] += 1
                if side == "current":
                    run_ids.setdefault(klass, []).append(rid)
                    runs.setdefault(klass, []).append({"run_id": rid, "evidence": _text(rev.get("evidence")),
                                                       "finding": _text(rev.get("finding"))})
    for rid, rec in sorted(by_id.items()):
        if runs_review_select.select(rec, child_selected) is None:
            continue
        rev = reviews.get(rid)
        if rev is not None and rev.get("status") in ("reviewed", "unreviewable"):
            continue
        for side, b in bounds.items():
            if _in(rec.get("ended_at"), b):
                not_reviewed[side] += 1
                if rev is not None and rev.get("reason") == WEEKLY_LIMIT:
                    limited[side] += 1
    return {"classes": {k: {**v, "diff": v["current"] - v["previous"]} for k, v in counts.items()},
            "reviewed": reviewed, "unreviewable": unreviewable, "not_reviewed": not_reviewed,
            "not_reviewed_weekly_limit": limited, "run_ids": run_ids, "runs": runs, "no_data": reviewed["current"] == 0}


def _session(evidence: str) -> str:
    return evidence.split()[0] if evidence.split() else ""


def private_texts(sec: dict) -> list[tuple[str, str]]:
    """`(label, text)` of each finding, evidence pointer and session id of the covered week."""
    out: list[tuple[str, str]] = []
    for klass in CLASSES:
        for e in (sec.get("runs") or {}).get(klass, []):
            rid = e["run_id"]
            for label, text in ((f"finding of run {rid}", e["finding"]), (f"evidence of run {rid}", e["evidence"]),
                                (f"session {_session(e['evidence'])}", _session(e["evidence"]))):
                if text.strip():
                    out.append((label, text))
    return out


def occurs(text: str, body: str) -> bool:
    """Whether `text` is in `body`, ignoring case and spacing, and not inside a longer word or id."""
    want = " ".join(text.lower().split())
    return bool(want) and re.search(rf"(?<![\w-]){re.escape(want)}(?![\w-])", " ".join(body.lower().split())) is not None


def _signed(n: int) -> str:
    return f"{n:+d}" if n else "0"


def _pair(f: dict) -> str:
    return f"{f['current']} (prev {f['previous']})"


def render(sec: dict, public: bool) -> str:
    out = ["## Failure causes"]
    if sec["no_data"]:
        out.append(NO_DATA)
    else:
        out += ["| cause | runs | prev | diff |", "|---|---|---|---|"]
        for k in CLASSES:
            c = sec["classes"][k]
            out.append(f"| {k} | {c['current']} | {c['previous']} | {_signed(c['diff'])} |")
    out.append(f"unreviewable {_pair(sec['unreviewable'])} · not reviewed {_pair(sec['not_reviewed'])}, "
               f"weekly limit {_pair(sec['not_reviewed_weekly_limit'])}")
    if not sec["no_data"]:
        groups = [f"{k}: {', '.join(sorted(sec['run_ids'][k]))}" for k in CLASSES if sec["run_ids"].get(k)]
        out.append("runs per cause: " + ("; ".join(groups) if groups else "none"))
        if not public:
            for k in CLASSES:
                for e in sec["runs"].get(k, []):
                    out.append(f"- {k} {e['run_id']} {e['evidence']} — {e['finding']}")
    return "\n".join(out) + "\n"
