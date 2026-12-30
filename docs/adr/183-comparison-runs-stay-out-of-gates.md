# ADR-183: Comparison runs stay out of gates

**Status:** Proposed (2026-12-30)

## Context

Spec 291 runs the same graded tasks in three setups (`plain`, `light`, `full`) on a main model chosen per comparison, and runs trials before it. These records live in the same private run store as the release benchmarks, journeys and everyday runs. Every reader of that store would count them by default: the eval gate (graded runs, token baselines and model-change detection, specs 151, 281, 286), `cplat platform release`, `cplat platform rules rebaseline`, `cplat platform runs report` with and without `--benchmarks`, and the weekly retro, whose output becomes a public issue (AC-291.10). An experiment must never pass, block or shift a release, and a model ID chosen for an experiment must never appear as a model change.

Runs started inside a comparison run (in `full`: the `cplat headless` record and the build and ship records under it) must be recognised too. Today that works through `CPLAT_BENCHMARK`, a variable that names what is measured and is therefore refused by AC-291.13.

Filtering in each reader would need one change per reader, and the next reader would forget it.

## Decision

Records of setup comparisons and their trials, and every run started inside one, are dropped where the run store is parsed, so no gate, baseline, report or retro counts them; only the comparison command reads them.

- A comparison run is a record of kind `comparison`. Before its session starts, the command writes a `comparison-run` follow-up with the run id to the store, so that a run interrupted before its record is written still marks its children.
- A run started inside one is linked only by the existing `parent` chain (`CPLAT_RUN_PARENT`, a variable the foundry sets in normal work). The setup and the comparison id reach the store only after the session has ended.
- `runs_report.parse(texts)` removes the comparison records, the follow-ups whose kind starts with `comparison-`, and every record whose `parent` chain leads to a comparison run id. `parse(texts, comparisons=True)` keeps them; only the comparison command uses it.

## Consequences

- Every present and future reader that goes through `runs_report.parse` leaves the records out without its own filter. A reader that reads store files without `parse` must call it, or apply `runs_report.comparison_ids`.
- A child is dropped only when its comparison run or that run's `comparison-run` follow-up is in the same read. Both are written no later than the child ends, so a window that ends today always holds them.
- Kind `comparison` is not `benchmark`, so the gate's own `kind == "benchmark"` filters leave the records out a second time.
- A later spec that wants experiment runs to count somewhere has to change this ADR, not one reader.
