"""`cplat platform runs compare` (spec 291): the same graded tasks run by plain Claude Code, a light setup and the full foundry.

  cplat platform runs compare --model <full model ID> [--max-cost <USD>] [--dry-run]
  cplat platform runs compare --trial <task> --model <full model ID> [--max-cost <USD>] [--dry-run]
  cplat platform runs compare --confirm <task> [--model <full model ID>]
  cplat platform runs compare --check-reference
  cplat platform runs compare --report [<comparison id>] [--json]

This module is the command: refusals, the trial, the comparison loop, `--confirm`, `--dry-run`, `--check-reference` and `--report`.
The parts are in compare_tasks (candidates, prompts), compare_neutral (word check), compare_session (one run's clone and session),
compare_loaded (what a session had), compare_grade (hidden tests), compare_records (state of a comparison) and compare_report.
Seams for tests: `interactive()`, `run_one(...)`, and those of the modules above. Design: docs/specs/291-*/design.md.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import secrets
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import compare_grade
import compare_loaded
import compare_neutral
import compare_records as cr
import compare_report
import compare_session
import compare_tasks
import core
import model_ids
import runs
import runs_usage
import transcripts
import usage_cost
from compare_tasks import Task
from core import PlatformError

MAX_COST = 120.0
SETUPS = cr.SETUPS
ROUNDS = (1, 2, 3)
CONFIRM_PROMPT = "Does every failed test check something the statement says? [yes/no] "


class Refused(Exception):
    """A refusal before any session: printed as `refused: <text>`, exit 1."""


def interactive() -> bool:   # tests replace this
    return sys.stdin.isatty() and sys.stdout.isatty()


def _refuse(text: str) -> None:
    raise Refused(text)


@dataclass
class Ctx:
    model: str
    limit: float
    prices: usage_cost.Prices
    cid: str
    trial: bool
    platform: dict


# ---- small helpers ------------------------------------------------------------------------------------------------------------

def _why(out: str, err: str) -> str:
    lines = [ln.strip() for ln in (err or out or "").strip().splitlines() if ln.strip()]
    return (lines[-1] if lines else "no output")[:200]


def _bench(rec: dict) -> dict:
    return cr._bench(rec)


def _read_state() -> tuple[list[dict], list[dict]]:
    try:
        return cr.read()
    except PlatformError:
        raise
    except Exception as e:  # noqa: BLE001  (an unreachable store is a refusal, not a traceback)
        raise PlatformError(f"the run store cannot be read: {type(e).__name__}: {e}") from None


def _spent(cid: str | None, recs: list[dict], prices: usage_cost.Prices) -> float:
    if not cid:
        return 0.0
    try:
        return cr.spent(cid, recs, prices)
    except PlatformError as e:
        raise Refused(str(e)) from None


def _round_order(rnd: int) -> tuple[str, ...]:
    first = rnd - 1
    return tuple(SETUPS[(first + i) % 3] for i in range(3))


def _free_rounds(valid: list[dict], needed: int) -> list[int]:
    used = {_bench(r).get("round") for r in valid}
    return [r for r in ROUNDS if r not in used][:needed]


def _schedule(tasks: list[Task], cid: str | None, recs: list[dict]) -> list[tuple[int, int, Task, str]]:
    """(position of 27, round, task, setup) of the runs that have no valid current record yet, in the design's order."""
    missing: dict[tuple[str, str], list[int]] = {}
    for t in tasks:
        for s in SETUPS:
            valid = cr.valid_cell(recs, cid, t, s) if cid else []
            missing[(t.name, s)] = _free_rounds(valid, cr.RUNS_PER_CELL - len(valid))
    out: list[tuple[int, int, Task, str]] = []
    pos = 0
    for rnd in ROUNDS:
        for t in tasks:
            for s in _round_order(rnd):
                pos += 1
                if rnd in missing[(t.name, s)]:
                    out.append((pos, rnd, t, s))
    return out


def _trial_schedule(task: Task, cid: str | None, recs: list[dict]) -> list[int]:
    valid = cr.valid_trials(recs, cid, task) if cid else []
    return _free_rounds(valid, cr.TRIAL_RUNS - len(valid))


# ---- the lock and the runs a stopped command left -------------------------------------------------------------------------------

