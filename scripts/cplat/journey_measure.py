"""`cplat platform runs journey measure` (spec 181): one recorded journey's wall clock split, tokens, questions and GitHub CI.

  cplat platform runs journey measure <session>[,<session>...] <start> <end> <owner/repo>... [--steps FILE] [--json]
                                      [--journey RUN_ID] [--records FILE]

<session> is a coordinator transcript without `.jsonl`; its subagents are `<session>/subagents/*.jsonl`. The repo sessions
come from the run records of the system and component ships; tokens count every session and its subagents, each message
once. Each minute counts once: a person, agents, then waiting (journey_timeline.split).
"""
from __future__ import annotations

import argparse
import collections
import datetime
import glob
import json
import os
import statistics
import sys
from pathlib import Path

import core
import core
import journey_sources
import journey_timeline
import runs
import runs_journey
import runs_usage
import usage_cost
from core import PlatformError

LABELS = [("ci", "CI"), ("deploy", "deploy"), ("promotion", "promo"), ("restore", "restore"), ("cluster", "cluster"),
          ("smoke", "smoke"), ("unattributed", "unattr"), ("no_transcript", "no-tr")]


def _epoch(t: datetime.datetime) -> float:
    return t.timestamp()


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat platform runs journey measure")
    p.add_argument("session")
    p.add_argument("start")
    p.add_argument("end")
    p.add_argument("repos", nargs="+")
    p.add_argument("--steps")
    p.add_argument("--json", action="store_true")
    p.add_argument("--journey")
    p.add_argument("--records")
    p.add_argument("--docs-correct", choices=["yes", "no"])
    return p


def _subagents(session: str) -> list[str]:
    return sorted(glob.glob(glob.escape(session) + "/subagents/*.jsonl"))


def _events(path: str):
    try:
        with open(path) as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict):
                    yield e
    except OSError:
        return


def _ts(e: dict) -> float | None:
    try:
        return journey_timeline.ts(e["timestamp"])
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


ACTORS = ("coordinator", "coordinator_subagents", "repo_sessions", "repo_subagents")


