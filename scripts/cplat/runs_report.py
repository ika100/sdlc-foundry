"""Reading the run store (spec 087, ADR-032): parse store lines, dedupe, merge follow-ups, aggregate, render.

Person time (spec 192): `person` follow-ups are summed per delivered item in `aggregate_person`.

Pure functions without I/O. Tolerant of older schemas, unknown kinds and fields, and malformed lines: whatever is
missing counts as "unknown".
"""
from __future__ import annotations

import datetime
import json
import math
import statistics
from collections import Counter

import core
import escalation_noise
import escalation_rules
import feedback
import frozen_need
import runs_chains
import runs_usage_report

UNKNOWN = "unknown"
FILED_RESULTS = ("new", "+1", "suppressed", "pending")
TOP_REASONS = 10
PR_WAIT_RESULTS = ("green", "merged", "red", "budget-refused", "timeout", "no-checks", "closed", "merge-failed", "error")
RED_RESULTS = ("red", "budget-refused")
RED_CI = "red-ci"    # a reader's count, never an outcome in a record
TOP_RED_CHECKS = 5
MAX_UNCLASSIFIED = 20


COMPARISON = "comparison"


def comparison_ids(records: list[dict], followups: list[dict]) -> set[str]:
    """Run ids of comparison records and of every run started inside one (AC-291.10).

    A run belongs to a comparison when its `parent` chain reaches a comparison record or the run id of a
    `comparison-*` follow-up (the run wrote no record yet, or never will).
    """
    roots = {str(r.get("run_id")) for r in records if r.get("kind") == COMPARISON}
    roots |= {str(f.get("run_id")) for f in followups if str(f.get("followup", "")).startswith("comparison-")}
    children: dict[str, list[str]] = {}
    for r in records:
        parent = r.get("parent")
        if parent:
            children.setdefault(str(parent), []).append(str(r.get("run_id")))
    found = set(roots)
    todo = list(roots)
    while todo:
        for child in children.get(todo.pop(), ()):
            if child not in found:
                found.add(child)
                todo.append(child)
    return found


def parse(texts: list[str], *, comparisons: bool = False) -> tuple[list[dict], list[dict], int]:
    """Lines of the store files -> (records, follow-ups, malformed line count).

    Comparison records, `comparison-*` follow-ups and everything started inside a comparison are dropped, so no
    gate, baseline or report counts them (AC-291.10). `comparisons=True` keeps all, for the comparison's own reader.
    """
    records: list[dict] = []
    followups: list[dict] = []
    malformed = 0
    for text in texts:
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                obj = None
            if not isinstance(obj, dict):
                malformed += 1
            elif "followup" in obj:
                followups.append(obj)
            else:
                records.append(obj)
    if not comparisons:
        dropped = comparison_ids(records, followups)
        records = [r for r in records if str(r.get("run_id")) not in dropped]
        followups = [f for f in followups
                     if not str(f.get("followup", "")).startswith("comparison-") and str(f.get("run_id")) not in dropped]
    return records, followups, malformed


def _ts(value) -> datetime.datetime | None:
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def _text(value) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else UNKNOWN


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _count_sorted(counter: Counter) -> dict:
    return dict(sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])))


def pr_wait_result(record: dict) -> str | None:
    """None for a record whose kind is not pr-wait; "unrecorded" when it has no `pr_wait` dict; "unknown" when the
    dict has no string `result`; otherwise the result (an unlisted one is kept under its own name)."""
    if record.get("kind") != "pr-wait":
        return None
    section = record.get("pr_wait")
    if not isinstance(section, dict):
        return "unrecorded"
    result = section.get("result")
    return result.strip() if isinstance(result, str) and result.strip() else UNKNOWN


def count_outcome(record: dict) -> str:
    """The outcome a reader counts: RED_CI for kind pr-wait, outcome failed and a result in RED_RESULTS; otherwise
    _text(record["outcome"])."""
    outcome = _text(record.get("outcome"))
    if outcome == "failed" and pr_wait_result(record) in RED_RESULTS:
        return RED_CI
    return outcome


def red_check_names(record: dict) -> set[str]:
    """The distinct check names of a red or budget-refused pr-wait record (non-list and non-string entries skipped)."""
    if pr_wait_result(record) not in RED_RESULTS:
        return set()
    names = record["pr_wait"].get("checks")
    return {c for c in (names if isinstance(names, list) else []) if isinstance(c, str)}


def aggregate_pr_wait(kept: list[dict]) -> dict:
    results: Counter = Counter()
    checks: Counter = Counter()
    for r in kept:
        result = pr_wait_result(r)
        if result is None:
            continue
        results[result] += 1
        checks.update(red_check_names(r))
    ordered = {k: results.get(k, 0) for k in (*PR_WAIT_RESULTS, "unrecorded")}
    ordered.update({k: results[k] for k in sorted(results) if k not in ordered})
    top = sorted(checks.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_RED_CHECKS]
    return {"results": ordered, "red_checks": [{"check": c, "count": n} for c, n in top]}


def aggregate_pr_wait_outcome(kept: list[dict]) -> dict:
    """Share of pr waits that ended neither green nor merged, and the p90 of green or merged waits (spec 238, AC-238.8)."""
    waits = settled = 0
    minutes: list[float] = []
    for r in kept:
        result = pr_wait_result(r)
        if result is None or result == "unrecorded":
            continue
        waits += 1
        if result in ("green", "merged"):
            settled += 1
            start, end = _ts(r.get("started_at")), _ts(r.get("ended_at"))
            if start is not None and end is not None:
                minutes.append((end - start).total_seconds() / 60)
    minutes.sort()
    return {"waits": waits, "unsettled_share": (waits - settled) / waits if waits else None,
            "success_p90_min": round(minutes[math.ceil(0.9 * len(minutes)) - 1], 1) if minutes else None}


class Unclassified(dict):
    """The `unclassified` figures; `more` (reasons beyond the cap) is for the text only and not a JSON key."""
    more = 0


def effective_escalation(record: dict) -> escalation_rules.Resolved | None:
    """None without an escalation dict; otherwise the cause as the current rules read it (spec 088, AC-088.21)."""
    esc = record.get("escalation")
    return escalation_rules.effective(esc) if isinstance(esc, dict) else None