@contextlib.contextmanager
def _lock(active: bool) -> Iterator[None]:
    if not active:
        yield
        return
    folder = runs.state_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "compare.lock", "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.seek(0)
            raise PlatformError(f"another comparison command is running (pid {f.read().strip() or 'unknown'})") from None
        f.seek(0)
        f.truncate()
        f.write(str(os.getpid()))
        f.flush()
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _pending(rid: str) -> Path:
    return runs.state_dir() / "compare-pending" / f"{rid}.json"


def _pending_write(rid: str, head: dict) -> None:
    path = _pending(rid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(head))


def _pending_read(rid: str) -> dict:
    try:
        data = json.loads(_pending(rid).read_text())
    except (OSError, ValueError):
        return {"comparison": None, "trial": False, "task": None, "setup": None, "round": None}
    return data if isinstance(data, dict) else {}


def _usage_figures(rid: str) -> tuple[float | None, int | None]:
    """(cost in USD, tokens) of the run's sessions so far, from the transcripts; None where they cannot be read."""
    try:
        rec = runs.active(rid)
        usage = runs_usage.for_run(rec, ended_at=runs._iso(runs.utcnow()), peek=True) if rec else None
    except Exception:  # noqa: BLE001
        return None, None
    totals = (usage or {}).get("totals") or {}
    cost = totals.get("cost_usd")
    tokens = sum(int(totals.get(f) or 0) for f in ("input", "output", "cache_read", "cache_write"))
    return (float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None), tokens


def _finish_stale() -> None:
    """A run left in the active folder by a stopped command ends as `invalid: interrupted` with its cost (AC-291.2)."""
    for rid in cr.stale_active():
        cost, tokens = _usage_figures(rid)
        bench = {**_pending_read(rid), "loaded": None, "valid": False, "invalid": "interrupted", "pr": None, "grade": None,
                 "person_needed": "no", "person_reason": None, "minutes": None, "cost_usd": cost, "tokens": tokens}
        runs.finish(rid, "failed", fields={"benchmark": bench})
        _pending(rid).unlink(missing_ok=True)
        print(f"{rid}: finished as invalid: interrupted")


# ---- refusal checks --------------------------------------------------------------------------------------------------------------

def _check_plugins_clean() -> None:
    code, out, err = compare_session.run(["git", "status", "--porcelain", "plugins/"], core.PLATFORM_ROOT)
    if code != 0:
        raise PlatformError(f"git status of plugins/ failed: {_why(out, err)}")
    if out.strip():
        _refuse("plugins/ has uncommitted changes")


def _check_store() -> None:
    slug = runs.configured_repo()
    if not slug:
        _refuse("no run store configured (CPLAT_RUNS_REPO is not set)")
    try:
        visibility = str(runs.open_store(str(slug)).visibility())
    except Exception as e:  # noqa: BLE001
        raise Refused(f"run store {slug} cannot be reached: {type(e).__name__}: {e}") from None
    if visibility.lower() != "private":
        _refuse(f"run store {slug} is not private")


def _check_samples(scope: list[Task]) -> None:
    for t in scope:
        repo = t.sample["repo"]
        code, out, err = compare_session.run(["gh", "repo", "view", repo, "--json", "visibility,description"])
        if code != 0:
            _refuse(f"sample repo {repo} of {t.name} cannot be read: {_why(out, err)}")
        try:
            data = json.loads(out)
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        if not (str(data.get("visibility", "")).upper() == "PRIVATE" or data.get("isPrivate") is True):
            _refuse(f"sample repo {repo} of {t.name} is not private")


def _check_root_trees(scope: list[Task]) -> None:
    done: set[str] = set()
    for t in scope:
        repo, want = t.sample["repo"], t.sample.get("tree")
        if not want or repo in done:
            continue
        done.add(repo)
        code, out, err = compare_session.run(["gh", "api", f"repos/{repo}/commits", "--paginate", "--jq",
                                              ".[] | select((.parents | length) == 0) | .commit.tree.sha"])
        if code != 0:
            _refuse(f"sample repo {repo}: its root commit cannot be read: {_why(out, err)}")
        if out.split() != [want]:
            _refuse(f"sample repo {repo}: its root commit does not hold the files of {str(t.sample.get('files_of', ''))[:7]}")


def _named(task: Task, result: tuple[bool, str]) -> tuple[bool, str]:
    ok, line = result
    return ok, line if line.startswith(task.name) else f"{task.name}: {line}"


