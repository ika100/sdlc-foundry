"""Spec 291: the comparison report (AC-291.8, AC-291.9).

  aggregate(comparison, recs, followups, tasks) -> dict     the `--json` shape
  render(agg) -> str                                        the text report

Both are pure: no I/O, no clock. Figures come from the valid current runs of the nine cells; trial runs appear only under
`trials`. The design (291, "Report") defines every line.
"""
from __future__ import annotations

import collections
import statistics
from collections.abc import Iterable
from typing import Any

import compare_records as cr

SELECTION_NOTE = "tasks selected: plain failed each at least once in three trial runs, so these pass rates do not describe everyday work"
CLEAR_GAP = 5
PAIRS = (("plain", "light"), ("plain", "full"), ("light", "full"))
METRICS = (("cost_usd", "cost"), ("tokens", "tokens"), ("minutes", "minutes"))
NO_CLEAR = "no clear difference ({a} of 9 vs {b} of 9): nine runs per setup cannot show a smaller gap"
TOO_EASY = "every run passed: these tasks are too easy to show a quality difference"


def _bench(rec: dict) -> dict:
    return cr._bench(rec)


def _number(rec: dict, key: str) -> float | int | None:
    value = _bench(rec).get(key)
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _stats(recs: list[dict], key: str) -> dict:
    values = [v for v in (_number(r, key) for r in recs) if v is not None]
    if not values:
        return {"median": None, "low": None, "high": None}
    return {"median": statistics.median(values), "low": min(values), "high": max(values)}


def _models(recs: list[dict]) -> dict:
    main: collections.Counter = collections.Counter()
    subs: dict[str, collections.Counter] = {}
    for r in sorted(recs, key=cr._order):
        ids = (_bench(r).get("loaded") or {}).get("model_ids") or {}
        if ids.get("main"):
            main[str(ids["main"])] += 1
        for agent, model in (ids.get("subagents") or {}).items():
            subs.setdefault(str(agent), collections.Counter())[str(model)] += 1
    return {"main": [m for m, _ in main.most_common()], "subagents": {a: [m for m, _ in c.most_common()] for a, c in sorted(subs.items())}}


def _cell(recs: list[dict], comparison: str, task: Any, name: str, setup: str) -> tuple[list[dict], int]:
    """(the valid current runs of the cell, the number of invalid runs of the cell)."""
    mine = [r for r in recs if cr._kept(r) and _bench(r).get("comparison") == comparison and _bench(r).get("task") == name
            and not _bench(r).get("trial") and _bench(r).get("setup") == setup]
    invalid = sum(1 for r in mine if _bench(r).get("valid") is not True)
    if task is not None:
        return cr.valid_cell(recs, comparison, task, setup), invalid
    valid = sorted((r for r in mine if _bench(r).get("valid") is True), key=cr._order)
    return valid[-cr.RUNS_PER_CELL:], invalid


def _cell_figures(valid: list[dict], invalid: int) -> dict:
    passed = sum(1 for r in valid if cr._passed(r))
    reasons = collections.Counter(str(_bench(r).get("person_reason") or "unknown") for r in valid if _bench(r).get("person_needed") == "yes")
    return {"passed": passed, "done": len(valid), "pass_all": len(valid) == cr.RUNS_PER_CELL and passed == len(valid),
            "cost_usd": _stats(valid, "cost_usd"), "tokens": _stats(valid, "tokens"), "minutes": _stats(valid, "minutes"),
            "person_needed": {"count": sum(reasons.values()), "reasons": dict(reasons)}, "invalid": invalid,
            "model_ids": _models(valid), "run_ids": [str(r["run_id"]) for r in valid]}


def _spread(stat: dict) -> float:
    return stat["high"] - stat["low"]


def _differs(a: dict, b: dict) -> str:
    if a["median"] is None or b["median"] is None:
        return "none"
    if abs(a["median"] - b["median"]) > max(_spread(a), _spread(b)):
        return "a lower" if a["median"] < b["median"] else "b lower"
    return "none"


