---
spec_id: 281-a-new-model-is-a-release-the-eval-gate
shape: platform
spec_hash: 738c6eef14b9
summary: Runs record the model IDs from their transcripts; the eval gate fails on a model ID change per family since the last tag until quick-task and build passed on the new IDs; the release PR names the change, the weekly retro shows it as an event, and the coordinator can be pinned to a full model ID
tasks:
  - id: t1
    title: model_ids module; usage.model_ids on every run, benchmark.model_ids on every benchmark record
    files: [scripts/cplat/model_ids.py, scripts/cplat/runs_usage.py, scripts/cplat/runs_bench.py, tests/cplat/test_model_ids_unit.py]
    covers: [AC-281.1, AC-281.6, AC-281.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: Docs — the gate and the release on a model change, pinning the coordinator and the subagents, changelog fragment
    files: [CONTRIBUTING.md, docs/unattended-delivery.md, scripts/cplat/benchmark/README.md, site/src/content/docs/concepts/agents.md, docs/changelog.d/281-a-new-model-is-a-release-the-eval-gate.added.md]
    covers: [AC-281.5, AC-281.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The eval gate checks model IDs per family against REF and asks quick-task and build to pass on the new IDs
    files: [scripts/cplat/evalgate.py, tests/cplat/test_evalgate_models_unit.py]
    covers: [AC-281.2, AC-281.3, AC-281.4, AC-281.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: The weekly retro lists one model change event per family
    files: [scripts/cplat/retro_report.py, tests/cplat/test_retro_model_changes_unit.py]
    covers: [AC-281.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: coordinator_model and --model accept a full claude- model ID
    files: [scripts/cplat/settings.py, scripts/cplat/headless.py, scripts/cplat/runs_bench_system.py, tests/cplat/test_settings_model_id_unit.py]
    covers: [AC-281.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: The release stops on a model change and its PR names the models
    files: [scripts/cplat/platrelease.py, tests/cplat/test_platrelease_models_unit.py]
    covers: [AC-281.5]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 281 A new model is a release: the eval gate runs on it

The contract is in [design.md](design.md). Levels: t1, t6 → t2, t3, t4 → t5.

## t1 — model_ids module; usage.model_ids on every run, benchmark.model_ids on every benchmark record

**Files:** scripts/cplat/model_ids.py, scripts/cplat/runs_usage.py, scripts/cplat/runs_bench.py, tests/cplat/test_model_ids_unit.py
**Covers:** AC-281.1 (fully), AC-281.6 and AC-281.7 (the pure helpers they use)
**Goal:** one pure module knows model families and IDs. Every run's usage section records the coordinator's and each subagent's model ID read from the transcripts, and the benchmark record copies them as `benchmark.model_ids`, whatever the outcome.

**Implementation notes:**
- `model_ids.py`: `FAMILIES`, `family_of`, `is_full_id`, `from_items`, `record_ids`, `changes`, exactly as in design.md "Contract / model_ids.py" and "Retro". No I/O, no imports from `runs*` (the retro report must stay pure).
- `from_items` takes the `(call, share, phase, role)` tuples. The coordinator group is roles `main` and `main (shared)`, and every other role is a subagent key. A group's ID is the model of the most calls (sum of share) among non-failed calls with `is_full_id(call.model)`, ties to the larger string, else `None`. `transcripts._safe` already turns odd names into `unknown`, which counts as no ID.
- `runs_usage._wrap(items, …)`: add `"model_ids": model_ids.from_items(items)` to the returned dict. The except fallback in `for_run` keeps its shape and gets no key.
- `runs_bench.main`, in the `runs.finish` fields: `"model_ids": (usage or {}).get("model_ids") or {"coordinator": None, "subagents": {}}`. Usage stubs in existing tests lack the key, so read it with `.get`.
- `runs_bench` `--model` help: `coordinator model for the run (sonnet, opus, haiku or a full model ID claude-<…>); else the settings files, else sonnet`.
- `changes(records, start, end)`: dedupe by run_id, sort by (`ended_at`, `run_id`), old ID = newest record before `start` with the family, first in-week record with a different ID = the event, at most one per family, sorted by family.
- Unit tests: family parsing (`claude-3-5-haiku-…`, `claude-opus-4-5`, alias, `unknown`, `claude-sonet-4`), `from_items` with mixed and failed calls, `record_ids` over both sources, `changes` with no before ID, a change, and a mid-week second change.

**Done when:** the AC-281.1 acceptance tests pass, plus the unit tests.

## t6 — Docs: the gate and the release on a model change, pinning the coordinator and the subagents, changelog fragment

**Files:** CONTRIBUTING.md, docs/unattended-delivery.md, scripts/cplat/benchmark/README.md, site/src/content/docs/concepts/agents.md, docs/changelog.d/281-a-new-model-is-a-release-the-eval-gate.added.md
**Covers:** AC-281.5, AC-281.7 (the documented part: release lines, pinning)
**Goal:** a releaser knows that a model change asks for `quick-task` and `build`, and what the gate and the PR say. A user knows how to roll back by pinning: the coordinator through `coordinator_model: claude-…` or `--model claude-…`, and the subagents through Claude Code's own model settings (A6).

**Implementation notes:**
- CONTRIBUTING.md, Releases (the eval gate paragraph): a model ID change per family since the last tag fails the gate until `quick-task` and `build` pass on the new IDs. Name the `model <family>: <old> -> <new>` line, the "not checked" case for old records, and the `Models:` PR line (with `--skip-eval`: `benchmark runs: none`).
- docs/unattended-delivery.md (the `coordinator_model` paragraph) and the site page concepts/agents.md: a full model ID such as `claude-sonnet-4-5` pins the coordinator. Subagents follow their alias, which Claude Code resolves. Pin them with Claude Code's alias settings (`ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL`, `ANTHROPIC_DEFAULT_HAIKU_MODEL`; check the names against Claude Code's model configuration docs before writing).
- scripts/cplat/benchmark/README.md: one sentence that a model change also asks for the default benchmarks, and that a record holds `benchmark.model_ids`.
- Fragment format per `docs/changelog.d/README.md`. Write user-facing text, no spec number in guide pages (spec 173).
- Do not edit `plugins/**`: no prompt or README changes, so no plugin version bump.

**Done when:** `devbox run quality` (Markdown links, docs checks) is green.

## t2 — The eval gate checks model IDs per family against REF and asks quick-task and build to pass on the new IDs

**Files:** scripts/cplat/evalgate.py, tests/cplat/test_evalgate_models_unit.py
**Covers:** AC-281.2, AC-281.3, AC-281.4, AC-281.8
**Goal:** `cplat platform eval-gate` fails when a family's current ID differs from REF's, until the newest same-tree benchmark of `quick-task` and of `build` ran on every new ID, ended `done` and stayed within 1.5 times REF's median. It says so in the lines and the JSON of design.md.

**Implementation notes:**
- Add `StoreUnset(PlatformError)` and raise it from `_records` for an unset `CPLAT_RUNS_REPO` (same message and hint). Callers that catch `PlatformError` keep working.
- `model_diff(records, ver)`: baseline from REF's `done` benchmark records, else REF's non-benchmark records (A1). Current from the newest record of any kind. Changed families sorted. Use `model_ids.record_ids`.
- `verdict_runs(..., need: dict[str, str] | None = None, prompts_changed: bool = True)`. Without `need` the behaviour is byte for byte today's (rules_retire and rules_rebaseline call it). With `need`: the "did not run on <family> <new>" failure, and token baseline records exclude those carrying any new ID. Candidates are excluded only when `prompts_changed`.
- `gate(repo, base, workflows, records, rev)`: return a pass without REF and without reading records. Read records once (on `StoreUnset` with no prompt or UX change, use `[]`). Workflows = `selected(...)` plus the defaults when models changed. Apply `need` to `quick-task` and `build` only. Put the `model …` lines first in `failures` while any model verdict fails. Fill `passed`.
- Pass `rev` through `prompt_changes`, `ux_changes`, `review_changes` and `plugins_tree` (`REF...rev`), default `HEAD`.
- `check()` returns `(g.changed, g.failures)`: the same signature.
- `release_models(repo, rev, skipped, records)`: the `Models:` lines of design.md. It never raises (any `PlatformError` → `[]`).
- `main`: the text order and the `--json` `models` key exactly as in design.md. Update the module docstring.
- Unit tests: `model_diff` (one-sided family, fallback to real runs, no IDs), the `need` verdict branches, and `release_models` with and without `skipped`.

**Done when:** the AC-281.2, .3, .4 and .8 acceptance tests pass. The spec 151 (except the superseded AC-151.1 test), 168, 180 and 222 gate tests stay green.

## t3 — The weekly retro lists one model change event per family

**Files:** scripts/cplat/retro_report.py, tests/cplat/test_retro_model_changes_unit.py
**Covers:** AC-281.6
**Goal:** `report.json` holds `model_changes`, and the private and public renderings show a `## Model changes` section with one line per event or `none`.

**Implementation notes:**
- In `build`: `rep["model_changes"] = model_ids.changes(records, start, end)`, using the raw `records` (the 4-week window `retro.py` already reads), not `_split`'s two weeks.
- In `_render`, after `## Agents`: `## Model changes`, then `- model change <family>: <old> -> <new> on <date> (run <run_id>)` per event, else `none`. Use `r.get("model_changes")`: a report.json from before this spec has no key, so skip the section.
- No evidence index entries (the values are not numbers).
- Unit tests: a week with a change, a week without, and a family first seen in the week (no event).

**Done when:** the AC-281.6 acceptance tests pass. The existing retro tests stay green.

## t4 — coordinator_model and --model accept a full claude- model ID

**Files:** scripts/cplat/settings.py, scripts/cplat/headless.py, scripts/cplat/runs_bench_system.py, tests/cplat/test_settings_model_id_unit.py
**Covers:** AC-281.7
**Goal:** a headless run or a benchmark starts the coordinator on an alias or a full model ID and records it. Any other value is refused before anything starts, with the message of design.md.

**Implementation notes:**
- `settings._check`: accept `value in MODELS or (isinstance(value, str) and model_ids.is_full_id(value))`. New message: `unknown coordinator model '<value>' in <where>: use sonnet, opus or haiku, or a full model ID claude-<…> (for example claude-sonnet-4-5)`. Update the docstring and the map-value error (`a model name or a map of model names`, which stays).
- headless.py: the module docstring (line 14-15) and the `--model` help name the `claude-<…>` form. The run state already records `coordinator_model`, so no other change is needed.
- runs_bench_system.py `--model` help, same wording.
- Unit tests: an accepted full ID from the flag, the project file and the user map; refusal of `claude-4`, `claude-sonet-4`, `Claude-Sonnet-4` and `gpt-5`.

**Done when:** the AC-281.7 acceptance tests pass. `tests/cplat/test_headless_model.py` stays green.

## t5 — The release stops on a model change and its PR names the models

**Files:** scripts/cplat/platrelease.py, tests/cplat/test_platrelease_models_unit.py
**Covers:** AC-281.5
**Goal:** `cplat platform release` stops before the release branch with the gate's `model …` lines when the model check fails. On a pass with a model change, or with `--skip-eval`, the PR body carries one `Models:` line per changed family.

**Implementation notes:**
- `_preflight`: keep calling `evalgate.check(repo)` (the spec 151 release test replaces it). On failures with no changed prompt file, the message is `eval gate: the models changed since the last release; <failures joined by "; ">`. With changed prompts the message is unchanged. Same hint.
- `_prepare`: before `ship.gh(["pr", "create", …])`, run `lines = evalgate.release_models(repo, rev="origin/main", skipped=bool(skip_eval))`. If any, append `"\n\n" + "\n".join(lines)` to the body before the `Eval gate skipped` line.
- Unit tests: the model-only preflight message (with `evalgate.check` replaced), and the body with lines, without lines and with `--skip-eval` (with `evalgate.release_models` and `ship.gh` replaced).

**Done when:** the AC-281.5 acceptance tests pass. `tests/cplat/test_151_eval_gate.py::test_the_release_stops_before_its_branch_and_skip_eval_overrides_ac_151_4` stays green.