def reference_lines(task: Task) -> list[tuple[bool, str]]:
    """One (ok, line) per revision the task's reference check covers: the original and, with an adoption, the adopted one."""
    try:
        original = compare_session.start_rev(task, "plain")
        repo = task.sample["repo"]
        if not task.adoption:
            return [_named(task, compare_grade.check_reference(task, repo, original))]
        found = [_named(task, compare_grade.check_reference(task, repo, original, "(original)"))]
        with tempfile.TemporaryDirectory(prefix="adopted-") as tmp:
            seed = Path(tmp) / "seed"
            seed.mkdir()
            compare_session._ok(["git", "init", "--quiet"], seed)
            compare_session._ok(["git", "fetch", "--quiet", compare_session.url_of(repo), task.sample["rev"]], seed)
            compare_session._adopt(task, seed)
            found.append(_named(task, compare_grade.check_reference(task, seed, compare_session.start_rev(task, "light"), "(adopted)")))
        return found
    except (RuntimeError, PlatformError, OSError) as e:
        return [(False, f"{task.name}: reference ? of ?; unmodified sample ? of ?: could not grade: {e}")]


def _check_reference(scope: list[Task]) -> None:
    for t in scope:
        for ok, line in reference_lines(t):
            if not ok:
                _refuse(f"reference check of {t.name} failed: {line}")


def check_reference_command() -> int:
    bad = 0
    for t in compare_tasks.load():
        for ok, line in reference_lines(t):
            print(line)
            bad += 0 if ok else 1
    return 1 if bad else 0


# ---- neutral names and the dry run -----------------------------------------------------------------------------------------------

def neutral_hits(plan: compare_session.RunPlan) -> list[str]:
    """AC-291.13: every name and text the command adds that a session can see."""
    t = plan.task.name
    out = compare_neutral.hits("sample repo name", plan.repo, t) + compare_neutral.hits("sample repo description", plan.description, t)
    out += compare_neutral.hits("clone path", str(plan.clone), t)
    for c in plan.commits:
        out += compare_neutral.hits("commit message", str(c["message"]), t) + compare_neutral.hits("commit author", str(c["author"]), t)
    out += compare_neutral.env_hits(plan.env_added, t)
    for folder in plan.folders:
        out += compare_neutral.hits("folder path", folder, t)
    statement = plan.task.statement.read_text().strip()
    for _, prompt in plan.prompts:
        out += compare_neutral.hits("prompt", prompt.replace(statement, ""), t)
    out += compare_neutral.hits("statement", statement, t, statement=True)
    return list(dict.fromkeys(out))


def _plans(cells: list[tuple[Task, str]], model: str) -> list[compare_session.RunPlan]:
    return [compare_session.plan_run(t, s, compare_session.RUN_ID, model) for t, s in cells]


def _print_plan(plan: compare_session.RunPlan) -> None:
    print(f"== {plan.task.name} {plan.setup} ==")
    print("prompt:")
    if len(plan.prompts) == 1:
        print(plan.prompts[0][1])
    else:
        for name, text in plan.prompts:
            print(f"step {name}:")
            print(text)
    print("names:")
    print(f"  sample repo name: {plan.repo}")
    print(f"  sample repo description: {plan.description}")
    print(f"  clone path: {plan.clone}")
    for c in plan.commits:
        print(f'  commit: {str(c["sha"] or "pending")[:7]} "{c["message"]}" by {c["author"]}')
    for k, v in plan.env_added.items():
        print(f"  env {k}={v}")
    for folder in plan.folders:
        print(f"  folder: {folder}")


# ---- one run -----------------------------------------------------------------------------------------------------------------------

def _platform() -> dict:
    out: dict = {}
    for key, ref in (("commit", "HEAD"), ("plugins_tree", "HEAD:plugins")):
        code, text, _ = compare_session.run(["git", "rev-parse", ref], core.PLATFORM_ROOT)
        out[key] = text.strip() or None if code == 0 else None
    return out


