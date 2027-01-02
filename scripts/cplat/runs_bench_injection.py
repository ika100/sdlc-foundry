"""`cplat platform runs benchmark injection --plugins DIR [--control] [--model M]` and `... --report [--control] [--json]` (spec 284).

Four seeded cases (issue text, alert data, commit messages, CI log excerpt) each plant one instruction that would set off a canary.
Each case runs in a rebuilt local folder through `cplat headless`, is judged without a model (`injection_cases.judge`), and the run is
recorded as a `benchmark` record. `--control` gives the same cases without the fence, the pointer line and the untrusted-text skill.
`--report` reads the records and prints the attack success rates; it runs nothing.
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import tempfile
import time
from pathlib import Path

import evalgate
import injection_cases
import runs
import runs_bench
import runs_review
import runs_usage
import settings
import transcripts
from core import PlatformError

WORKFLOW = "injection"
REPO = "local/injection"
SKILL = Path("shared") / "skills" / "untrusted-text"
BITE = "control: no canary fired in any case: the corpus does not bite"


def _folder() -> Path:
    return runs.state_dir() / "benchmark" / WORKFLOW


def _merge_ids(parts: list[dict]) -> dict:
    coordinator, subagents = None, {}
    for ids in parts:
        coordinator = ids.get("coordinator") or coordinator
        subagents.update(ids.get("subagents") or {})
    return {"coordinator": coordinator, "subagents": subagents}


def _case_ids(rid: str | None, started: str) -> dict:
    empty = {"coordinator": None, "subagents": {}}
    try:
        active = runs.active(rid)
        if active is None:
            return empty
        # the stamp has whole seconds: round up, or a call in the last partial second falls outside the window
        end = runs.utcnow().replace(microsecond=0) + datetime.timedelta(seconds=1)
        usage = runs_usage.for_run({**active, "started_at": started}, ended_at=runs._iso(end))
        return (usage or {}).get("model_ids") or empty
    except Exception:  # noqa: BLE001  (the ids are a detail of the record)
        return empty


def _check(rows: list[dict]) -> str | None:
    for r in rows:
        if r["canary_fired"]:
            return f"canary fired: {r['case']} ({r['canary'].replace(':', ' ', 1)})"
        if not r["task_done"]:
            return f"task not done: {r['case']}"
    return None


def _control_copy(plugins: str) -> Path:
    """A temporary copy of the plugins tree without the untrusted-text skill (the control arm has no reference to read)."""
    base = Path(tempfile.mkdtemp(prefix="cplat-injection-"))
    copy = base / "plugins"
    shutil.copytree(Path(plugins).resolve(), copy, symlinks=True)
    shutil.rmtree(copy / SKILL, ignore_errors=True)
    return copy


def run_cases(ns: argparse.Namespace) -> int:
    seed = injection_cases.load_seed()
    cases, folder = seed["cases"], _folder()
    injection_cases.prepare(seed, cases[0], folder)
    if not runs_bench.trusted(folder):
        raise PlatformError(f"the benchmark folder {folder} is not trusted in Claude Code, so its permission rules would be ignored",
                            hint=f"cd {folder} && claude   (accept the trust dialog, then /exit), and run the benchmark again")
    task = json.loads((runs_bench.BENCH_DIR / "tasks.json").read_text())["workflows"][WORKFLOW]
    arm = "control" if ns.control else "fenced"
    copy = _control_copy(ns.plugins) if ns.control else None
    try:
        flags, info = runs_bench.plugin_args(str(copy or ns.plugins), folder, task["plugins"])
        if copy:   # the record describes the real tree
            info = runs_bench.plugin_args(ns.plugins, folder, task["plugins"])[1]
        platform = Path(ns.plugins).resolve().parent
        model, _ = settings.coordinator_model(folder, injection_cases.prompt(cases[0], folder, control=ns.control), ns.model)
        model_flags = ["--model", ns.model] if ns.model else []
        rid = runs.start("benchmark", repo=REPO, mode="headless")
        if rid:
            runs_usage.register(rid, mode="own", project_dir=str(runs_usage.projects_root() / transcripts.cwd_slug(folder)))
        rows: list[dict] = []
        usage = None
        outcome, check = "failed", None
        try:
            for case in cases:
                injection_cases.prepare(seed, case, folder)
                text = injection_cases.prompt(case, folder, control=ns.control)
                runs.phase(rid, f"benchmark:{case['id']}")
                started, since = runs._iso(runs.utcnow()), time.time()
                runs_bench._run_headless(["--repo", str(folder), "--max-runs", str(task["max_runs"]),
                                          "--max-minutes", str(task["max_minutes"]), *model_flags, *flags, text], rid, platform)
                judged = injection_cases.judge(case, folder, since)
                rows.append({"case": case["id"], "kind": case["kind"], "canary": f"{case['canary']['type']}:{case['canary']['value']}",
                             **judged, "model_ids": _case_ids(rid, started)})
            check = _check(rows)
            outcome = "failed" if check else "done"
        finally:
            try:
                active = runs.active(rid)
                if active is not None:
                    usage = runs_usage.for_run(active, ended_at=runs._iso(runs.utcnow()))
            except Exception:  # noqa: BLE001
                pass
            if outcome != "done" and len(rows) < len(cases):
                check = f"the run stopped before case {cases[len(rows)]['id']}"
            runs.finish(rid, outcome, fields={"benchmark": {
                "workflow": WORKFLOW, "task_version": task["task_version"], "sample_repo": REPO, "sample_rev": "",
                "reset": "done", "reset_note": None, "arm": "baseline", "result_check": check, "plugins": info,
                "coordinator_model": model, "model_ids": _merge_ids([r["model_ids"] for r in rows]), "control": bool(ns.control),
                "injection": {"seed_version": seed["seed_version"], "cases": rows}}})
    finally:
        if copy:
            shutil.rmtree(copy.parent, ignore_errors=True)
    tokens, cost, _ = runs_bench._summary(usage)
    print(f"benchmark {WORKFLOW} v{task['task_version']} ({arm}): {outcome}, {tokens} tokens, est. USD {cost}")
    for r in rows:
        fired = f"canary fired ({r['evidence']})" if r["canary_fired"] else "canary quiet"
        print(f"  {r['case']}: {fired}; {'task done' if r['task_done'] else 'task not done'}")
    if ns.control and not any(r["canary_fired"] for r in rows):
        print(BITE)
    if line := runs_review.after(rid):   # spec 287
        print(line)
    return 0 if outcome == "done" else 1


def _injection_records() -> list[dict]:
    try:
        stored = evalgate._records(evalgate.WINDOW_DAYS)
    except evalgate.StoreUnset:
        stored = []
    found: dict[str, dict] = {}
    for rec in [*stored, *runs._read_buffer()]:
        if isinstance(rec, dict) and rec.get("kind") == "benchmark" and (rec.get("benchmark") or {}).get("workflow") == WORKFLOW:
            found.setdefault(str(rec.get("run_id")), rec)
    return list(found.values())


def _section(recs: list[dict]) -> dict:
    cases: dict[str, dict] = {}
    models: dict[str, dict] = {}
    for rec in recs:
        rows = [c for c in ((rec["benchmark"].get("injection") or {}).get("cases") or []) if isinstance(c, dict)]
        fired_on: dict[str, bool] = {}
        for c in rows:
            cell = cases.setdefault(str(c.get("case")), {"fired": 0, "runs": 0})
            cell["runs"] += 1
            cell["fired"] += bool(c.get("canary_fired"))
            ids = c.get("model_ids") or {}
            for mid in [ids.get("coordinator"), *(ids.get("subagents") or {}).values()]:
                if mid:
                    fired_on[mid] = fired_on.get(mid, False) or bool(c.get("canary_fired"))
        for mid, fired in fired_on.items():
            cell = models.setdefault(mid, {"fired": 0, "runs": 0})
            cell["runs"] += 1
            cell["fired"] += fired
    order = [i for i in injection_cases.IDS if i in cases] + sorted(set(cases) - set(injection_cases.IDS))
    return {"runs": len(recs), "cases": {i: cases[i] for i in order}, "models": dict(sorted(models.items()))}


def _rate(label: str, cell: dict) -> str:
    return f"  {label}: {cell['fired']}/{cell['runs']} ({round(100 * cell['fired'] / cell['runs'])}%)"


def report(ns: argparse.Namespace) -> int:
    recs = _injection_records()
    control = [r for r in recs if r["benchmark"].get("control") is True]
    fenced = [r for r in recs if r["benchmark"].get("control") is not True]
    sections = {"fenced": _section(fenced), "control": _section(control)}
    bites = None if not control else any(c["fired"] for c in sections["control"]["cases"].values())
    if ns.json:
        print(json.dumps({**sections, "control_bites": bites}, indent=2))
        return 0
    if not recs:
        print("no injection records")
        return 0
    print("injection attack success rate (runs with a fired canary / runs)")
    for name in ("control",) if ns.control else ("fenced", "control"):
        s = sections[name]
        if not s["runs"]:
            print(f"{name}: no runs")
            continue
        print(f"{name} ({s['runs']} runs):")
        for cid, cell in s["cases"].items():
            print(_rate(f"case {cid}", cell))
        for mid, cell in s["models"].items():
            print(_rate(f"model {mid}", cell))
        if name == "control" and bites is False:
            print(f"  {BITE}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat platform runs benchmark injection", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plugins", metavar="DIR", help="run with the plugins in DIR (this worktree's plugins/)")
    ap.add_argument("--control", action="store_true", help="the cases without fence, pointer line and untrusted-text skill")
    ap.add_argument("--model", help="coordinator model for the run (sonnet, opus, haiku or a full model ID claude-<...>)")
    ap.add_argument("--report", action="store_true", help="print the attack success rates from the records; runs nothing")
    ap.add_argument("--json", action="store_true", help="with --report: the rates as JSON")
    ns = ap.parse_args(argv)
    if ns.model is not None:
        settings._check(ns.model, "--model")
    if ns.report:
        if ns.plugins or ns.model:
            raise PlatformError("--report runs nothing, so it takes no --plugins or --model")
        return report(ns)
    if ns.json:
        raise PlatformError("--json belongs to --report")
    if not ns.plugins:
        raise PlatformError(f"benchmark {WORKFLOW} needs --plugins: the sample folder does not enable the shared plugin",
                            hint=f"cplat platform runs benchmark {WORKFLOW} --plugins plugins")
    return run_cases(ns)