def aggregate_unclassified(kept: list[dict]) -> dict:
    unknown: Counter = Counter()
    total = by_rule = 0
    for r in kept:
        res = effective_escalation(r)
        if res is None:
            continue
        total += 1
        by_rule += res.source == "rule"
        if res.cause == UNKNOWN:
            unknown[_text(r["escalation"].get("reason"))] += 1
    count = sum(unknown.values())
    out = Unclassified(
        count=count, escalations=total, share=round(count / total, 3) if total else None, by_rule=by_rule,
        reasons=[{"reason": t, "count": n} for t, n in sorted(unknown.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_UNCLASSIFIED]])
    out.more = max(0, len(unknown) - MAX_UNCLASSIFIED)
    return out


def aggregate_deferred(kept: list[dict], followups: list[dict]) -> dict:
    """Deferred test approvals and their share of frozen-test changes (spec 239, AC-239.9)."""
    newest = {(f.get("run_id"), f.get("signature")): f.get("status")
              for f in sorted(followups, key=lambda f: str(f.get("at", ""))) if f.get("followup") == "deferred-test-approval"}
    rules: Counter = Counter()
    status: Counter = Counter()
    refused = 0
    for r in kept:
        for it in _list(r.get("deferred_test_approvals")):
            if not isinstance(it, dict):
                continue
            rules[_text(it.get("rule"))] += 1
            status[_text(newest.get((r.get("run_id"), f"deferred:{it.get('file')}")) or it.get("status"))] += 1
        res = effective_escalation(r)
        if res is not None and res.cause == "decision" and _list(r.get("deferred_test_refusals")):
            refused += 1
    total = sum(rules.values())
    return {"total": total, "assertions_kept": rules["assertions kept"], "answer": rules["answer"], "confirmed": status["confirmed"],
            "reverted": status["reverted"], "pending": status["pending"], "refused_escalations": refused,
            "deferred_share": round(total / (total + refused), 3) if total + refused else None}


def aggregate_corrections(kept: list[dict], followups: list[dict]) -> dict:
    """Spec corrections by kind and status, and paths renamed on main (spec 269, AC-269.10)."""
    newest = {(f.get("run_id"), f.get("signature")): f.get("status")
              for f in sorted(followups, key=lambda f: str(f.get("at", ""))) if f.get("followup") == "spec-correction"}
    kinds: Counter = Counter()
    status: Counter = Counter()
    renames: set[tuple] = set()
    for r in kept:
        for it in _list(r.get("spec_corrections")):
            if not isinstance(it, dict):
                continue
            kinds[_text(it.get("kind"))] += 1
            status[_text(newest.get((r.get("run_id"), f"correction:{it.get('id')}")) or it.get("status"))] += 1
        for p in _list(r.get("paths_renamed_on_main")):
            if isinstance(p, dict):
                renames.add((r.get("run_id"), _text(p.get("file")), _text(p.get("old")), _text(p.get("new"))))
    return {"total": sum(kinds.values()), "design": kinds["design"], "existing": kinds["existing"], "main_moved": kinds["main-moved"],
            "follows": kinds["follows"], "approved": status["approved"], "rejected": status["rejected"], "pending": status["pending"],
            "paths_renamed_on_main": len(renames)}


def corrections_line(d: dict) -> str:
    return (f"spec corrections: {d['total']} (design {d['design']}, existing {d['existing']}, main moved {d['main_moved']}; "
            f"approved {d['approved']}, rejected {d['rejected']}, pending {d['pending']}; "
            f"paths renamed on main {d['paths_renamed_on_main']})")


def aggregate_recorded_approvals(kept: list[dict], followups: list[dict],
                                 window: tuple[datetime.datetime, datetime.datetime] | None = None) -> dict:
    """Frozen-test approvals applied from recorded answers, questions asked, answers rejected (spec 296, AC-296.8)."""
    asked: set[tuple] = set()
    applied: set[tuple] = set()
    for r in kept:
        repo = r.get("repo")
        for it in _list(r.get("deferred_test_refusals")):
            if isinstance(it, dict) and it.get("person_only") is True:
                asked.add((repo, it.get("spec") or r.get("spec"), it.get("file"), it.get("sha256")))
        for it in _list(r.get("approved_test_diffs")):
            if isinstance(it, dict) and it.get("kind") == "answer":
                applied.add((repo, r.get("spec"), it.get("file"), it.get("sha256")))
    rejected = {(f.get("repo"), f.get("spec"), f.get("file"), f.get("sha256"))
                for f in followups if f.get("followup") == "frozen-test-answer" and f.get("verdict") == "reject"
                and (window is None or ((at := _ts(f.get("at"))) is not None and window[0] <= at < window[1]))}
    return {"applied": len(applied), "asked": len(asked), "rejected": len(rejected)}


def recorded_approvals_line(d: dict) -> str:
    return f"frozen-test approvals applied from recorded answers: {d['applied']} (asked {d['asked']}, rejected {d['rejected']})"


def select(records: list[dict], *, since_days: int, repo: str | None, now: datetime.datetime) -> list[dict]:
    """Window, repo filter and run_id dedupe, shared by both reports."""
    cutoff = now - datetime.timedelta(days=since_days)
    # `until` is the day of `now` (the window prints it as a date): that whole day counts, later records do not
    upper = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), datetime.time(), tzinfo=now.tzinfo)
    seen: set[str] = set()
    kept: list[dict] = []
    for r in records:
        rid = r.get("run_id")
        if rid is not None:
            if rid in seen:
                continue
            seen.add(rid)
        ended = _ts(r.get("ended_at"))
        if ended is not None and (ended < cutoff or ended >= upper):
            continue
        if repo is not None and r.get("repo") != repo:
            continue
        kept.append(r)
    return kept


def _num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _land_group(waits: list[float]) -> dict:
    d = sorted(waits)
    if not d:
        return {"count": 0, "lock_wait_median_min": None, "lock_wait_p90_min": None}
    return {"count": len(d), "lock_wait_median_min": round(float(statistics.median(d)), 1),
            "lock_wait_p90_min": round(float(d[math.ceil(0.9 * len(d)) - 1]), 1)}