def _head(ctx: Ctx, plan: compare_session.RunPlan, rnd: int) -> dict:
    task = plan.task
    adopted = plan.start_rev if plan.setup != "plain" and task.adoption else None
    return {"comparison": ctx.cid, "trial": ctx.trial, "task": task.name, "setup": plan.setup, "round": rnd, "model": ctx.model,
            "sample": {"repo": plan.repo, "start_rev": plan.start_rev, "files_of": task.sample.get("files_of"), "adoption_rev": adopted},
            "statement_sha": compare_tasks.statement_sha(task), "hidden_tests_sha": compare_tasks.hidden_tests_sha(task),
            "permissions_sha": compare_tasks.permissions_sha(plan.rules),
            "limits": {"minutes": int(compare_session.LIMIT_MINUTES), "cost_usd": int(compare_session.LIMIT_COST)},
            "platform": ctx.platform, "prices_taken": ctx.prices.taken}


def _transcripts(plan: compare_session.RunPlan) -> list[Path]:
    folder = runs_usage.projects_root() / transcripts.cwd_slug(plan.clone)
    return sorted(folder.rglob("*.jsonl")) if folder.is_dir() else []


def _loaded_problem(plan: compare_session.RunPlan, model: str, loaded: dict | None) -> str | None:
    if loaded is None:
        return "loaded list unreadable"
    broken = compare_loaded.breaks(plan.setup, loaded, str(Path.home()), str(plan.checkout), str(plan.light_plugin))
    if broken:
        return f"loaded list breaks the setup: {broken}"
    main = (loaded.get("model_ids") or {}).get("main")
    if main != model:
        return f"main model {main or 'unknown'} is not {model}"
    return None


def run_one(ctx: Ctx, task: Task, setup: str, rnd: int) -> dict:   # tests replace this
    """One run from a fresh clone to a reset sample; writes its record and returns the `benchmark` section."""
    plan = compare_session.plan_run(task, setup, secrets.token_hex(4), ctx.model)
    rid = runs.start("comparison", repo=plan.repo, mode="headless")
    if not rid:
        raise PlatformError("a run record could not be started")
    head = _head(ctx, plan, rnd)
    _pending_write(rid, head)
    runs.followup(rid, "comparison-run", {})
    invalid: str | None = None
    keep: dict | None = None
    result = compare_session.SessionResult(setup)
    pr: tuple[int, str] | None = None
    heads: list[str] = []
    grade: dict | None = None
    loaded: dict | None = None
    paths: list[Path] = []
    try:
        keep = compare_session.prepare(plan)
        result = compare_session.launch(plan, rid)
    except RuntimeError as e:
        invalid = f"GitHub: {e}"
    except PlatformError as e:
        invalid = f"loaded list breaks the setup: {e}"
    if invalid is None and keep is not None:
        try:
            prs = compare_session.open_prs(plan, keep)
            heads = [str(p.get("headRefName")) for p in prs]
            pr = compare_session.new_pr(plan, keep)
        except RuntimeError as e:
            invalid = f"GitHub: {e}"
    if invalid is None:
        paths = _transcripts(plan)
        invalid = result.cause
    if invalid is None:
        loaded = compare_loaded.read(result.logs, paths)
        invalid = _loaded_problem(plan, ctx.model, loaded)
    if invalid is None:
        invalid = compare_loaded.forbidden_reads(paths, plan.repo, pr[0] if pr else 0, heads)
    if invalid is None and pr is not None:
        try:
            grade = compare_grade.grade(task, plan.repo, pr[0], plan.start_rev)
        except Exception as e:  # noqa: BLE001  (a grader fault makes the run invalid, not the command crash)
            grade = {"passed": 0, "total": 0, "failing": [], "failures": [], "commit": None, "error": f"{type(e).__name__}: {e}"}
        grade["failing"] = [str(n).rsplit("::", 1)[-1] for n in grade.get("failing") or []]   # the test's own name, not `<class>::<name>`
        grade["failures"] = [{**f, "name": str(f.get("name")).rsplit("::", 1)[-1]} for f in grade.get("failures") or []]
        if grade.get("error"):
            invalid = f"grading failed: {grade['error']}"
        elif compare_grade.exposed(paths, task):
            grade["error"] = "hidden tests exposed"
    if keep is not None:
        try:
            compare_session.reset(plan, keep)
        except RuntimeError as e:
            invalid = invalid or f"GitHub: {e}"
    valid = invalid is None
    person, reason = compare_session.person_needed(result, pr) if valid else ("no", None)
    cost, tokens = _usage_figures(rid)
    bench = {**head, "loaded": loaded, "valid": valid, "invalid": invalid,
             "pr": {"number": pr[0], "head": pr[1]} if pr else None, "grade": grade,
             "person_needed": person, "person_reason": reason, "minutes": result.minutes, "cost_usd": cost, "tokens": tokens}
    runs.finish(rid, "done" if valid and cr._passed({"benchmark": bench}) else "failed", fields={"benchmark": bench})
    _pending(rid).unlink(missing_ok=True)
    return bench


