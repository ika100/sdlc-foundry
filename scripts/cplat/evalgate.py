"""`cplat platform eval-gate`: a change to the prompts ships only after the benchmark ran on it (spec 151, ADR-085).

  cplat platform eval-gate [--base REF] [--workflow W …] [--trials K] [--json]

Spec 286: `quick-task`, `build` and `ship` count records with a `benchmark.grade` only (hidden tests graded the run); with
`--trials K` (1 to 5) the newest K of them are judged, pass^K decides, and the token rule is the median against REF's median
and the larger spread. The release asks for three trials of `quick-task` and `build`.

The prompts are the Markdown files the agents read: `plugins/*/{agents,commands,references,skills}/**/*.md`. When one
changed since REF (default: the newest `v*` tag), every named workflow (default quick-task and build) needs a benchmark
record (`cplat platform runs benchmark <w> --plugins plugins`) whose plugins had exactly this `plugins/` tree, outcome
`done`, and at most 1.5 times the tokens of the median `done` run of the version REF names. `cplat platform release`
runs the same check before it opens the release PR. Exit 0 pass, 1 fail (one line each, with the command to run).
A changed prompt under `plugins/web/` or a change to the UX step's decision (`scripts/cplat/spec_ux.py`) also asks for the
opt-in `ux-plan` benchmark (spec 222); a change to `spec_ux.py` alone asks for it only. A change to
`plugins/svc/agents/reviewer.md` also asks for the `test-review` benchmark (spec 230).

A model ID behind an alias is part of what a release ships (spec 281): per family (opus, sonnet, haiku) the gate compares the
newest recorded model ID with the one REF's runs used. When one differs, `quick-task` and `build` need a benchmark of this
`plugins/` tree on the new IDs, `done` and within the token limit. Records without IDs: "model change not checked".
`--json` adds `models: {checked, changed: [{family, old, new}]}`.

The `injection` benchmark (spec 284) is asked in addition when since REF the fence code (`FENCE_CODE`) changed, or a prompt
that names `shared:untrusted-text` changed, or a model family changed; the text output names each trigger
(`injection asked: …`). The newest record of this `plugins/` tree decides, control records never count: a fired canary fails
the gate with the run, the case and the canary. `--json` adds `injection: {asked, triggers, fired}`.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import re
import statistics
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import bench_trials
import model_ids
import onesession_state
import untrusted
from bench_trials import Judged, TokenChange
from core import PlatformError

PROMPT = re.compile(r"^plugins/[^/]+/(agents|commands|references|skills)/.+\.md$")
WORKFLOWS = ("quick-task", "build")
GRADED = ("quick-task", "build", "ship")                  # spec 286: judged on graded records only
RELEASE_TRIALS = {"quick-task": 3, "build": 3}            # the release judges three runs of each
UX_WORKFLOW = "ux-plan"
UX_STEP = re.compile(r"^(plugins/web/(agents|commands|references|skills)/.+\.md|scripts/cplat/spec_ux\.py)$")
REVIEW_WORKFLOW = "test-review"
REVIEW_STEP = "plugins/svc/agents/reviewer.md"
INJECTION_WORKFLOW = "injection"
FENCE_CODE = ("scripts/cplat/untrusted.py", untrusted.REFERENCE)
TOKEN_LIMIT = 1.5
WINDOW_DAYS = 45
TOKEN_FIELDS = ("input", "output", "cache_read", "cache_write")     # as `usage_cost.section` writes them, not the API's names


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True, check=False).stdout.strip()


def latest_tag(repo: Path) -> str:
    return _git(repo, "describe", "--tags", "--abbrev=0", "--match", "v*") or ""


def prompt_changes(repo: Path, base: str, rev: str = "HEAD") -> list[str]:
    return [f for f in _git(repo, "diff", "--name-only", f"{base}...{rev}").splitlines() if PROMPT.match(f)]


def ux_changes(repo: Path, base: str, rev: str = "HEAD") -> list[str]:
    """The changed files that ask for the `ux-plan` benchmark: the web prompts and the UX step's decision (spec 222)."""
    return [f for f in _git(repo, "diff", "--name-only", f"{base}...{rev}").splitlines() if UX_STEP.match(f)]


def review_changes(repo: Path, base: str, rev: str = "HEAD") -> list[str]:
    """The changed files that ask for the `test-review` benchmark: the reviewer's prompt (spec 230)."""
    return [f for f in _git(repo, "diff", "--name-only", f"{base}...{rev}").splitlines() if f == REVIEW_STEP]