def _pair(a: str, b: str, setups: dict) -> dict:
    pa, pb = setups[a]["passed"], setups[b]["passed"]
    clear = ""
    if pa - pb >= CLEAR_GAP:
        clear = a
    elif pb - pa >= CLEAR_GAP:
        clear = b
    tasks = {t: {key: _differs(cell[key], setups[b]["tasks"][t][key]) for key, _ in METRICS}
             for t, cell in setups[a]["tasks"].items() if t in setups[b]["tasks"]}
    return {"a": a, "b": b, "passed_a": pa, "passed_b": pb, "clear": bool(clear), "better": clear or None, "tasks": tasks}


def _verdict(setups: dict, valid_runs: int, complete: bool) -> str:
    if not complete:
        return f"no decision: {valid_runs} of {cr.TOTAL_RUNS} valid runs"
    p = {s: setups[s]["passed"] for s in cr.SETUPS}
    if p["plain"] >= p["light"] and p["plain"] >= p["full"]:
        return "plain did at least as well as light and full"
    if p["light"] >= p["full"]:
        return "light did at least as well as full"
    if p["full"] - p["plain"] >= CLEAR_GAP and p["full"] - p["light"] >= CLEAR_GAP:
        return "full clearly better than light and plain"
    return "no decision: the difference is within noise"


def _short(sha: Any) -> str:
    return str(sha or "")[:7]


def _samples(mine: list[dict]) -> tuple[list[dict], list[str]]:
    """Per sample repo: the start revision of a run without adoption (else any start revision) and the adoption revision."""
    by_repo: dict[str, dict] = {}
    for r in sorted(mine, key=cr._order):
        sample = _bench(r).get("sample") or {}
        repo = str(sample.get("repo") or "")
        if not repo:
            continue
        found = by_repo.setdefault(repo, {"repo": repo, "rev": "", "adopted": None})
        if sample.get("adoption_rev"):
            found["adopted"] = _short(sample["adoption_rev"])
        if sample.get("start_rev") and (not sample.get("adoption_rev") or not found["rev"]):
            found["rev"] = _short(sample["start_rev"])
    notes = [f"adoption of {s['repo']}: a one-time effort outside these figures" for s in by_repo.values() if s["adopted"]]
    return list(by_repo.values()), notes


def _trials(comparison: str, recs: list[dict], followups: list[dict], tasks: list[Any]) -> list[dict]:
    out: list[dict] = []
    for task in tasks:
        mine = [r for r in cr._of(recs, comparison, task.name, True)]
        if not mine:
            continue
        valid = cr.valid_trials(recs, comparison, task) or sorted(cr._valid_trials_any(recs, comparison, task), key=cr._order)[-cr.TRIAL_RUNS:]
        ok, reason = cr.qualification(task, comparison, recs, followups)
        cost = sum(float(c) for c in (_number(r, "cost_usd") for r in mine) if c is not None)
        out.append({"task": task.name, "passed": sum(1 for r in valid if cr._passed(r)), "qualified": ok, "reason": reason,
                    "cost_usd": cost, "run_ids": [str(r["run_id"]) for r in valid]})
    return out


def aggregate(comparison: str, recs: list[dict], followups: list[dict], tasks: Iterable[Any]) -> dict:
    """The report of one comparison as plain data (the `--json` shape)."""
    tasks = list(tasks)
    mine = [r for r in recs if cr._kept(r) and _bench(r).get("comparison") == comparison]
    by_name = {t.name: t for t in tasks}
    names = [t.name for t in tasks if any(_bench(r).get("task") == t.name and not _bench(r).get("trial") for r in mine)]
    for r in sorted(mine, key=cr._order):
        name = str(_bench(r).get("task"))
        if not _bench(r).get("trial") and name not in names:
            names.append(name)
    setups: dict[str, dict] = {}
    for setup in cr.SETUPS:
        cells = {n: _cell_figures(*_cell(recs, comparison, by_name.get(n), n, setup)) for n in names}
        setups[setup] = {"passed": sum(c["passed"] for c in cells.values()), "done": sum(c["done"] for c in cells.values()), "tasks": cells}
    valid_runs = sum(s["done"] for s in setups.values())
    complete = valid_runs == cr.TOTAL_RUNS and all(c["done"] == cr.RUNS_PER_CELL for s in setups.values() for c in s["tasks"].values())
    samples, adoption = _samples(mine)
    commits: list[str] = []
    for r in sorted(mine, key=cr._order):
        commit = _short((_bench(r).get("platform") or {}).get("commit"))
        if commit and commit not in commits:
            commits.append(commit)
    newest = sorted(mine, key=cr._order)[-1:] or [{}]
    return {"comparison": comparison, "model": next((_bench(r).get("model") for r in newest if _bench(r).get("model")), None),
            "platform_commits": commits, "samples": samples, "prices_taken": _bench(newest[0]).get("prices_taken"),
            "selection_note": SELECTION_NOTE, "adoption_note": adoption, "setups": setups,
            "pairs": [_pair(a, b, setups) for a, b in PAIRS] if complete else [], "trials": _trials(comparison, recs, followups, tasks),
            "verdict": _verdict(setups, valid_runs, complete),
            "too_easy": complete and all(s["passed"] == s["done"] for s in setups.values()), "valid_runs": valid_runs}