def aggregate_lands(kept: list[dict]) -> dict:
    """Lock wait per land scope and the two AC-220.9 counts, from the `lands` items (spec 220)."""
    waits: dict[str, list[float]] = {"docs": [], "code": []}
    fast = e2e_kept = docs_slow = code_out = 0
    for r in kept:
        for item in _list(r.get("lands")):
            if not isinstance(item, dict) or not _num(item.get("lock_wait_min")):
                continue
            scope = item.get("scope")
            if scope in waits:
                waits[scope].append(float(item["lock_wait_min"]))
            fast += item.get("fast_lane") is True
            e2e_kept += item.get("e2e_kept") is True
            catch = item.get("lock_wait_catch_up_min")
            if scope == "docs" and _num(catch) and catch > 5:
                docs_slow += 1
            if scope == "code" and item.get("range_scope") == "out" and item.get("catch_up_e2e") is True:
                code_out += 1
    return {"docs": _land_group(waits["docs"]), "code": _land_group(waits["code"]), "fast_lane": fast,
            "e2e_kept": e2e_kept, "docs_waited_behind_catch_up_over_5_min": docs_slow, "code_catch_up_e2e_out_of_scope": code_out}


def _has_escalation(record: dict) -> bool:
    esc = record.get("escalation")
    return isinstance(esc, dict) and isinstance(esc.get("reason"), str) and bool(esc["reason"].strip())


def _last_children(kept: list[dict], records: list[dict]) -> dict[int, dict]:
    """id(record) -> the escalation of its last escalated child among all parsed records (AC-234.6)."""
    escalated = [c for c in records if _has_escalation(c)]
    by_parent: dict[str, list[dict]] = {}
    by_id: dict[str, dict] = {}
    for c in escalated:
        if isinstance(c.get("parent"), str):
            by_parent.setdefault(c["parent"], []).append(c)
        if isinstance(c.get("run_id"), str):
            by_id[c["run_id"]] = c
    out: dict[int, dict] = {}
    for r in kept:
        rid = r.get("run_id")
        children = {id(c): c for c in by_parent.get(rid, [])} if isinstance(rid, str) else {}
        for sid in _list(r.get("ships")):
            if isinstance(sid, str) and sid in by_id:
                children[id(by_id[sid])] = by_id[sid]
        last = escalation_noise.last_escalated(list(children.values()))
        if last is not None:
            out[id(r)] = last["escalation"]
    return out


def fill_headless(kept: list[dict], records: list[dict]) -> list[dict]:
    """Escalated headless records without an escalation get one in memory (copies; stored records stay unchanged)."""
    last = _last_children(kept, records)
    out = []
    for r in kept:
        if r.get("kind") == "headless" and r.get("outcome") == "escalated" and not _has_escalation(r):
            child = last.get(id(r))
            r = dict(r)
            if child is not None:
                r["escalation"] = {**child, "cause": escalation_rules.effective(child).cause}
            else:
                stop = r.get("stop_reason")
                reason = escalation_noise.clean(stop) if isinstance(stop, str) and stop.strip() else escalation_noise.NO_MESSAGE
                r["escalation"] = {"reason": reason, "cause": UNKNOWN}
        out.append(r)
    return out


def _known_cost(r: dict) -> float | None:
    totals = (r.get("usage") or {}).get("totals") if isinstance(r.get("usage"), dict) else None
    cost = totals.get("cost_usd") if isinstance(totals, dict) else None
    if not _num(cost) or totals.get("cost_complete") is False:
        return None
    return float(cost)


def aggregate_classified_spend(filled: list[dict]) -> float | None:
    """Share of the known cost of escalated headless records whose effective cause is not unknown (AC-234.8)."""
    total = classified = 0.0
    seen = False
    for r in filled:
        if r.get("kind") != "headless" or r.get("outcome") != "escalated":
            continue
        cost = _known_cost(r)
        if cost is None:
            continue
        seen = True
        total += cost
        res = effective_escalation(r)
        if res is not None and res.cause != UNKNOWN:
            classified += cost
    if not seen:
        return None
    return round(classified / total, 3) if total else 0.0


BUILD_PATHS = ("one-session", "role-agents")


def _minutes(r: dict) -> float:
    total = 0.0
    for p in _list(r.get("phases")):
        a, b = (_ts(p.get("started_at")), _ts(p.get("ended_at"))) if isinstance(p, dict) else (None, None)
        if a is not None and b is not None:
            total += (b - a).total_seconds()
    return total / 60


def _fix_rounds(r: dict, path: str) -> int:
    if path == "one-session":
        one = r.get("one_session")
        n = one.get("rounds") if isinstance(one, dict) else 0
        return n if isinstance(n, int) else 0
    return sum(1 for a in _list(r.get("agents")) if isinstance(a, dict)
               for e in _list(a.get("events")) if isinstance(e, dict) and e.get("kind") == "fix-round")


def _is_stop(r: dict) -> bool:
    one = r.get("one_session")
    return r.get("outcome") == "escalated" or (isinstance(one, dict) and one.get("outcome") == "stopped")


def aggregate_build_paths(kept: list[dict]) -> dict:
    """Runs, cost, minutes, fix rounds and stops of the build and ship records, per build path (AC-292.12)."""
    groups: dict[str, list[dict]] = {p: [] for p in BUILD_PATHS}
    for r in kept:
        if r.get("kind") in ("build", "ship"):
            groups[r.get("build_path") if r.get("build_path") == "one-session" else "role-agents"].append(r)
    out = {}
    for path, rs in groups.items():
        costs = [c for c in (_known_cost(r) for r in rs) if c is not None]
        mins = [_minutes(r) for r in rs]
        out[path] = {"runs": len(rs), "cost_usd": _r(sum(costs)),
                     "cost_median_usd": _r(statistics.median(costs)) if costs else None,
                     "minutes_median": _r(statistics.median(mins)) if mins else None,
                     "fix_rounds_avg": _avg(sum(_fix_rounds(r, path) for r in rs), len(rs)),
                     "stops": sum(1 for r in rs if _is_stop(r))}
    return out


def _build_path_lines(paths: dict) -> list[str]:
    def f(x):
        return "none" if x is None else f"{x:g}"
    return ["Build paths:"] + [
        f"  {p}: runs {d['runs']}, cost USD {f(d['cost_usd'])} (median {f(d['cost_median_usd'])}), minutes median "
        f"{f(d['minutes_median'])}, fix rounds {f(d['fix_rounds_avg'])} per run, stops {d['stops']}" for p, d in paths.items()]