def tokens(groups: dict[str, list[str]], start: float, end: float) -> dict:
    """Tokens of the assistant messages in [start, end], each message id once; `by_actor` splits the total per group.

    `actors` adds per group the sessions (transcripts with a counted message), their calls, the median context of a
    session's first call (what every later call of it reads again) and the estimated cost; `cost_usd` is None when a
    model has no price."""
    seen: set[str] = set()
    tot: collections.Counter = collections.Counter()
    by_model: collections.Counter = collections.Counter()
    by_actor = {actor: 0 for actor in groups}
    actors = {actor: {"sessions": 0, "calls": 0, "tokens": 0, "start_context_median": 0, "cost_usd": 0.0} for actor in groups}
    prices = usage_cost.load_prices()
    unpriced: set[str] = set()
    for actor, paths in groups.items():
        firsts = []
        for path in paths:
            first = None
            for e in _events(path):
                t = _ts(e)
                if e.get("type") != "assistant" or t is None or not start <= t <= end:
                    continue
                m = e.get("message") or {}
                if not m.get("id") or m["id"] in seen:
                    continue
                seen.add(m["id"])
                u = m.get("usage") or {}
                n = {k: u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")}
                hour = ((u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0)
                for k, v in n.items():
                    tot[k] += v
                    by_actor[actor] += v
                tot["cache_write_1h"] += hour
                by_model[m.get("model", "?")] += n["output_tokens"]
                actors[actor]["calls"] += 1
                if first is None:
                    first = n["input_tokens"] + n["cache_creation_input_tokens"] + n["cache_read_input_tokens"]
                cost = usage_cost.model_cost(prices, m.get("model", "?"), n["input_tokens"], n["output_tokens"],
                                             n["cache_read_input_tokens"], n["cache_creation_input_tokens"], hour)
                if cost is not None:
                    actors[actor]["cost_usd"] += cost
                elif any(n.values()):           # a message without tokens (a failed call) costs nothing, priced or not
                    unpriced.add(actor)
            if first is not None:
                firsts.append(first)
        actors[actor].update(sessions=len(firsts), tokens=by_actor[actor],
                             start_context_median=int(statistics.median(firsts)) if firsts else 0)
    for actor, a in actors.items():
        a["cost_usd"] = None if actor in unpriced else round(a["cost_usd"], 2)
    total = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
    return {"api_calls": len(seen), "input": tot["input_tokens"], "cache_write": tot["cache_creation_input_tokens"],
            "cache_write_1h": tot["cache_write_1h"], "cache_read": tot["cache_read_input_tokens"], "output": tot["output_tokens"],
            "total": sum(tot[k] for k in total), "output_by_model": dict(by_model), "by_actor": by_actor, "actors": actors,
            "cost_usd": None if unpriced else round(sum(a["cost_usd"] for a in actors.values()), 2), "price_table": prices.taken}


def questions(sessions: list[str], start: float, end: float) -> dict:
    calls = asked = 0
    for s in sessions:
        for e in _events(s + ".jsonl"):
            content = (e.get("message") or {}).get("content")
            t = _ts(e)
            if e.get("type") != "assistant" or not isinstance(content, list) or t is None or not start <= t <= end:
                continue
            for c in content:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "AskUserQuestion":
                    calls += 1
                    asked += len((c.get("input") or {}).get("questions") or [None])
    return {"questions": asked, "rounds": calls}


def inputs(sessions: list[str], start: float, end: float) -> int:
    n = 0
    for s in sessions:
        last = None
        for e in _events(s + ".jsonl"):
            t = _ts(e)
            if t is None:
                continue
            content = (e.get("message") or {}).get("content")
            if e.get("type") == "assistant":
                last = t
            elif (e.get("type") == "user" and isinstance(content, str) and not e.get("isMeta") and last is not None
                  and not content.startswith("<") and start <= t <= end):
                n += 1
    return n


def merged_prs(repos: list[str]) -> list[dict]:
    """Every merged PR of the repos: {url, created, merged} (epoch seconds; url and created may be None)."""
    out = []
    for repo in repos:
        done = core.run(["gh", "pr", "list", "-R", repo, "--state", "merged", "--limit", "500", "--json", "mergedAt,createdAt,url"],
                        check=False)
        try:
            data = json.loads(done.stdout or "[]") if done.returncode == 0 else []
        except ValueError:
            data = []
        for p in data if isinstance(data, list) else []:
            when = journey_sources.parse_ts(p.get("mergedAt")) if isinstance(p, dict) else None
            if when:
                created = journey_sources.parse_ts(p.get("createdAt"))
                out.append({"url": p.get("url") if isinstance(p.get("url"), str) else None,
                            "created": _epoch(created) if created else None, "merged": _epoch(when)})
    return out


def merged_at(repos: list[str]) -> list[float]:
    """The merge times of every merged PR of the repos (epoch seconds)."""
    return [p["merged"] for p in merged_prs(repos)]


def github(repos: list[str], runs_found: list[dict], start: datetime.datetime, end: datetime.datetime,
           merges: list[float] | None = None) -> dict:
    merges = merged_at(repos) if merges is None else merges
    merged = sum(_epoch(start) <= t <= _epoch(end) for t in merges)
    spans, queue = [], 0.0
    for r in runs_found:
        created = journey_sources.parse_ts(r.get("createdAt"))
        began = journey_sources.parse_ts(r.get("startedAt")) or created
        updated = journey_sources.parse_ts(r.get("updatedAt"))
        if not (created and began and updated):
            continue
        spans.append((_epoch(began), _epoch(updated)))
        queue += max(0.0, _epoch(began) - _epoch(created))
    spans.sort()
    active, cur = 0.0, None
    for a, b in spans:
        if cur and a <= cur[1]:
            cur = (cur[0], max(cur[1], b))
        else:
            active += (cur[1] - cur[0]) if cur else 0
            cur = (a, b)
    active += (cur[1] - cur[0]) if cur else 0
    return {"merged_prs": merged, "runs": len(runs_found), "failed_runs": sum(r.get("conclusion") == "failure" for r in runs_found),
            "run_min": round(sum(b - a for a, b in spans) / 60), "queue_min": round(queue / 60), "ci_active_min": round(active / 60)}


def _steps(path: str, start: float, end: float) -> list[tuple[str, float, float]]:
    rows = []
    for line in Path(path).read_text().splitlines():
        if line.strip():
            at, _, label = line.partition("\t")
            rows.append((runs_journey.parse_time(at).timestamp(), label.strip()))
    out = []
    for i, (a, label) in enumerate(rows):
        b = rows[i + 1][0] if i + 1 < len(rows) else end
        a, b = max(a, start), min(b, end)
        if b > a:
            out.append((label, a, b))
    return out


def _iso(t: float) -> str:
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _journey_split(rec: dict, threads, evidence) -> dict:
    j = rec.get("journey") or {}

    def one(item):
        a, b = journey_sources.parse_ts(item.get("started_at")), journey_sources.parse_ts(item.get("ended_at"))
        if a is None or b is None or b <= a:
            return None
        return journey_timeline.split(threads, evidence, _epoch(a), _epoch(b))

    stages = {s["id"]: v for s in j.get("stages") or [] if isinstance(s, dict) and (v := one(s))}
    parts = {str(p["part"]): v for p in j.get("parts") or [] if isinstance(p, dict) and (v := one(p))}
    total = one(j.get("total") or {})
    return {"stages": stages, "parts": parts, "total": total}


DOCS_KILL_SHARE = 0.05   # spec 261: a docs step over this share of a journey's tokens must have produced correct docs


def _docs_windows(tree: list[dict]) -> list[tuple[float, float, list[str]]]:
    """Per `build:docs` phase: its window and the session ids of the record that ran it (not those of the other repos)."""
    out = []
    for rec in tree:
        for ph in rec.get("phases") or []:
            if isinstance(ph, dict) and ph.get("name") == "build:docs":
                a = journey_sources.parse_ts(ph.get("started_at"))
                b = journey_sources.parse_ts(ph.get("ended_at") or rec.get("ended_at"))
                if a and b and b > a:
                    out.append((_epoch(a), _epoch(b), journey_sources._sessions(rec)))
    return out


def _docs_step(tree: list[dict], repo_sess: list[dict], total: int, correct: str | None) -> dict:
    """The docs step of a journey: tokens and time of the `build:docs` phases, its share, and the keep/remove verdict (spec 261)."""
    windows = _docs_windows(tree)
    flag = None if correct is None else correct == "yes"
    if not windows:
        return {"ran": False, "tokens": 0, "share": 0.0, "duration_s": 0.0, "correct": flag, "verdict": "keep"}
    by_id = {rs["session"]: str(rs["path"]) for rs in repo_sess if rs["path"] is not None}
    tok, cost = 0, 0.0
    for a, b, ids in windows:
        own = [by_id[i] for i in dict.fromkeys(ids) if i in by_id]
        group = {"repo_sessions": own, "repo_subagents": [p for f in own for p in _subagents(f[:-len(".jsonl")])]}
        t = tokens(group, a, b)
        tok += t["total"]
        cost = None if cost is None or t["cost_usd"] is None else cost + t["cost_usd"]
    share = round(tok / total, 3) if total else 0.0
    if share <= DOCS_KILL_SHARE or flag is True:
        verdict = "keep"
    else:
        verdict = "unjudged" if flag is None else "remove"
    return {"ran": True, "tokens": tok, "share": share, "duration_s": round(sum(b - a for a, b, _ in windows), 1),
            "cost_usd": None if cost is None else round(cost, 2), "correct": flag, "verdict": verdict}


def _docs_issue(journey: str, step: dict) -> None:
    import feedback
    title = f"Remove the docs step: journey {journey} spent {step['share'] * 100:.1f}% of its tokens on it"
    found = core.run(["gh", "issue", "list", "-R", f"{feedback.HOST}/{feedback.REPO}", "--state", "open", "--search", f"{title} in:title",
                      "--json", "title,number"], check=False, env={"GH_HOST": feedback.HOST})
    try:
        titles = [i.get("title") for i in json.loads(found.stdout or "[]") if isinstance(i, dict)]
    except ValueError:
        titles = []
    if title not in titles:
        feedback.create_issue(title, f"The docs step took {step['tokens']} tokens ({step['share'] * 100:.1f}% of the journey, threshold "
                              f"{DOCS_KILL_SHARE * 100:.0f}%) and its docs were judged not correct. Remove the step (spec 261, AC-261.13).",
                              ["improvement"])


def _fmt_row(label: str, s: dict, tok: int) -> str:
    w = s["waiting"]
    cells = [s["wall_min"], s["person_min"], s["agents_min"], s["agents"]["coordinator"], s["agents"]["children"],
             *[w[k] for k, _ in LABELS]]
    return f"{label[:32]:32} " + " ".join(f"{c:>7.1f}" for c in cells) + f" {tok / 1e6:>6.1f} M"


def _print_text(result: dict) -> None:
    w, t, g, q = result["wall"], result["tokens"], result["github"], result["questions"]
    wait = ", ".join(f"{label} {w['waiting'][k]}" for k, label in LABELS)
    print(f"wall clock {w['wall_min']:.0f} min, {w['subagents']} subagents, {w['repo_sessions']} repo sessions, {w['inputs']} inputs")
    print(f"  person {w['person_min']}, agents {w['agents_min']} (coordinator {w['agents']['coordinator']} / children "
          f"{w['agents']['children']}), waiting {w['waiting_min']} ({wait})")
    print(f"tokens {t['total'] / 1e6:.1f} M in {t['api_calls']} calls: input {t['input']}, cache write {t['cache_write']},"
          f" cache read {t['cache_read']}, output {t['output']}; output by model {t['output_by_model']}")
    a = t["by_actor"]
    print(f"  coordinator {a['coordinator'] / 1e6:.1f} M, its subagents {a['coordinator_subagents'] / 1e6:.1f} M,"
          f" repo sessions {a['repo_sessions'] / 1e6:.1f} M, their subagents {a['repo_subagents'] / 1e6:.1f} M")
    cost = "unknown (a model has no price)" if t["cost_usd"] is None else f"USD {t['cost_usd']:.2f}"
    print(f"  est. cost {cost} (prices of {t['price_table']}; 1-hour cache writes {t['cache_write_1h']})")
    for actor, d in t["actors"].items():
        usd = "" if d["cost_usd"] is None else f", USD {d['cost_usd']:.2f}"
        print(f"  {actor:22} {d['sessions']:>3} sessions {d['calls']:>4} calls, first-call context median "
              f"{d['start_context_median'] / 1e3:.1f} k, {d['tokens'] / 1e6:.1f} M{usd}")
    print(f"github {g['merged_prs']} merged PRs, {g['runs']} runs ({g['failed_runs']} failed), {g['run_min']} min run,"
          f" {g['queue_min']} min queued, CI active {g['ci_active_min']} min")
    print(f"questions {q['questions']} in {q['rounds']} rounds")
    d = result["docs_step"]
    usd = "" if d.get("cost_usd") is None else f", USD {d['cost_usd']:.2f}"
    print("docs step: did not run" if not d["ran"] else
          f"docs step: {d['tokens']} tokens{usd} ({d['share'] * 100:.1f}% of the journey), {d['duration_s']}s, verdict {d['verdict']}")
    if "steps" in result:
        names = ["wall", "person", "agents", "coord", "child", *[label for _, label in LABELS]]
        print(f"{'step':32} " + " ".join(f"{n:>7}" for n in names) + f" {'tokens':>8} {'PRs':>4}")
        for r in result["steps"]:
            print(_fmt_row(r["step"], r, r["tokens"]) + f" {r['merged_prs']:>4}")
        print(_fmt_row("total", result["steps_total"], result["steps_total"]["tokens"]))


def main(argv: list[str]) -> int:
    ns = _parser().parse_args(argv)
    start_dt, end_dt = runs_journey.parse_time(ns.start), runs_journey.parse_time(ns.end)
    start, end = _epoch(start_dt), _epoch(end_dt)
    sessions = ns.session.split(",")
    for s in sessions:
        if not os.path.exists(s + ".jsonl"):
            raise PlatformError(f"coordinator transcript not found: {s}.jsonl", hint="pass the path without .jsonl")
    records, followups = journey_sources.load_records(start_dt, end_dt, Path(ns.records) if ns.records else None)
    record = None
    if ns.journey:
        record = journey_sources.journey_record(records + followups, ns.journey)
        if record is None:
            raise PlatformError(f"journey record not found: {ns.journey}",
                                hint="check the run id, or pass --records FILE with the saved records")
    warnings: list[str] = []
    coord_ids = [Path(s).name for s in sessions]
    tree = journey_sources.system_tree(records, coord_ids, ns.repos, start_dt, end_dt)
    if not tree:
        warnings.append(journey_sources.NO_RECORD_WARNING)
    repo_sess, missing = journey_sources.repo_sessions(tree, coord_ids, runs_usage.projects_root(), (start_dt, end_dt))
    warnings += missing

    threads = []
    paths: dict[str, list[str]] = {actor: [] for actor in ACTORS}
    paths["coordinator"] = [s + ".jsonl" for s in sessions]
    n_sub = 0
    for s in sessions:
        threads.append(journey_timeline.read_thread(s + ".jsonl", role="coordinator", main=True))
        for p in _subagents(s):
            threads.append(journey_timeline.read_thread(p, role="coordinator", main=False))
            paths["coordinator_subagents"].append(p)
            n_sub += 1
    no_tr = []
    for rs in repo_sess:
        if rs["path"] is None:
            if rs["span"]:
                no_tr.append((_epoch(rs["span"][0]), _epoch(rs["span"][1])))
            continue
        base = str(rs["path"])[:-len(".jsonl")]
        threads.append(journey_timeline.read_thread(rs["path"], role="child", main=False))
        paths["repo_sessions"].append(str(rs["path"]))
        for p in _subagents(base):
            threads.append(journey_timeline.read_thread(p, role="child", main=False))
            paths["repo_subagents"].append(p)
            n_sub += 1
    kinds = [(_epoch(a), _epoch(b), k) for a, b, k in journey_sources.record_evidence(records, tree, ns.repos, start_dt, end_dt)]
    prs = merged_prs(ns.repos)
    kinds += journey_timeline.land_evidence(threads, {p["url"]: (p["created"], p["merged"]) for p in prs if p["url"]})
    runs_found, action_spans = journey_sources.actions(ns.repos, start_dt, end_dt)
    evidence = journey_timeline.Evidence(no_transcript=no_tr, kinds=kinds, actions=[(_epoch(a), _epoch(b)) for a, b in action_spans])

    for line in warnings:
        print(line, file=sys.stderr)

    wall = journey_timeline.split(threads, evidence, start, end)
    merges = [p["merged"] for p in prs]
    result: dict = {
        "window": {"started_at": _iso(start), "ended_at": _iso(end)},
        "wall": {**wall, "subagents": n_sub, "repo_sessions": len(repo_sess), "inputs": inputs(sessions, start, end)},
        "tokens": tokens(paths, start, end), "questions": questions(sessions, start, end),
        "github": github(ns.repos, runs_found, start_dt, end_dt, merges), "warnings": warnings}
    result["docs_step"] = _docs_step(tree, repo_sess, result["tokens"]["total"], ns.docs_correct)
    if ns.steps:
        rows = []
        for label, a, b in _steps(ns.steps, start, end):
            tok = tokens(paths, a, b)
            rows.append({"step": label, "started_at": _iso(a), "ended_at": _iso(b),
                         **journey_timeline.split(threads, evidence, a, b), "tokens": tok["total"], "api_calls": tok["api_calls"],
                         "tokens_by_actor": tok["by_actor"], "cost_usd": tok["cost_usd"],
                         "merged_prs": sum(a <= t <= b for t in merges)})
        result["steps"] = rows
        if rows:
            first = rows[0]
            a = journey_sources.parse_ts(first["started_at"])
            tot = tokens(paths, _epoch(a), end)
            result["steps_total"] = {**journey_timeline.split(threads, evidence, _epoch(a), end), "tokens": tot["total"],
                                     "api_calls": tot["api_calls"], "tokens_by_actor": tot["by_actor"]}
        else:
            result["steps_total"] = {**journey_timeline.split(threads, evidence, start, start), "tokens": 0, "api_calls": 0,
                                     "tokens_by_actor": {actor: 0 for actor in ACTORS}}
    message = None
    if record is not None:
        warning = runs.followup(ns.journey, "journey_split", {"split": _journey_split(record, threads, evidence)})
        result["journey"] = {"run_id": ns.journey, "written": warning is None}
        message = f"journey split written to {ns.journey}" if warning is None else warning
        runs.followup(ns.journey, "docs_step", {"docs_step": result["docs_step"]})
        if result["docs_step"]["verdict"] == "remove":
            _docs_issue(ns.journey, result["docs_step"])
    if ns.json:
        print(json.dumps(result, indent=2))
    else:
        _print_text(result)
        if message:
            print(message)
    return 0