def selected(changed: list[str], ux: list[str], workflows: tuple[str, ...] | None, review: list[str] | tuple[str, ...] = ()) -> tuple[str, ...]:
    """The workflows the gate asks for: the named ones, else the defaults when a prompt changed, plus `ux-plan` for a UX change
    and `test-review` for a change to the reviewer."""
    if workflows:
        return workflows
    base = WORKFLOWS if changed else ()
    return base + ((UX_WORKFLOW,) if ux else ()) + ((REVIEW_WORKFLOW,) if review else ())


@dataclass
class Trigger:
    kind: str     # "fence" | "prompt" | "model"
    detail: str   # the path, or "<family> <old> -> <new>"


def injection_fired(rec: dict) -> list[tuple[str, str]]:
    """The (case, canary) pairs of a record whose canary fired."""
    cases = ((rec.get("benchmark") or {}).get("injection") or {}).get("cases") or []
    return [(str(c.get("case")), str(c.get("canary"))) for c in cases if isinstance(c, dict) and c.get("canary_fired")]


def injection_triggers(repo: Path, base: str, rev: str, models: list["ModelChange"]) -> list[Trigger]:
    """Why the gate asks for `injection` (spec 284): the fence, a prompt that names the reference, a model family."""
    changed = _git(repo, "diff", "--name-only", f"{base}...{rev}").splitlines()
    out = [Trigger("fence", f) for f in changed if f in FENCE_CODE]
    for f in changed:
        if PROMPT.match(f) and f != untrusted.REFERENCE and (
                untrusted.POINTER in _git(repo, "show", f"{rev}:{f}") or untrusted.POINTER in _git(repo, "show", f"{base}:{f}")):
            out.append(Trigger("prompt", f))
    return out + [Trigger("model", f"{m.family} {m.old} -> {m.new}") for m in models]


def plugins_tree(repo: Path, rev: str) -> str:
    return _git(repo, "rev-parse", "-q", "--verify", f"{rev}:plugins")


def _totals(rec: dict) -> dict:
    totals = (rec.get("usage") or {}).get("totals") if isinstance(rec.get("usage"), dict) else None
    return totals if isinstance(totals, dict) else {}


def tokens(rec: dict) -> int | None:
    """The run's tokens; None when its totals hold none of the token fields, so that an unknown shape never reads as 0 (#1839)."""
    totals = _totals(rec)
    if not any(f in totals for f in TOKEN_FIELDS):
        return None
    return int(sum(float(totals.get(f) or 0) for f in TOKEN_FIELDS))


def verdict(records: list[dict], *, head_tree: str, tree_of: Callable[[str], str], baseline_version: str,
            workflows: tuple[str, ...] = WORKFLOWS) -> list[str]:
    """The failures (empty: pass). `tree_of(commit)` is the `plugins/` tree of a commit ("" when unknown)."""
    return verdict_runs(records, head_tree=head_tree, tree_of=tree_of, baseline_version=baseline_version,
                        workflows=workflows)[0]


def graded(rec: dict) -> bool:
    """A record of a graded run: its `benchmark.grade` is an object (spec 286); `grade: null` and older records are not."""
    return isinstance((rec.get("benchmark") or {}).get("grade"), dict)