def aggregate(records: list[dict], followups: list[dict], *, malformed: int, buffered: int, since_days: int,
              repo: str | None, store: str, now: datetime.datetime) -> dict:
    selected = select(records, since_days=since_days, repo=repo, now=now)
    kept = fill_headless(selected, records)
    last_child = _last_children(selected, records)

    follow = {(f.get("run_id"), f.get("signature")): f for f in sorted(followups, key=lambda f: str(f.get("at", "")))
              if f.get("followup") not in ("deferred-test-approval", "spec-correction", "frozen-test-answer", "review")}
    kinds: dict[str, Counter] = {}
    durations: dict[str, list[float]] = {}
    causes: Counter = Counter()
    reasons: Counter = Counter()
    by_reason: Counter = Counter()
    by_check: Counter = Counter()
    filed: Counter = Counter({k: 0 for k in FILED_RESULTS})
    for r, orig in zip(kept, selected):
        kinds.setdefault(_text(r.get("kind")), Counter())[count_outcome(r)] += 1
        for p in _list(r.get("phases")):
            if not isinstance(p, dict):
                continue
            a, b = _ts(p.get("started_at")), _ts(p.get("ended_at"))
            if a is not None and b is not None:
                durations.setdefault(_text(p.get("name")), []).append((b - a).total_seconds())
        esc = r.get("escalation")
        if isinstance(esc, dict):
            causes[effective_escalation(r).cause] += 1
            child = last_child.get(id(orig))
            reasons[escalation_noise.clean(_text(esc.get("reason")), child.get("reason") if child else None)] += 1
        for rr in _list(r.get("reruns")):
            rr = rr if isinstance(rr, dict) else {}
            by_reason[_text(rr.get("reason"))] += 1
            by_check[_text(rr.get("check"))] += 1
        seen_sigs = set()
        for f in _list(r.get("filed")):
            if not isinstance(f, dict):
                continue
            sig = f.get("signature")
            seen_sigs.add(sig)
            upd = follow.get((r.get("run_id"), sig))
            filed[_text(upd.get("result") if upd else f.get("result"))] += 1
        for (rid, sig), upd in follow.items():
            if rid is not None and rid == r.get("run_id") and sig not in seen_sigs:
                filed[_text(upd.get("result"))] += 1
                seen_sigs.add(sig)

    phases = {}
    for name in sorted(durations):
        d = sorted(durations[name])
        phases[name] = {"count": len(d), "median_s": float(statistics.median(d)), "p90_s": float(d[math.ceil(0.9 * len(d)) - 1])}
    top = sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_REASONS]
    out = {
        "window": {"since": (now.date() - datetime.timedelta(days=since_days)).isoformat(), "until": now.date().isoformat(),
                   "days": since_days, "repo": repo, "store": store, "records": len(kept), "malformed": malformed},
        "runs": {k: _count_sorted(kinds[k]) for k in sorted(kinds)},
        "phases": phases,
        "causes": _count_sorted(causes),
        "escalations": [{"reason": t, "count": n} for t, n in top],
        "reruns": {"by_reason": _count_sorted(by_reason), "by_check": _count_sorted(by_check)},
        "filed": dict(filed),
        "buffered": buffered,
        "usage": runs_usage_report.aggregate_usage(kept),
        "pr_wait": aggregate_pr_wait(kept),
        "unclassified": aggregate_unclassified(kept),
    }
    out["unattended_ships"] = aggregate_unattended(kept)
    out["person"] = aggregate_person(followups, kept)
    out["lands"] = aggregate_lands(kept)
    window_start = datetime.datetime.combine(now.date() - datetime.timedelta(days=since_days), datetime.time(),
                                             tzinfo=datetime.timezone.utc)
    out["chains"] = runs_chains.aggregate_chains(kept, window_start=window_start)
    out["classified_spend_share"] = aggregate_classified_spend(kept)
    out["pr_wait_outcome"] = aggregate_pr_wait_outcome(kept)   # AC-238.8 appends the key last
    out["deferred_test_approvals"] = aggregate_deferred(kept, followups)
    out["spec_corrections"] = aggregate_corrections(kept, followups)   # AC-269.10 appends the key after the deferred approvals
    folded = frozen_need.fold([[r] for r in sorted(kept, key=lambda r: str(r.get("ended_at") or ""))])   # AC-275.7 follows the spec corrections
    out["frozen_test_decisions"] = {k: folded[k] for k in ("decisions", "specs", "repeats_folded")}
    upper = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), datetime.time(), tzinfo=now.tzinfo)
    out["frozen_test_recorded_approvals"] = aggregate_recorded_approvals(
        kept, followups, (now - datetime.timedelta(days=since_days), upper))   # AC-296.8 follows the frozen-test decisions
    out["build_paths"] = aggregate_build_paths(kept)   # AC-292.12 (additive)
    out["probe_missed"] = sum(1 for r in kept if r.get("kind") == "headless" and isinstance(r.get("escalation"), dict)
                              and r["escalation"].get("probe") == "passed")   # AC-297.8 appends probe_missed
    validation = aggregate_validation(kept)
    if validation["rules"]:   # spec 103: only when a run recorded a validation section
        out["validation"] = validation
    parallel = aggregate_parallel_ships(kept, followups, since_days=since_days, repo=repo, now=now)
    if any(d["shipped"] or d["mean_running"] is not None or any(d["waited_h"].values()) for d in parallel["days"]):
        out["parallel_ships"] = parallel   # spec 270: only when the window has ship units or waits, so the key list of older stores holds
    return out


SHIP_COMMANDS = ("/component:ship", "/system:ship")
DONE_TARGET = 70.0
SPEND_BAD_TARGET = 20.0


def _approval_reason(reason) -> bool:
    rule = escalation_rules.classify(reason)
    return (rule is not None and rule.name == "git-action-awaits-approval") or (
        isinstance(reason, str) and reason.startswith("preflight failed: blocked-by-settings"))


DELIVERED_KINDS = ("ship", "product-ship", "fix", "dispatch")


def aggregate_person(followups: list[dict], kept: list[dict]) -> dict:
    """Per delivered item (a done run with a spec or an issue): the person's questions and minutes, None without lines."""
    sums: dict[tuple, list] = {}
    for f in followups:
        if f.get("followup") != "person":
            continue
        issue = f.get("issue")
        key = ("issue", f.get("repo"), str(issue)) if issue is not None else ("spec", f.get("repo"), _text(f.get("spec")))
        acc = sums.setdefault(key, [0, 0.0])
        acc[0] += int(f.get("questions") or 0)
        acc[1] += float(f.get("minutes") or 0)
    rows: dict[tuple, dict] = {}
    for r in kept:
        if r.get("outcome") != "done" or r.get("kind") not in DELIVERED_KINDS:
            continue
        issue = r.get("issue")
        if r.get("spec"):
            key = ("spec", r.get("repo"), _text(r["spec"]))
        elif isinstance(issue, dict) and issue.get("number") is not None:
            key = ("issue", r.get("repo"), str(issue["number"]))
        else:
            continue
        acc = sums.get(key)
        rows[key] = {"kind": key[0], "repo": key[1], "id": key[2], "questions": acc[0] if acc else None,
                     "minutes": round(acc[1], 2) if acc else None}
    items = sorted(rows.values(), key=lambda x: (x["kind"], str(x["repo"]), x["id"]))
    return {"items": items, "questions": sum(i["questions"] or 0 for i in items),
            "minutes": round(sum(i["minutes"] or 0 for i in items), 2)}