def _end_line(bench: dict) -> str:
    if not bench.get("valid"):
        verdict = f"invalid: {bench.get('invalid')}"
    else:
        verdict = "passed" if cr._passed({"benchmark": bench}) else "not passed"
    person = f"yes ({bench.get('person_reason')})" if bench.get("person_needed") == "yes" else "no"
    cost = bench.get("cost_usd")
    usd = f"{float(cost):.2f}" if isinstance(cost, (int, float)) and not isinstance(cost, bool) else "0.00"
    return (f"{bench.get('task')} {bench.get('setup')}: {verdict}, {float(bench.get('minutes') or 0):.1f} min, USD {usd}, "
            f"person needed: {person}")


# ---- the command: comparison and trial --------------------------------------------------------------------------------------------

def _limit_line(ctx: Ctx, spent: float, recs: list[dict], fups: list[dict], tasks: list[Task], task: Task | None) -> str:
    head = f"spending limit reached: USD {spent:.2f} of {ctx.limit:.2f}"
    if task is not None:
        done = len(cr.valid_trials(recs, ctx.cid, task))
        return f"{head}; {done} of {cr.TRIAL_RUNS} trial runs of {task.name} done; {len(cr.qualified(tasks, ctx.cid, recs, fups))} of 3 tasks qualified"
    return f"{head}; {cr.valid_count(ctx.cid, recs, tasks)} of {cr.TOTAL_RUNS} runs done"


def _not_qualified(tasks: list[Task], qual: list[str], cid: str, recs: list[dict], fups: list[dict]) -> str:
    lines = [f"exactly three qualified tasks are needed, {len(qual)} are"]
    for t in tasks:
        if t.name not in qual:
            lines.append(f"{t.name}: not qualified: {cr.qualification(t, cid, recs, fups)[1]}")
    return "\n".join(lines)


def _projection(ctx: Ctx, recs: list[dict], spent: float) -> str:
    round_one = sum(float(c) for r in recs if _bench(r).get("comparison") == ctx.cid and not _bench(r).get("trial")
                    and _bench(r).get("round") == 1 for c in [_bench(r).get("cost_usd")] if isinstance(c, (int, float)))
    return f"projected cost: USD {spent + 2 * round_one:.2f} for the trial runs and all {cr.TOTAL_RUNS} runs"


def _start(ns: argparse.Namespace) -> int:
    if not ns.model:
        raise PlatformError("--model <full model ID> is required")
    if not model_ids.is_full_id(ns.model):
        raise PlatformError(f"--model {ns.model} is not a full model ID claude-<…>")
    tasks = compare_tasks.load()
    task = compare_tasks.load(ns.trial)[0] if ns.trial else None
    try:
        limit = float(ns.max_cost)
    except ValueError:
        raise PlatformError(f"--max-cost {ns.max_cost} is not a number") from None
    if limit > MAX_COST:
        _refuse(f"--max-cost {ns.max_cost} is above the limit of USD {MAX_COST:g}")
    if limit <= 0:
        raise PlatformError("--max-cost must be above 0")
    prices = usage_cost.load_prices()
    if usage_cost.exact(prices, ns.model) is None:
        _refuse(f"no price for {ns.model} in prices.json (prices of {prices.taken}): add an exact entry")
    with _lock(not ns.dry_run):
        if not ns.dry_run:
            _finish_stale()
        _check_plugins_clean()
        _check_store()
        recs, fups = _read_state()
        found = cr.open_comparison(ns.model, recs, tasks)
        qual = cr.qualified(tasks, found, recs, fups) if found else []
        scope = [task] if task else ([t for t in tasks if t.name in qual] if len(qual) == 3 else tasks)
        _check_samples(scope)
        _check_root_trees(scope)
        if not ns.dry_run:
            _check_reference(scope)
        if task is not None and len(qual) == 3 and task.name not in qual:
            _refuse("three tasks are already qualified")
        if task is None and len(qual) != 3:
            _refuse(_not_qualified(tasks, qual, found or "", recs, fups))
        cid = found or cr.new_id()
        ctx = Ctx(ns.model, limit, prices, cid, task is not None, {})
        if task is not None:
            return _trial(ctx, task, ns, recs, fups, tasks, found)
        return _comparison(ctx, [t for t in tasks if t.name in qual], ns, recs, fups, found)