def _graded_verdict(w: str, mine: list[dict], tree: list[dict], need: dict[str, str] | None, prompts_changed: bool,
                    baseline_version: str, run_it: str, k: int, judged_out: dict[str, Judged] | None,
                    tokens_out: dict[str, TokenChange] | None) -> tuple[str | None, str]:
    """(the failure line, None) or (None, the run ids) of a graded workflow judged on its newest `k` graded records."""
    new_ids = set((need or {}).values())
    cand = [r for r in tree if graded(r) and all(model_ids.record_ids(r).get(f) == n for f, n in (need or {}).items())]
    judged = bench_trials.newest(cand, k)
    if len(judged) < k:
        more = f" --repeat {k - len(judged)}" if k - len(judged) >= 2 else ""
        return f"{w}: {len(judged)} of {k} graded runs with these prompts; run {run_it}{more}", ""
    mine_tokens = [t for r in judged if (t := tokens(r)) is not None]
    j = bench_trials.Judged(w, k, [str(r.get("run_id")) for r in judged], [str(r.get("outcome")) for r in judged], mine_tokens)
    if judged_out is not None:
        judged_out[w] = j
    base = [t for r in mine if r.get("outcome") == "done" and str(r.get("platform_version")) == baseline_version
            and (r not in tree or (need is not None and not prompts_changed))
            and not (new_ids & set(model_ids.record_ids(r).values())) and (t := tokens(r)) is not None]
    change = bench_trials.token_change(mine_tokens, base)
    change = dataclasses.replace(change, line=change.line.replace("vs REF median", f"vs {baseline_version} median"))
    if tokens_out is not None:
        tokens_out[w] = change
    if k == 1:
        last = judged[0]
        if last.get("outcome") != "done":
            return (f"{w}: the last benchmark with these prompts ended {last.get('outcome')} (run {last.get('run_id')}); "
                    f"fix the prompts and run `{run_it}` again"), ""
        have = tokens(last)
        if have is None and _totals(last):
            return (f"{w}: the token totals of run {last.get('run_id')} have none of the fields {', '.join(TOKEN_FIELDS)}, "
                    "so the token limit cannot be checked"), ""
        if base and have is not None and have > TOKEN_LIMIT * statistics.median(base):
            return (f"{w}: {have:,} tokens, more than {TOKEN_LIMIT}× the {baseline_version} median of "
                    f"{int(statistics.median(base)):,} ({len(base)} run(s)); make the prompts leaner or explain it in the release"), ""
        return None, str(last.get("run_id"))
    if not j.pass_all:
        line = bench_trials.summary_line(j)
        return (line + "; " + bench_trials.zero_hint(w, k) if not j.pass_any else line), ""
    if change.fail and change.mine and change.ref:
        larger = max(change.mine[2] - change.mine[1], change.ref[2] - change.ref[1])
        return (f"{w}: tokens median {change.mine[0]:,} is more than {TOKEN_LIMIT}× the {baseline_version} median "
                f"{change.ref[0]:,} and outside the larger spread {larger:,}; make the prompts leaner or explain it in the release"), ""
    return None, ", ".join(j.run_ids)


def verdict_runs(records: list[dict], *, head_tree: str, tree_of: Callable[[str], str], baseline_version: str,
                 workflows: tuple[str, ...] = WORKFLOWS, need: dict[str, str] | None = None,
                 prompts_changed: bool = True,
                 fired_out: list[tuple[str, str, str]] | None = None,
                 trials: dict[str, int] | None = None, judged_out: dict[str, Judged] | None = None,
                 tokens_out: dict[str, TokenChange] | None = None) -> tuple[list[str], dict[str, str]]:
    """(the failures, `{workflow: run_id}` of the record that passed for each passing workflow).

    `quick-task`, `build` and `ship` (spec 286) count graded records only and judge the newest `trials[w]` of them (default 1);
    the judged runs go to `judged_out`, their token verdict to `tokens_out`; `passed[w]` joins the run ids by `, `.

    `need` (family -> new model ID, spec 281): the newest candidate must have run on every one of them, and the token
    baseline leaves out runs that carry one. The candidates leave the baseline only when `prompts_changed`.
    For `injection` (spec 284): control records never count, and fired canaries of the newest candidate fail first
    (appended to `fired_out` as (run_id, case, canary))."""
    records = [r for r in records if not onesession_state.is_one_session_record(r)]     # spec 292: never a gate run or baseline
    fails = []
    passed: dict[str, str] = {}
    for w in workflows:
        mine = [r for r in records if r.get("kind") == "benchmark" and (r.get("benchmark") or {}).get("workflow") == w]
        if w == INJECTION_WORKFLOW:
            mine = [r for r in mine if not (r.get("benchmark") or {}).get("control")]
        cand = []
        for r in mine:
            p = (r.get("benchmark") or {}).get("plugins")
            if isinstance(p, dict) and p.get("commit") and not p.get("dirty") and tree_of(str(p["commit"])) == head_tree:
                cand.append(r)
        run_it = f"cplat platform runs benchmark {w} --plugins plugins --reset-first"
        if w in GRADED:
            fail, ok = _graded_verdict(w, mine, cand, need, prompts_changed, baseline_version, run_it,
                                       max(1, (trials or {}).get(w, 1)), judged_out, tokens_out)
            if fail:
                fails.append(fail)
            else:
                passed[w] = ok
            continue
        if not cand:
            fails.append(f"{w}: no benchmark ran with these prompts; run `{run_it}`")
            continue
        last = max(cand, key=lambda r: str(r.get("ended_at") or r.get("started_at") or ""))
        if w == INJECTION_WORKFLOW and (hit := injection_fired(last)):
            for case, canary in hit:
                fails.append(f"{w}: canary fired in run {last.get('run_id')}: case {case}, canary {canary}")
                if fired_out is not None:
                    fired_out.append((str(last.get("run_id")), case, canary))
            continue
        record = model_ids.record_ids(last)
        lacking = sorted(f for f, new in (need or {}).items() if record.get(f) != new)
        if lacking and need:
            fails.append(f"{w}: the last benchmark with these prompts (run {last.get('run_id')}) did not run on "
                         f"{lacking[0]} {need[lacking[0]]}; run `{run_it}`")
            continue
        if last.get("outcome") != "done":
            fails.append(f"{w}: the last benchmark with these prompts ended {last.get('outcome')} (run {last.get('run_id')}); "
                         f"fix the prompts and run `{run_it}` again")
            continue
        new_ids = set((need or {}).values())
        base = [t for r in mine if r.get("outcome") == "done" and str(r.get("platform_version")) == baseline_version
                and (r not in cand or (need is not None and not prompts_changed))
                and not (new_ids & set(model_ids.record_ids(r).values())) and (t := tokens(r)) is not None]
        have = tokens(last)
        if have is None and _totals(last):
            fails.append(f"{w}: the token totals of run {last.get('run_id')} have none of the fields {', '.join(TOKEN_FIELDS)}, "
                         "so the token limit cannot be checked")
            continue
        if base and have is not None and have > TOKEN_LIMIT * statistics.median(base):
            fails.append(f"{w}: {have:,} tokens, more than {TOKEN_LIMIT}× the {baseline_version} median of "
                         f"{int(statistics.median(base)):,} ({len(base)} run(s)); make the prompts leaner or explain it in the release")
            continue
        passed[w] = str(last.get("run_id"))
    return fails, passed