def _person_lines(person: dict) -> list[str]:
    if not person["items"]:
        return ["Person time per delivered item: none"]
    lines = ["Person time per delivered item:"]
    for i in person["items"]:
        name = f"spec {i['id']}" if i["kind"] == "spec" else f"issue {i['repo']}#{i['id']}"
        q = "–" if i["questions"] is None else i["questions"]
        m = "–" if i["minutes"] is None else f"{i['minutes']:g} min"
        lines.append(f"  {name}  questions {q}  person {m}")
    return lines


def aggregate_unattended(kept: list[dict]) -> dict:
    """Spec 131 (AC-131.18): do unattended ships finish? Headless /component:ship and /system:ship runs."""
    ships = [r for r in kept if r.get("kind") == "headless" and isinstance(r.get("command"), str)
             and r["command"].split(None, 1)[:1] and r["command"].split(None, 1)[0] in SHIP_COMMANDS]
    done = total = bad = unknown = approvals = verification = 0
    spend_total = spend_bad = 0.0
    for r in ships:
        total += 1
        outcome = r.get("outcome")
        done += outcome == "done"
        totals = (r.get("usage") or {}).get("totals") if isinstance(r.get("usage"), dict) else None
        cost = totals.get("cost_usd") if isinstance(totals, dict) else None
        if not isinstance(cost, (int, float)) or isinstance(cost, bool) or totals.get("cost_complete") is False:
            unknown += 1
        else:
            spend_total += cost
            if outcome in ("escalated", "failed"):
                spend_bad += cost
        esc = r.get("escalation")
        if isinstance(esc, dict) and _approval_reason(esc.get("reason")):
            approvals += 1
        budget = r.get("budget")
        if r.get("stop_reason") == "budget" and isinstance(budget, dict) and budget.get("verification_left") is True:
            verification += 1
    done_pct = 100 * done / total if total else None
    bad_pct = 100 * spend_bad / spend_total if spend_total else None
    return {"runs": total, "done": done, "done_pct": done_pct, "spend_total": spend_total, "spend_bad": spend_bad,
            "spend_bad_pct": bad_pct, "unknown_cost": unknown, "approval_escalations": approvals,
            "verification_budget_stops": verification,
            "ok": {"done": done_pct is not None and done_pct >= DONE_TARGET,
                   "spend": bad_pct is not None and bad_pct < SPEND_BAD_TARGET if spend_total else total > 0,
                   "approvals": total > 0 and approvals == 0, "verification": total > 0 and verification == 0}}


def _unattended_lines(u: dict) -> list[str]:
    lines = ["Unattended ships (spec 131):",
             f"  runs: {u['runs']} (/component:ship and /system:ship under cplat headless)"]
    if not u["runs"]:
        return lines
    mark = lambda ok: "ok" if ok else "MISSED"  # noqa: E731
    ok = u["ok"]
    pct = u["spend_bad_pct"] or 0.0
    lines += [f"  done: {u['done']}/{u['runs']} = {u['done_pct']:.1f}%   (target >= 70%)   {mark(ok['done'])}",
              f"  spend in escalated or failed: ${u['spend_bad']:.2f} of ${u['spend_total']:.2f} = {pct:.1f}%   (target < 20%)   "
              f"{mark(ok['spend'])}   [{u['unknown_cost']} runs with unknown cost]",
              f"  escalations on a git/gh approval: {u['approval_escalations']}   (target 0)   {mark(ok['approvals'])}",
              f"  budget stops with only verification left: {u['verification_budget_stops']}   (target 0)   {mark(ok['verification'])}"]
    return lines


def aggregate_validation(kept: list[dict]) -> dict:
    """Spec 103: decisions per rule and misses per rule over the `validation` sections of the runs."""
    rules: dict[str, Counter] = {}
    misses: Counter = Counter()
    for r in kept:
        v = r.get("validation")
        if not isinstance(v, dict):
            continue
        for c in _list(v.get("checks")):
            if isinstance(c, dict):
                rules.setdefault(_text(c.get("rule")), Counter())[_text(c.get("decision"))] += 1
        for m in _list(v.get("misses")):
            if isinstance(m, dict):
                misses[_text(m.get("rule"))] += 1
    return {"rules": {k: {d: rules[k].get(d, 0) for d in ("run", "reused", "skipped")} for k in sorted(rules)},
            "misses": _count_sorted(misses)}


def _dur(seconds: float) -> str:
    s = int(round(seconds))
    if s >= 3600:
        return f"{s // 3600}h {s % 3600 // 60:02d}m"
    return f"{s // 60}m {s % 60:02d}s"


def _pairs(counts: dict) -> str:
    return ", ".join(f"{k} {n}" for k, n in counts.items()) or "none"


def _unclassified_lines(u: dict) -> list[str]:
    if not u["escalations"]:
        return ["Unclassified escalations: none"]
    pct = (200 * u["count"] + u["escalations"]) // (2 * u["escalations"])   # floor(100 * n / m + 0.5)
    lines = [f"Unclassified escalations: {u['count']} of {u['escalations']} ({pct}%)", f"  classified by rule: {u['by_rule']}"]
    lines += [f"  {x['count']}  {x['reason']}" for x in u["reasons"]]
    more = getattr(u, "more", 0)
    if more:
        lines.append(f"  … and {more} more")
    return lines


def _lands_lines(lands: dict | None) -> list[str]:
    lines = ["Lands (lock wait median / p90):"]
    if not lands or not (lands["docs"]["count"] or lands["code"]["count"]):
        return lines + ["  none"]
    for name in ("docs", "code"):
        g = lands[name]
        lines.append(f"  {name}: " + (f"{g['lock_wait_median_min']:.1f} min / {g['lock_wait_p90_min']:.1f} min (n={g['count']})"
                                      if g["count"] else "none"))
    lines.append(f"  fast lane: {lands['fast_lane']}, kept e2e: {lands['e2e_kept']}; docs lands > 5 min behind a catch-up: "
                 f"{lands['docs_waited_behind_catch_up_over_5_min']}; code lands with an out-of-scope catch-up e2e: "
                 f"{lands['code_catch_up_e2e_out_of_scope']}")
    return lines


