# Design — 281 A new model is a release: the eval gate runs on it

## Decisions

- **Model IDs come from the transcripts, as part of every run's `usage` section.** `runs_usage._wrap` already holds every attributed call (`Call.model`, role); it adds `usage.model_ids` for every run record, and the benchmark copies it into `benchmark.model_ids` (AC-281.1). So real runs carry IDs too, which the gate needs for its "current" side (A1) and the retro needs for its events (AC-281.6), with no second read of the transcripts.
- Departs from note "Subagent model IDs are already recorded per run (`agents[].model_id`…)": the gate and the retro do not read `agents[].model_id`. The coordinator reports it itself, it is optional, and it can be an alias (#1471: `--model-id sonnet`); a transcript's `model` field is what the API answered. `agents[].model_id` stays as it is.
- **One module owns families and IDs:** `scripts/cplat/model_ids.py`, pure, used by usage, gate and retro, so all three compare in the same way.
- **A record's ID for a family** is the largest string among its `claude-` IDs of that family (coordinator and subagents). That is deterministic, and newer IDs sort later (`claude-sonnet-4-5` < `claude-sonnet-4-6`, date suffixes). A record with two IDs of one family (for example a pinned coordinator next to new subagents) counts as the newer one.
- **"Full model ID" (AC-281.7) means `claude-` followed by lowercase letters, digits, `.` and `-`, with `opus`, `sonnet` or `haiku` as one of its dash-separated parts.** Every real ID names its family. The gate compares by family, and a typo such as `claude-sonet-4` is refused before a session starts. So `claude-4` stays refused.
- **The gate keeps `check()`'s `(changed, failures)` signature**, because `platrelease`, the spec 222 tests and the spec 151 release test call it or replace it. The new `gate()` returns the full result, and `check()` wraps it. `verdict_runs` gets an optional `need` (family → new ID). Its callers in `rules_retire` and `rules_rebaseline` pass nothing and behave as before.
- **The gate always reads the run store now**, even when no prompt changed, because a model change has no diff. A store that is not configured (`CPLAT_RUNS_REPO` unset) counts as "no records" when no prompt changed: the model check reports "not checked" (AC-281.4) instead of failing a release that has nothing to benchmark. A configured store that cannot be reached still fails, as today.
- **The release PR's `Models:` lines are computed in `_prepare` against `origin/main`.** That is the tree the gate checked in `_preflight`, and the place where the body is written. A release resumed in phase `branch` (which skips `_preflight`) gets them too.
- ADR: [ADR-176](../../adr/176-model-ids-gate-releases.md): a model ID behind an alias is part of what a release ships; runs record the IDs from the transcripts and the eval gate compares them per family since the last tag.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/model_ids.py` | family of an ID, the model IDs of a set of usage items, a record's IDs per family, model change events of a week | new |
| `scripts/cplat/runs_usage.py` | `_wrap` adds `usage.model_ids` | changed |
| `scripts/cplat/runs_bench.py` | `benchmark.model_ids` in the record; `--model` help names the `claude-` form | changed |
| `scripts/cplat/evalgate.py` | model check, `gate()`, `release_models()`, `--json` `models` key, new OK lines | changed |
| `scripts/cplat/retro_report.py` | `model_changes` in `report.json` and a `## Model changes` section | changed |
| `scripts/cplat/settings.py` | `_check` accepts a full model ID; new refusal message | changed |
| `scripts/cplat/headless.py`, `scripts/cplat/runs_bench_system.py` | help and docstring name the `claude-` form | changed |
| `scripts/cplat/platrelease.py` | the preflight message for a model-only failure; `Models:` lines in the PR body | changed |

## Contract

### `model_ids.py`

```python
FAMILIES = ("opus", "sonnet", "haiku")
def family_of(model_id: str | None) -> str | None
    # the family when model_id starts with "claude-" and one dash-separated part is a family, else None
    # "claude-sonnet-4-5-20250929" -> "sonnet"; "claude-3-5-haiku-20241022" -> "haiku"; "sonnet" -> None; "unknown" -> None
def is_full_id(value: str) -> bool
    # re.fullmatch(r"claude-[a-z0-9.-]+", value) and family_of(value) is not None
def from_items(items: Iterable[tuple]) -> dict
    # items: the (call, share, phase, role) tuples of runs_usage._wrap
    # -> {"coordinator": str | None, "subagents": {role: str | None}}
    # coordinator: calls with role "main" or "main (shared)"; subagents: every other role, keyed by role as in by_role
    # the ID of a group: the call.model with the most calls (sum of share) among non-failed calls whose model is_full_id;
    # ties -> the larger string; none -> None (never the alias, never "unknown")
def record_ids(rec: dict) -> dict[str, str]
    # family -> ID for one run record, from benchmark.model_ids and usage.model_ids (coordinator + subagent values);
    # only values with a family count; per family the largest string; {} when none
def changes(records: list[dict], week_start: datetime, week_end: datetime) -> list[dict]
    # AC-281.6, see "Retro" below
```

### Run record (AC-281.1)

`usage.model_ids` on every record with a usage section, and `benchmark.model_ids` on every benchmark record, with any outcome:

```json
"benchmark": { "...": "...", "coordinator_model": "sonnet",
               "model_ids": {"coordinator": "claude-sonnet-4-5-20250929",
                             "subagents": {"svc:coder": "claude-sonnet-4-5-20250929", "svc:architect": "claude-opus-4-5-20251101"}} }
```

`benchmark.model_ids` is `usage.model_ids` when the run has a usage section, else `{"coordinator": null, "subagents": {}}`. `coordinator_model` stays the alias or ID the run was started with.

### `cplat platform eval-gate` (AC-281.2, .3, .4, .8)

Definitions, all over the records of the run store within `WINDOW_DAYS` (45):

- **REF** = `--base`, else the newest `v*` tag; `ver` = REF without the leading `v`.
- **Baseline ID of a family**: `record_ids(r)[family]` of the newest (`ended_at`, then `started_at`) record with `kind == "benchmark"`, `outcome == "done"` and `platform_version == ver` that has the family. When no such benchmark record carries any ID, the same over the records with `platform_version == ver` and `kind != "benchmark"`, any outcome (A1).
- **Current ID of a family**: `record_ids(r)[family]` of the newest record of any kind and outcome that has the family.
- **checked** = at least one baseline ID exists. **Changed** = every family with both a baseline and a current ID, where they differ (A2), sorted by family.

Failures, in this order, each one line in `failures`:

1. For each changed family, while the model check fails: `model <family>: <old> -> <new>`.
2. For each workflow asked for: the defaults (`quick-task`, `build`) when a prompt or a model changed, plus `ux-plan` and `test-review` as today. The workflow verdict is `verdict_runs(..., need={family: new})`:
   - no candidate record (same `plugins/` tree, not dirty): `<w>: no benchmark ran with these prompts; run \`cplat platform runs benchmark <w> --plugins plugins --reset-first\`` (unchanged text).
   - the newest candidate lacks a needed ID (`record_ids(last).get(family) != new` for any family in `need`): `<w>: the last benchmark with these prompts (run <run_id>) did not run on <family> <new>; run \`cplat platform runs benchmark <w> --plugins plugins --reset-first\``.
   - an outcome other than `done`: the existing text, which names the run.
   - too many tokens: the existing text, which names both counts. With `need`, the baseline runs are the `done` runs of `ver` that carry none of the new IDs (records in the candidate set are excluded only when a prompt changed). So a model-only change still meets REF's median when the `plugins/` tree did not change.

The workflow verdicts of the model check apply to `quick-task` and `build` only (A3). An opt-in workflow (`ux-plan`, `test-review`) asked for by its own trigger is checked without `need`.

Text output, in this order:

```
<n> prompt file(s) changed since the last release            # only when n > 0
no model IDs recorded for <REF>: model change not checked     # when REF exists and not checked
model <family>: <old> -> <new>                                # each changed family, pass or fail
FAIL: <failure>                                               # each failure that does not start with "model "
OK: model change <family> <old> -> <new> passed the benchmark (run <run_id>)   # pass: per workflow (quick-task, build), per changed family
OK: the benchmark passed with these prompts                   # pass with n > 0 (unchanged)
OK: no prompt and no model changed since the last release; no benchmark needed  # pass, n == 0, checked, nothing changed
OK: no prompt changed since the last release; no benchmark needed               # pass, n == 0, not checked (or no REF)
```

Exit 0 on a pass, 1 on a fail.

`--json`: `{"prompts_changed": [...], "ok": bool, "failures": [...], "models": {"checked": bool, "changed": [{"family": str, "old": str, "new": str}]}}`. `failures` includes the `model …` lines while the model check fails.

Python API:

```python
class StoreUnset(PlatformError)                    # raised by _records when CPLAT_RUNS_REPO is unset
@dataclass
class ModelChange: family: str; old: str; new: str
@dataclass
class Gate:
    base: str                      # REF ("" when none)
    changed: list[str]             # changed prompt and UX-step files
    models_checked: bool
    model_changes: list[ModelChange]
    failures: list[str]
    passed: dict[str, str]         # workflow -> run_id of the record that passed it
def model_diff(records: list[dict], baseline_version: str) -> tuple[bool, list[ModelChange]]   # pure
def gate(repo: Path, base: str | None = None, workflows: tuple[str, ...] | None = None,
         records: Callable[[int], list[dict]] = _records, rev: str = "HEAD") -> Gate
def check(repo, base=None, workflows=None, records=_records) -> tuple[list[str], list[str]]   # (gate.changed, gate.failures)
def release_models(repo: Path, *, rev: str = "origin/main", skipped: bool = False,
                   records: Callable[[int], list[dict]] = _records) -> list[str]   # never raises; [] without REF or change
```

`gate` without REF returns a pass without reading records. When no prompt or UX file changed and `records` raises `StoreUnset`, the records are `[]`. `rev` is the commit whose prompt diff (`REF...rev`) and `plugins/` tree are checked.

### Release (AC-281.5)

- `_preflight` with a failing gate: when prompts changed, the message stays as today (`eval gate: <n> prompt file(s) changed since the last release and <failures joined by "; ">`). When only models changed: `eval gate: the models changed since the last release; <failures joined by "; ">`. The `model <family>: <old> -> <new>` lines are among the failures. The hint is unchanged, and nothing is branched.
- `_prepare` appends one line per changed family to the PR body, after the existing text and before the `Eval gate skipped` line, as a block preceded by a blank line:
  `Models: <family> <old> -> <new>; benchmark runs: <quick-task run_id>, <build run_id>`, or with `--skip-eval`: `Models: <family> <old> -> <new>; benchmark runs: none`.
  `release_models(repo, rev="origin/main", skipped=bool(skip_eval))` gives them. A store error or a missing REF gives no lines.

### Retro (AC-281.6)

`report.json` gains `"model_changes": [{"family": str, "old": str, "new": str, "date": "YYYY-MM-DD", "run_id": str}]`, always present and sorted by family. `model_ids.changes(records, start, end)`:

- dedupe by `run_id` (first wins) and sort by (`ended_at`, `run_id`);
- old ID of a family = `record_ids` of the newest record ending before `start` that has the family; no old ID means no event;
- the first record ending in `[start, end)` whose ID for that family differs from the old one gives one event: `date` = its `ended_at` date, `run_id` = its run id. At most one event per family.

Rendering (private and public; model IDs and run ids are already public vocabulary), after `## Agents`:

```
## Model changes
- model change <family>: <old> -> <new> on <date> (run <run_id>)
```

or the single line `none` when the list is empty.

### Coordinator model (AC-281.7)

`settings._check(value, where)` accepts `value in MODELS or model_ids.is_full_id(value)`. Anything else raises `unknown coordinator model '<value>' in <where>: use sonnet, opus or haiku, or a full model ID claude-<…> (for example claude-sonnet-4-5)`, for the flag and for every value in both settings files, before a run record or a session starts (as today). The value goes unchanged to `claude --model` and into `coordinator_model` of the run state and the benchmark record.

## Data

No new store or file. New fields: `usage.model_ids` (every run record with usage), `benchmark.model_ids`, and `model_changes` in the retro `report.json`. Records from before this spec lack them, and every reader treats them as absent (AC-281.4).

## Tests the testers own

- `tests/cplat/test_151_eval_gate.py::test_no_prompt_change_needs_no_benchmark_ac_151_1` asserts that the store is not read, which AC-281.8 supersedes. The AC-281.8 test replaces it.
- `tests/cplat/test_headless_model.py::test_an_unknown_model_is_refused_before_anything_starts` (AC-100.5, superseded by AC-281.7) keeps passing under this design (`claude-4` names no family; the message still contains `sonnet, opus or haiku`). The AC-281.7 test adds the accepted `claude-…` case.