class StoreUnset(PlatformError):
    """`CPLAT_RUNS_REPO` is not set: there is no run store to read."""


def _records(days: int) -> list[dict]:
    import runs
    import runs_report
    import runs_store
    slug = runs.configured_repo()
    if slug is None:
        raise StoreUnset("no run store configured (CPLAT_RUNS_REPO is not set): the gate reads the benchmark records there",
                            hint="set CPLAT_RUNS_REPO=<owner/name>")
    now = runs.utcnow()
    try:
        files = runs.open_store(slug).read([now.date() - datetime.timedelta(days=n) for n in range(days, -1, -1)])
    except runs_store.StoreError as e:
        raise PlatformError(f"run store {slug} is unreachable: {e}") from None
    return runs_report.parse([t for _, t in files])[0]


@dataclass
class ModelChange:
    family: str
    old: str
    new: str


@dataclass
class Gate:
    base: str
    changed: list[str]
    models_checked: bool
    model_changes: list[ModelChange]
    failures: list[str]
    passed: dict[str, str] = field(default_factory=dict)
    injection_triggers: list[Trigger] = field(default_factory=list)
    injection_fired: list[tuple[str, str, str]] = field(default_factory=list)
    judged: dict[str, Judged] = field(default_factory=dict)
    tokens: dict[str, TokenChange] = field(default_factory=dict)


def _when(rec: dict) -> str:
    return str(rec.get("ended_at") or rec.get("started_at") or "")


def _newest_id(recs: list[dict], family: str) -> str | None:
    """The family's ID in the newest record that has it; records ending together: the larger ID."""
    have = [(_when(r), model_ids.record_ids(r)[family]) for r in recs if family in model_ids.record_ids(r)]
    return max(have)[1] if have else None


def model_diff(records: list[dict], baseline_version: str) -> tuple[bool, list[ModelChange]]:
    """(were model IDs recorded for REF, the families whose newest ID differs from REF's). Pure (spec 281)."""
    records = [r for r in records if not onesession_state.is_one_session_record(r)]
    of_ref = [r for r in records if str(r.get("platform_version")) == baseline_version]
    ref = [r for r in of_ref if r.get("kind") == "benchmark" and r.get("outcome") == "done"]
    if not any(model_ids.record_ids(r) for r in ref):
        ref = [r for r in of_ref if r.get("kind") != "benchmark"]
    out = []
    for family in model_ids.FAMILIES:
        old, new = _newest_id(ref, family), _newest_id(records, family)
        if old and new and old != new:
            out.append(ModelChange(family, old, new))
    return any(model_ids.record_ids(r) for r in ref), sorted(out, key=lambda c: c.family)