WAIT_REASONS = ("ship-busy", "overlaps")


def _local_midnight(day: datetime.date) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time()).astimezone()


def _day_slices(start: datetime.datetime, end: datetime.datetime):
    """Yield (local date, slice start, slice end) for [start, end], split at local midnight."""
    start, end = start.astimezone(), end.astimezone()
    while start < end:
        stop = min(end, _local_midnight(start.date() + datetime.timedelta(days=1)))
        yield start.date(), start, stop
        start = stop


def aggregate_parallel_ships(kept: list[dict], followups: list[dict], *, since_days: int, repo: str | None,
                             now: datetime.datetime) -> dict:
    """Spec 270 (AC-270.9): per local day the shipped specs, the mean ship units at once and the wait hours by reason."""
    today = now.astimezone().date()
    days = [today - datetime.timedelta(days=n) for n in range(since_days, -1, -1)]
    shipped: dict[datetime.date, set[str]] = {d: set() for d in days}
    edges: dict[datetime.date, list[tuple[datetime.datetime, int]]] = {d: [] for d in days}
    waited: dict[datetime.date, dict[str, float]] = {d: dict.fromkeys(WAIT_REASONS, 0.0) for d in days}
    for r in kept:
        disp = r.get("dispatch")
        if r.get("kind") != "dispatch" or not isinstance(disp, dict) or disp.get("kind") != "ship":
            continue
        start, end = _ts(r.get("started_at")), _ts(r.get("ended_at"))
        if r.get("outcome") == "done" and end is not None and isinstance(r.get("spec"), str):
            day = end.astimezone().date()
            if day in shipped:
                shipped[day].add(r["spec"])
        if start is None:
            continue
        for day, a, b in _day_slices(start, end or now):
            if day in edges:
                edges[day] += [(a, 1), (b, -1)]
    for f in followups:
        if f.get("followup") != "dispatch-wait" or f.get("reason") not in WAIT_REASONS:
            continue
        if repo is not None and f.get("repo") != repo:
            continue
        a, b = _ts(f.get("from")), _ts(f.get("to"))
        if a is None or b is None:
            continue
        for day, s, e in _day_slices(a, b):
            if day in waited:
                waited[day][f["reason"]] += (e - s).total_seconds() / 3600
    rows = []
    for day in days:
        busy = weighted = 0.0
        level = 0
        points = sorted(edges[day], key=lambda e: (e[0], e[1]))
        for i, (t, delta) in enumerate(points):
            level += delta
            if i + 1 < len(points) and level > 0:
                seconds = (points[i + 1][0] - t).total_seconds()
                busy += seconds
                weighted += level * seconds
        specs = sorted(shipped[day])
        rows.append({"day": day.isoformat(), "shipped": len(specs), "specs": specs,
                     "mean_running": round(weighted / busy, 2) if busy else None,
                     "waited_h": {k: round(v, 1) for k, v in waited[day].items()}})
    return {"days": rows}


def _parallel_lines(parallel: dict) -> list[str]:
    lines = ["Parallel ship units (spec 270):"]
    for d in parallel["days"]:
        nums = ", ".join(s.split("-", 1)[0] for s in d["specs"])
        mean = "–" if d["mean_running"] is None else f"{d['mean_running']:.1f}"
        waits = ", ".join(f"{k} {v:.1f} h" for k, v in d["waited_h"].items())
        lines.append(f"  {d['day']}  shipped {d['shipped']}" + (f" ({nums})" if nums else "") + f"  at once {mean}  waited {waits}")
    return lines


def render_text(agg: dict) -> str:
    w = agg["window"]
    lines = [f"Runs {w['since']} to {w['until']} ({w['days']} days) in {w['store']}" + (f", repo {w['repo']}" if w["repo"] else "")
             + f": {w['records']} record(s); {w['malformed']} malformed line(s) skipped",
             "Runs per kind and outcome:"]
    lines += [f"  {kind}: {_pairs(outcomes)}" for kind, outcomes in agg["runs"].items()] or ["  none"]
    if "build_paths" in agg:
        lines += _build_path_lines(agg["build_paths"])
    pw = agg["pr_wait"]
    lines.append("pr-wait results: " + (", ".join(f"{k} {n}" for k, n in pw["results"].items()) if any(pw["results"].values()) else "none"))
    po = agg["pr_wait_outcome"]
    p90 = f"{po['success_p90_min']:.1f} min" if po["success_p90_min"] is not None else "none"
    lines.append("pr-wait outcome: " + (
        f"{po['unsettled_share'] * 100:.1f} % neither green nor merged (n={po['waits']}), p90 of green or merged waits {p90}"
        if po["waits"] else "none"))
    lines.append("Red checks: " + (", ".join(f"{c['check']} {c['count']}" for c in pw["red_checks"]) or "none"))
    lines.append("Phases (median / p90):")
    lines += [f"  {n}: {_dur(p['median_s'])} / {_dur(p['p90_s'])} (n={p['count']})" for n, p in agg["phases"].items()] or ["  none"]
    lines += _lands_lines(agg.get("lands"))
    lines.append(f"Escalations per cause: {_pairs(agg['causes'])}")
    lines.append(f"environment stops after a passed probe: {agg.get('probe_missed', 0)}")   # AC-297.8
    lines.append("Top escalation reasons:")
    lines += [f"  {e['count']}  {e['reason']}" for e in agg["escalations"]] or ["  none"]
    lines += _unclassified_lines(agg["unclassified"])
    if "classified_spend_share" in agg:
        share = agg["classified_spend_share"]
        lines.append("classified escalated headless spend: " + ("none" if share is None else f"{100 * share:.1f} %"))
    lines.append(f"Reruns by reason: {_pairs(agg['reruns']['by_reason'])}")
    lines.append(f"Reruns by check: {_pairs(agg['reruns']['by_check'])}")
    lines.append("Filed issues: " + ", ".join(f"{k} {n}" for k, n in agg["filed"].items()))
    lines += runs_usage_report.render_usage_lines(agg["usage"])
    if "unattended_ships" in agg:
        lines += _unattended_lines(agg["unattended_ships"])
    if "parallel_ships" in agg:
        lines += _parallel_lines(agg["parallel_ships"])
    if "deferred_test_approvals" in agg:
        d = agg["deferred_test_approvals"]
        lines.append(f"deferred test approvals: {d['total']} (assertions kept {d['assertions_kept']}, answer {d['answer']}; "
                     f"confirmed {d['confirmed']}, reverted {d['reverted']}, pending {d['pending']})")
        lines.append("deferred share of frozen-test changes: " + ("none" if d["deferred_share"] is None else f"{100 * d['deferred_share']:.1f} %"))
    if "spec_corrections" in agg:
        lines.append(corrections_line(agg["spec_corrections"]))
    if "frozen_test_decisions" in agg:
        f = agg["frozen_test_decisions"]
        lines.append(f"frozen-test decisions: {f['decisions']} over {f['specs']} specs (repeats folded: {f['repeats_folded']})")
    if "frozen_test_recorded_approvals" in agg:
        lines.append(recorded_approvals_line(agg["frozen_test_recorded_approvals"]))
    validation = agg.get("validation") or {}
    if validation.get("rules"):
        lines.append("Validation checks per rule: " + "; ".join(
            f"{rule} " + ", ".join(f"{d} {n}" for d, n in counts.items()) for rule, counts in validation["rules"].items()))
        lines.append(f"Validation misses per rule: {_pairs(validation['misses'])}")
    if "person" in agg:
        lines += _person_lines(agg["person"])
    if "chains" in agg:
        lines += runs_chains.chain_lines(agg["chains"])
    lines.append(f"Buffered locally, not included: {agg['buffered']} record(s) (cplat platform runs flush)")
    return "\n".join(lines)