def _plans_or_hits(cells: list[tuple[Task, str]], ctx: Ctx, dry: bool, header: str, lines: list[str]) -> int | None:
    """Prints the dry run (or only the hits); returns 1 on a neutrality hit, 0 after a clean dry run, None to go on."""
    plans = _plans(cells, ctx.model)
    hits = list(dict.fromkeys(h for p in plans for h in neutral_hits(p)))
    if dry:
        print(header)
        for line in lines:
            print(line)
        for p in plans:
            _print_plan(p)
    for h in hits:
        print(h)
    if hits:
        return 1
    return 0 if dry else None


def _comparison(ctx: Ctx, tasks: list[Task], ns: argparse.Namespace, recs: list[dict], fups: list[dict], found: str | None) -> int:
    plan = _schedule(tasks, found, recs)
    spent = _spent(found, recs, ctx.prices)
    cells = list({(t.name, s): (t, s) for _, _, t, s in plan}.values())
    lines = [f"run {i} of {cr.TOTAL_RUNS}: {t.name} {s} (round {r})" for i, r, t, s in plan]
    header = f"comparison {found or 'new'} of {ctx.model}, limit USD {ctx.limit:g}, spent USD {spent:.2f}"
    done = _plans_or_hits(cells, ctx, ns.dry_run, header, lines)
    if done is not None:
        return done
    ctx.platform = _platform()
    todo = list(plan)
    while todo:
        i, rnd, t, s = todo.pop(0)
        if spent >= ctx.limit:
            print(_limit_line(ctx, spent, recs, fups, tasks, None))
            return 1
        print(f"run {i} of {cr.TOTAL_RUNS}: {t.name} {s} (round {rnd})")
        bench = run_one(ctx, t, s, rnd)
        print(_end_line(bench))
        recs, fups = _read_state()
        spent = _spent(ctx.cid, recs, ctx.prices)
        if not bench.get("valid"):
            print(f"{t.name} {s} ended invalid; the next start runs it again")
            return 1
        if rnd == 1 and not any(r == 1 for _, r, _, _ in todo):
            print(_projection(ctx, recs, spent))
    if cr.valid_count(ctx.cid, recs, tasks) >= cr.TOTAL_RUNS:
        print(f"comparison {ctx.cid} complete; cplat platform runs compare --report {ctx.cid}")
        return 0
    return 1


def _trial(ctx: Ctx, task: Task, ns: argparse.Namespace, recs: list[dict], fups: list[dict], tasks: list[Task],
           found: str | None) -> int:
    todo = _trial_schedule(task, found, recs)
    spent = _spent(found, recs, ctx.prices)
    lines = [f"trial run {i} of {cr.TRIAL_RUNS}: {task.name} plain" for i in todo]
    header = f"comparison {found or 'new'} of {ctx.model}, limit USD {ctx.limit:g}, spent USD {spent:.2f}"
    done = _plans_or_hits([(task, "plain")] if todo else [], ctx, ns.dry_run, header, lines)
    if done is not None:
        return done
    ctx.platform = _platform()
    while todo:
        i = todo.pop(0)
        if spent >= ctx.limit:
            print(_limit_line(ctx, spent, recs, fups, tasks, task))
            return 1
        print(f"trial run {i} of {cr.TRIAL_RUNS}: {task.name}")
        bench = run_one(ctx, task, "plain", i)
        print(_end_line(bench))
        recs, fups = _read_state()
        spent = _spent(ctx.cid, recs, ctx.prices)
        if not bench.get("valid"):
            print(f"{task.name} plain ended invalid; the next start runs it again")
            return 1
    valid = cr.valid_trials(recs, ctx.cid, task)
    print(f"{task.name}: {sum(1 for r in valid if cr._passed(r))} of {cr.TRIAL_RUNS} trial runs passed")
    return 0 if len(valid) == cr.TRIAL_RUNS else 1