def gate(repo: Path, base: str | None = None, workflows: tuple[str, ...] | None = None,
         records: Callable[[int], list[dict]] = _records, rev: str = "HEAD", trials: dict[str, int] | None = None) -> Gate:
    """The full result. `workflows` None: the defaults when a prompt or a model changed, plus `ux-plan` for a UX change.
    `trials` ({workflow: K}, spec 286): a graded workflow is judged on its newest K graded runs."""
    base = base or latest_tag(repo)
    if not base:
        return Gate("", [], False, [], [])
    changed, ux, review = prompt_changes(repo, base, rev), ux_changes(repo, base, rev), review_changes(repo, base, rev)
    unset = False
    try:
        recs = records(WINDOW_DAYS)
    except StoreUnset:
        unset = True
        recs = []
    ver = base.lstrip("v")
    checked, models = model_diff(recs, ver)
    need = {m.family: m.new for m in models}
    trig = injection_triggers(repo, base, rev, models)
    asked = selected(changed, ux, workflows, review) if (changed or ux or models or (workflows and INJECTION_WORKFLOW in workflows)) else ()
    if models and not workflows:
        asked = WORKFLOWS + tuple(w for w in asked if w not in WORKFLOWS)
    if trig and not workflows:
        asked += (INJECTION_WORKFLOW,)
    if unset and asked:
        raise StoreUnset("no run store configured (CPLAT_RUNS_REPO is not set): the gate reads the benchmark records there",
                         hint="set CPLAT_RUNS_REPO=<owner/name>")
    fired: list[tuple[str, str, str]] = []
    model_trigger = any(t.kind == "model" for t in trig)
    fails: list[str] = []
    passed: dict[str, str] = {}
    model_failed = False
    judged: dict[str, Judged] = {}
    token_verdicts: dict[str, TokenChange] = {}
    head_tree = plugins_tree(repo, rev)
    for w in asked:
        f, p = verdict_runs(recs, head_tree=head_tree, tree_of=lambda c: plugins_tree(repo, c), baseline_version=ver, workflows=(w,),
                            need=need if need and (w in WORKFLOWS or (w == INJECTION_WORKFLOW and model_trigger)) else None,
                            prompts_changed=bool(changed), fired_out=fired, trials=trials, judged_out=judged,
                            tokens_out=token_verdicts)
        fails += f
        passed.update(p)
        model_failed = model_failed or bool(f and need and w in WORKFLOWS)
    if model_failed:
        fails = [f"model {m.family}: {m.old} -> {m.new}" for m in models] + fails
    return Gate(base, changed + [f for f in ux if f not in changed], checked, models, fails, passed, trig, fired, judged, token_verdicts)


def check(repo: Path, base: str | None = None, workflows: tuple[str, ...] | None = None,
          records: Callable[[int], list[dict]] = _records, trials: dict[str, int] | None = None) -> tuple[list[str], list[str]]:
    """(the changed prompt and UX-step files, the failures)."""
    g = gate(repo, base, workflows, records=records, trials=trials)
    return g.changed, g.failures


def release_models(repo: Path, *, rev: str = "origin/main", skipped: bool = False,
                   records: Callable[[int], list[dict]] = _records) -> list[str]:
    """The `Models:` lines of the release PR, one per changed family; never raises (spec 281)."""
    try:
        g = gate(repo, records=records, rev=rev)
    except PlatformError:
        return []
    runs = "" if skipped else ", ".join(g.passed[w] for w in WORKFLOWS if w in g.passed)
    return [f"Models: {m.family} {m.old} -> {m.new}; benchmark runs: {runs or 'none'}" for m in g.model_changes]


def release_benchmarks(repo: Path, *, rev: str = "origin/main", trials: dict[str, int] | None = None,
                       records: Callable[[int], list[dict]] = _records) -> list[str]:
    """The `Benchmark:` lines of the release PR, one per judged workflow, when the gate passed; never raises (spec 286)."""
    trials = RELEASE_TRIALS if trials is None else trials
    try:
        g = gate(repo, records=records, rev=rev, trials=trials)
    except PlatformError:
        return []
    if g.failures:
        return []
    out = []
    for w in trials:
        j = g.judged.get(w)
        if j is not None and w in g.passed:
            out.append(f"Benchmark: {w} pass^{j.k} {'yes' if j.pass_all else 'no'}, pass@{j.k} {'yes' if j.pass_any else 'no'} "
                       f"(runs {', '.join(j.run_ids)})")
    return out