# ---------------- agent report (spec 089) ----------------

ROLE_METRICS = {"architect": ("out_of_plan", "merge_conflicts", "replans"),
                "coder": ("fix_rounds", "red_ci", "findings", "refused_test_diffs"),
                "quality": ("refused_test_diffs",), "tester": ("tester_events",)}
FIX_CAUSES = ("lint/type", "test", "ci", "verification")
SEVERITIES = ("not met", "partial", "deviation")
TESTER_REASONS = ("untraced", "wrong failure")
FEW_RUNS = 5
TOP_CAUSES = 3


def _r(x: float) -> float:
    return round(x, 3)


def _s(value) -> str:
    return feedback.redact(str(value))[:200]


def _pattern(path) -> str:
    path = str(path)
    parent, _, name = path.rpartition("/")
    dot = name.rfind(".")
    suffix = name[dot:] if dot > 0 else ""
    if suffix:
        return f"{parent}/*{suffix}" if parent else f"*{suffix}"
    return f"{parent}/*" if parent else "*"


def _labels(ev: dict) -> list[str]:
    k = ev.get("kind")
    if k == "out-of-plan":
        return [f"out-of-plan {_pattern(ev.get('path'))}"]
    if k == "merge-conflict":
        return [f"merge-conflict {p}" for p in sorted({_pattern(x) for x in _list(ev.get("paths"))})]
    if k == "fix-round":
        return [f"fix-round {ev.get('cause')}"]
    if k == "red-ci":
        return [f"red-ci {ev.get('check')}"]
    if k == "finding":
        return [f"{ev.get('severity')} {ev.get('criterion') or ev.get('task')}"]
    if k == "refused-test-diff":
        return [f"refused-test-diff {ev.get('file')}"]
    if k == "tester":
        if ev.get("reason") == "rules finding":
            return [f"rules finding {ev.get('rule')}"]
        return [f"{ev.get('reason')} {ev.get('criterion') if ev.get('reason') == 'untraced' else ev.get('test')}"]
    return []


def _avg(total: float, runs: int) -> float | None:
    return _r(total / runs) if runs else None


def _metrics(role: str, group: list[tuple[dict, list[dict]]]) -> dict:
    """group: [(record, events of the row's entries in it)]. Per-metric averages over the runs that measured it."""
    def measured(metric):
        return [evs for r, evs in group if metric in _list((r.get("agent_metrics") or {}).get("measured"))]

    def count(evs, kind, **where):
        return sum(1 for e in evs if e.get("kind") == kind and all(e.get(k) == v for k, v in where.items()))

    out: dict = {}
    for metric in ROLE_METRICS.get(role, ()):
        runs_ = measured(metric)
        n = len(runs_)
        if metric == "out_of_plan":
            out[metric] = {"runs": n, "avg": _avg(sum(count(e, "out-of-plan") for e in runs_), n)}
        elif metric == "merge_conflicts":
            total = sum(count(e, "merge-conflict") for e in runs_)
            res = sum(count(e, "merge-conflict", outcome="resolved") for e in runs_)
            out[metric] = {"runs": n, "avg": _avg(total, n), "resolved_share": _r(res / total) if total else None}
        elif metric == "replans":
            out[metric] = {"runs": n, "avg": _avg(sum(count(e, "re-plan") for e in runs_), n)}
        elif metric == "fix_rounds":
            out[metric] = {"runs": n, "avg": _avg(sum(count(e, "fix-round") for e in runs_), n),
                           "by_cause": {c: _avg(sum(count(e, "fix-round", cause=c) for e in runs_), n) for c in FIX_CAUSES}}
        elif metric == "red_ci":
            out[metric] = {"runs": n, "avg": _avg(sum(count(e, "red-ci") for e in runs_), n)}
        elif metric == "findings":
            def sev(p, s_):
                return _avg(sum(count(e, "finding", **{"pass": p, "severity": s_}) for e in runs_), n)
            out[metric] = {"runs": n,
                           "avg": _avg(sum(count(e, "finding", **{"pass": "first"}) for e in runs_), n),
                           "by_severity": {s_: sev("first", s_) for s_ in SEVERITIES},
                           "after_fix": {"avg": _avg(sum(count(e, "finding", **{"pass": "after fix"}) for e in runs_), n),
                                         "by_severity": {s_: sev("after fix", s_) for s_ in SEVERITIES}}}
        elif metric == "refused_test_diffs":
            out[metric] = {"runs": n, "avg": _avg(sum(count(e, "refused-test-diff") for e in runs_), n)}
        elif metric == "tester_events":
            out[metric] = {"runs": n, "avg": _avg(sum(count(e, "tester") for e in runs_), n),
                           "by_reason": {t: _avg(sum(count(e, "tester", reason=t) for e in runs_), n) for t in TESTER_REASONS}}
    return out