# ---- text -------------------------------------------------------------------------------------------------------------------

def _usd(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def _count(value: float | None) -> str:
    return "-" if value is None else f"{round(value):,}"


def _minutes(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def _fig(stat: dict, fmt: Any) -> str:
    return f"{fmt(stat['median'])} ({fmt(stat['low'])}–{fmt(stat['high'])})"


def _models_text(models: dict) -> str:
    main = "/".join(models["main"]) or "-"
    subs = ", ".join(f"{a} {'/'.join(ids)}" for a, ids in models["subagents"].items())
    return f"models main {main}" + (f", subagents {subs}" if subs else "")


def _task_line(name: str, c: dict) -> str:
    person = c["person_needed"]
    why = ", ".join(f"{k} {v}" for k, v in person["reasons"].items())
    return (f"  {name}: {c['passed']} of {c['done']} passed, pass^3 {'yes' if c['pass_all'] else 'no'}; "
            f"cost USD {_fig(c['cost_usd'], _usd)}, tokens {_fig(c['tokens'], _count)}, minutes {_fig(c['minutes'], _minutes)}; "
            f"person needed {person['count']}" + (f" ({why})" if why else "") + f"; invalid {c['invalid']}; {_models_text(c['model_ids'])}")


def _pair_text(p: dict) -> list[str]:
    head = f"{p['a']} vs {p['b']}: "
    if p["clear"]:
        head += f"{p['passed_a']} of 9 vs {p['passed_b']} of 9 passed: {p['better']} clearly better"
    else:
        head += f"{p['passed_a']} of 9 vs {p['passed_b']} of 9 passed: " + NO_CLEAR.format(a=p["passed_a"], b=p["passed_b"])
    lines = [head]
    for task, diffs in p["tasks"].items():
        parts = []
        for key, label in METRICS:
            d = diffs[key]
            parts.append(f"{label} different ({p['a'] if d == 'a lower' else p['b']} lower)" if d != "none" else f"{label} no difference")
        lines.append(f"  {task}: " + ", ".join(parts))
    return lines


def render(agg: dict) -> str:
    """The text report."""
    samples = ", ".join(f"{s['repo']}@{s['rev']}" + (f" (adopted {s['adopted']})" if s["adopted"] else "") for s in agg["samples"])
    lines = [f"comparison {agg['comparison']} of {agg['model']}",
             f"platform {', '.join(agg['platform_commits'])}; samples {samples}; prices of {agg['prices_taken']}",
             agg["selection_note"], *agg["adoption_note"]]
    for setup, s in agg["setups"].items():
        lines.append(f"{setup}: {s['passed']} of {s['done']} passed")
        lines.extend(_task_line(name, c) for name, c in s["tasks"].items())
    for p in agg["pairs"]:
        lines.extend(_pair_text(p))
    if agg["trials"]:
        lines.append("trials:")
        for t in agg["trials"]:
            state = "qualified" if t["qualified"] else f"not qualified: {t['reason']}"
            lines.append(f"  {t['task']}: {t['passed']} of 3 passed, {state}, USD {_usd(t['cost_usd'])}")
    lines.append(agg["verdict"])
    if agg["too_easy"]:
        lines.append(TOO_EASY)
    return "\n".join(lines) + "\n"