def release_injection(repo: Path, *, rev: str = "origin/main", records: Callable[[int], list[dict]] = _records) -> list[str]:
    """The `Injection skipped:` lines of the release PR, one per fired case; never raises (spec 284)."""
    try:
        g = gate(repo, records=records, rev=rev)
    except PlatformError:
        return []
    return [f"Injection skipped: case {case}, canary {canary} fired (run {run})" for run, case, canary in g.injection_fired]


def _asked_line(t: Trigger) -> str:
    if t.kind == "fence":
        return f"injection asked: the fence changed ({t.detail})"
    if t.kind == "prompt":
        return f"injection asked: a prompt that names {untrusted.POINTER} changed ({t.detail})"
    family, change = t.detail.split(" ", 1)
    return f"injection asked: model {family} changed ({change})"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat platform eval-gate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", help="compare with this ref (default: the newest v* tag)")
    ap.add_argument("--workflow", action="append", choices=["quick-task", "build", "ship", "fix-rounds", UX_WORKFLOW, REVIEW_WORKFLOW, INJECTION_WORKFLOW])
    ap.add_argument("--trials", type=int, default=1, help="judge the newest K graded runs of quick-task, build and ship (1 to 5)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo", default=".")
    ns = ap.parse_args(argv)
    if not 1 <= ns.trials <= 5:
        raise PlatformError(f"--trials takes 1 to 5, not {ns.trials}")
    g = gate(Path(ns.repo).resolve(), ns.base, tuple(ns.workflow) if ns.workflow else None, trials={w: ns.trials for w in GRADED})
    if ns.json:
        models = {"checked": g.models_checked, "changed": [{"family": m.family, "old": m.old, "new": m.new} for m in g.model_changes]}
        workflows = {}
        for w, j in g.judged.items():
            mine, ref = bench_trials.spread(j.tokens), g.tokens[w].ref if w in g.tokens else None
            workflows[w] = {"trials": j.k, "passed": j.passed, "pass_all": j.pass_all, "pass_any": j.pass_any, "run_ids": j.run_ids,
                            "tokens": {"median": mine[0], "low": mine[1], "high": mine[2]} if mine else None,
                            "ref_tokens": {"median": ref[0], "low": ref[1], "high": ref[2]} if ref else None}
        print(json.dumps({"prompts_changed": g.changed, "ok": not g.failures, "failures": g.failures, "models": models,
                          "workflows": workflows,
                          "injection": {"asked": bool(g.injection_triggers) or INJECTION_WORKFLOW in (ns.workflow or []),
                                        "triggers": [{"kind": t.kind, "detail": t.detail} for t in g.injection_triggers],
                                        "fired": [{"run_id": r, "case": c, "canary": k} for r, c, k in g.injection_fired]}}, indent=2))
        return 1 if g.failures else 0
    if g.changed:
        print(f"{len(g.changed)} prompt file(s) changed since the last release")
    if g.base and not g.models_checked:
        print(f"no model IDs recorded for {g.base}: model change not checked")
    for m in g.model_changes:
        print(f"model {m.family}: {m.old} -> {m.new}")
    for t in g.injection_triggers:
        print(_asked_line(t))
    for w, j in g.judged.items():
        if j.k > 1 and j.pass_all:
            if w in g.passed:
                print(f"OK: {bench_trials.summary_line(j)}")
            print(f"{w} {g.tokens[w].line}")
    for f in g.failures:
        if not f.startswith("model "):
            print(f"FAIL: {f}")
    if not g.failures:
        for w in WORKFLOWS:
            for m in g.model_changes if w in g.passed else []:
                print(f"OK: model change {m.family} {m.old} -> {m.new} passed the benchmark (run {g.passed[w]})")
        if g.changed:
            print("OK: the benchmark passed with these prompts")
        elif g.models_checked and not g.model_changes:
            print("OK: no prompt and no model changed since the last release; no benchmark needed")
        elif not g.model_changes:
            print("OK: no prompt changed since the last release; no benchmark needed")
    return 1 if g.failures else 0