def _rework(metrics: dict) -> float:
    total = sum((m.get("avg") or 0) for m in metrics.values())
    total += ((metrics.get("findings") or {}).get("after_fix") or {}).get("avg") or 0
    return _r(total)


def _top_causes(group: list[tuple[dict, list[dict]]]) -> list[dict]:
    counts: Counter = Counter()
    latest: dict[str, tuple] = {}
    for r, evs in group:
        key = (str(r.get("ended_at") or ""), str(r.get("run_id") or ""))
        for e in evs:
            for lab in _labels(e):
                lab = _s(lab)
                counts[lab] += 1
                if lab not in latest or key > latest[lab][0]:
                    latest[lab] = (key, r.get("run_id"))
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_CAUSES]
    return [{"cause": lab, "count": n, "run_id": latest[lab][1]} for lab, n in top]


def _vkey(v):
    try:
        return (0, core.vtuple(v), "")
    except (ValueError, AttributeError):
        return (1, (), str(v))


def aggregate_agents(records: list[dict], *, malformed: int, buffered: int, since_days: int, repo: str | None,
                     agent: str | None, shape: str | None, by_version: bool, store: str, now: datetime.datetime) -> dict:
    kept = select(records, since_days=since_days, repo=repo, now=now)
    groups: dict[tuple, dict] = {}
    for r in kept:
        entries = [e for e in _list(r.get("agents")) if isinstance(e, dict)
                   and all(isinstance(e.get(f), str) for f in ("agent", "shape", "model"))]
        version = (r.get("platform_version") if isinstance(r.get("platform_version"), str) else UNKNOWN) if by_version else None
        per_key: dict[tuple, list[dict]] = {}
        ids: dict[tuple, list[str]] = {}
        for e in entries:
            a = e["agent"]
            if agent is not None and (a != agent if ":" in agent else a.rpartition(":")[2] != agent):
                continue
            if shape is not None and e["shape"] != shape:
                continue
            k = (a, e["shape"], e["model"], version)
            per_key.setdefault(k, []).extend(x for x in _list(e.get("events")) if isinstance(x, dict))
            if isinstance(e.get("model_id"), str):
                ids.setdefault(k, []).append(e["model_id"])
        for k, evs in per_key.items():
            g = groups.setdefault(k, {"group": [], "ids": set()})
            g["group"].append((r, evs))
            g["ids"].update(ids.get(k, []))
    rows = []
    for (a, sh, model, version), g in groups.items():
        group = g["group"]
        metrics = _metrics(a.rpartition(":")[2], group)
        rows.append({
            "agent": _s(a), "shape": _s(sh), "model": _s(model), "platform_version": version,
            "model_ids": sorted(_s(i) for i in g["ids"]),
            "runs": len(group), "few_runs": len(group) < FEW_RUNS,
            "incomplete_runs": sum(1 for r, _ in group if (r.get("agent_metrics") or {}).get("complete") is False),
            "rework": _rework(metrics), "metrics": metrics, "top_causes": _top_causes(group),
        })
    ident = lambda r: (r["agent"], r["shape"], r["model"])  # noqa: E731
    if by_version:
        worst: dict[tuple, float] = {}
        for r in rows:
            worst[ident(r)] = max(worst.get(ident(r), 0.0), r["rework"])
        rows.sort(key=lambda r: (-worst[ident(r)], *ident(r), _vkey(r["platform_version"])))
    else:
        rows.sort(key=lambda r: (-r["rework"], *ident(r)))
    return {
        "window": {"since": (now.date() - datetime.timedelta(days=since_days)).isoformat(), "until": now.date().isoformat(),
                   "days": since_days, "repo": repo, "agent": agent, "shape": shape, "by_version": by_version,
                   "store": store, "records": len(kept), "malformed": malformed},
        "rows": rows,
        "buffered": buffered,
    }


def _a(x) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def render_agents_text(agg: dict) -> str:
    w = agg["window"]
    head = (f"Agents {w['since']} to {w['until']} ({w['days']} days) in {w['store']}"
            + (f", repo {w['repo']}" if w.get("repo") else "") + (f", agent {w['agent']}" if w.get("agent") else "")
            + (f", shape {w['shape']}" if w.get("shape") else "")
            + f": {w['records']} record(s); {w['malformed']} malformed line(s) skipped")
    lines = [head]
    for r in agg["rows"]:
        m = r["metrics"]
        title = f"{r['agent']} {r['shape']} {r['model']}" + (f" {r['platform_version']}" if r.get("platform_version") else "")
        lines.append(f"{title}: {r['runs']} run(s)" + (", few runs" if r["few_runs"] else "")
                     + (f", {r['incomplete_runs']} incomplete" if r["incomplete_runs"] else "") + f", rework {r['rework']:.2f}")
        if "out_of_plan" in m:
            share = m["merge_conflicts"]["resolved_share"]
            pct = "n/a" if share is None else f"{round(share * 100)}%"
            lines.append(f"  out-of-plan files {_a(m['out_of_plan']['avg'])} · merge conflicts {_a(m['merge_conflicts']['avg'])} "
                         f"(resolved {pct}) · re-plans {_a(m['replans']['avg'])}")
        elif "fix_rounds" in m:
            fr, f = m["fix_rounds"], m["findings"]
            lines.append(f"  fix rounds {_a(fr['avg'])} (" + ", ".join(f"{c} {_a(fr['by_cause'][c])}" for c in FIX_CAUSES)
                         + f") · red-CI rounds {_a(m['red_ci']['avg'])} · findings {_a(f['avg'])} ("
                         + ", ".join(f"{s_} {_a(f['by_severity'][s_])}" for s_ in SEVERITIES)
                         + f"; after fix {_a(f['after_fix']['avg'])}) · refused test diffs {_a(m['refused_test_diffs']['avg'])}")
        elif "tester_events" in m:
            t = m["tester_events"]
            lines.append(f"  tester events {_a(t['avg'])} (" + ", ".join(f"{x} {_a(t['by_reason'][x])}" for x in TESTER_REASONS) + ")")
        elif "refused_test_diffs" in m:
            lines.append(f"  refused test diffs {_a(m['refused_test_diffs']['avg'])}")
        causes = "; ".join(f"{c['count']}× {c['cause']} ({c['run_id']})" for c in r["top_causes"]) or "none"
        lines.append(f"  causes: {causes}")
    if not agg["rows"]:
        lines.append("  none")
    lines.append(f"Buffered locally, not included: {agg['buffered']} record(s) (cplat platform runs flush)")
    return "\n".join(lines)