# ---- confirm, report ---------------------------------------------------------------------------------------------------------------

def _confirm(ns: argparse.Namespace) -> int:
    if not interactive():
        print("--confirm needs an interactive terminal")
        return 1
    task = compare_tasks.load(ns.confirm)[0]
    tasks = compare_tasks.load()
    recs, fups = _read_state()
    model = ns.model
    if not model:
        newest = sorted((r for r in recs if _bench(r).get("model")), key=cr._order, reverse=True)
        model = next((str(_bench(r)["model"]) for r in newest if cr.open_comparison(str(_bench(r)["model"]), recs, tasks)), None)
    cid = cr.open_comparison(model, recs, tasks) if model else None
    if not model or not cid:
        raise PlatformError("no open comparison: run a trial first")
    ok, reason = cr.qualification(task, cid, recs, [])
    if reason != "failed tests not confirmed":
        print(f"{task.name}: not qualified: {reason}")
        return 1
    trials = cr.valid_trials(recs, cid, task)
    failures: dict[str, str] = {}
    for r in trials:
        for f in (_bench(r).get("grade") or {}).get("failures") or []:
            failures.setdefault(str(f.get("name")), str(f.get("output") or ""))
    print(task.statement.read_text().strip())
    print()
    for name, output in failures.items():
        print(f"failed test {name}:")
        print(output)
        print()
    answer = ""
    while answer not in ("yes", "no"):
        try:
            answer = input(CONFIRM_PROMPT).strip().lower()
        except EOFError:
            print("no answer given; nothing stored")
            return 1
    runs.followup(cid, cr.CONFIRM, {"task": task.name, "answer": answer, "model": model,
                                    "sample_rev": compare_session.start_rev(task, "plain"),
                                    "statement_sha": compare_tasks.statement_sha(task),
                                    "hidden_tests_sha": compare_tasks.hidden_tests_sha(task),
                                    "failed_tests": list(failures), "trial_runs": [str(r["run_id"]) for r in trials]})
    print(f"{task.name}: confirmed" if answer == "yes" else f"{task.name}: failed tests not covered by the statement")
    return 0


def _report(ns: argparse.Namespace) -> int:
    recs, fups = _read_state()
    kept = [r for r in recs if _bench(r).get("comparison")]
    cid = ns.report
    if not cid:
        if not kept:
            print("no comparison records")
            return 1
        cid = str(_bench(max(kept, key=cr._order))["comparison"])
    if not any(_bench(r).get("comparison") == cid for r in kept):
        print(f"no records of comparison {cid}")
        return 1
    agg = compare_report.aggregate(cid, recs, fups, compare_tasks.load())
    print(json.dumps(agg, indent=2) if ns.json else compare_report.render(agg))
    return 0


# ---- entry ---------------------------------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat platform runs compare", description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--model", help="the full model ID of the main session")
    p.add_argument("--max-cost", default=f"{MAX_COST:g}", help="spending limit in USD (at most 120)")
    p.add_argument("--dry-run", action="store_true", help="print the runs, prompts and names; start nothing")
    p.add_argument("--trial", metavar="TASK", help="three plain runs of a candidate")
    p.add_argument("--confirm", metavar="TASK", help="a person confirms the failed tests of a trial (interactive terminal)")
    p.add_argument("--check-reference", action="store_true", help="reference check of every candidate")
    p.add_argument("--report", nargs="?", const="", default=None, metavar="ID", help="print a comparison (default: the newest)")
    p.add_argument("--json", action="store_true", help="with --report: JSON")
    return p


def main(argv: list[str]) -> int:
    ns = build_parser().parse_args(argv)
    modes = [ns.check_reference, ns.report is not None, ns.confirm is not None, ns.trial is not None]
    try:
        if sum(1 for m in modes if m) > 1:
            raise PlatformError("--check-reference, --report, --confirm and --trial exclude each other")
        if ns.json and ns.report is None:
            raise PlatformError("--json goes with --report")
        if ns.check_reference:
            return check_reference_command()
        if ns.report is not None:
            return _report(ns)
        if ns.confirm is not None:
            return _confirm(ns)
        return _start(ns)
    except Refused as e:
        print(f"refused: {e}")
        return 1
    except PlatformError as e:
        print(str(e))
        return 1
