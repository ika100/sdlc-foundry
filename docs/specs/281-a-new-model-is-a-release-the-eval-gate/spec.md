---
spec_id: 281-a-new-model-is-a-release-the-eval-gate
title: 'A new model is a release: the eval gate runs on it'
status: done
priority: P1
shape: platform
docs: needed
---

# 281 — A new model is a release: the eval gate runs on it

## Problem

The eval gate (spec 151) asks for a benchmark only when a prompt under `plugins/*/{agents,commands,references,skills}/` changed since the last `v*` tag. The agents and the coordinator name models by alias (`opus`, `sonnet`, `haiku`), and Claude Code resolves an alias to a model ID at run time. When a new model ID is released behind an alias, every agent of every run changes behaviour at once, with no diff in this repo, so no gate catches it; it shows up only in the next journey (guard: at most 90 minutes and USD 14) or in a user's run. The benchmark record keeps only the coordinator's alias, so even afterwards a cost or time shift cannot be tied to the model change. A model upgrade is a fleet-wide deployment: it needs a canary (the benchmark), a record of what changed, and a way back (pinning the previous model ID).

## Stories

As the person releasing the platform, I want the eval gate to fail when the models behind the aliases changed since the last release, until the benchmark passed on the new models, so that a model regression is found in minutes, before users meet it.

As the person releasing the platform, I want the gate and the release PR to name the old and new model IDs, so that the release says why the agents may behave differently.

As a platform maintainer reading the weekly retro, I want a model change shown as an event, so that a cost or time shift can be tied to it.

As a platform user, I want to pin the coordinator to a full model ID, so that I can roll back to the previous model while a new one is being checked.

## Acceptance criteria

- **AC-281.1** Given a benchmark run, when it finishes with any outcome, then its record holds `benchmark.model_ids` with `coordinator` (the model ID the coordinator session used, for example `claude-sonnet-…`) and `subagents` (a map from each subagent that ran to the model ID it used), read from the run's transcripts, next to the unchanged alias `coordinator_model`; an ID the transcripts do not carry is `null`, never the alias.
- **AC-281.2** Given the last release REF (default: the newest `v*` tag) and no prompt changed, when `cplat platform eval-gate` runs and, for a model family (`opus`, `sonnet`, `haiku`) seen on both sides, the current model ID differs from the baseline ID, then the gate fails with one line per changed family `model <family>: <old ID> -> <new ID>` and the `cplat platform runs benchmark <w> --plugins plugins --reset-first` command for `quick-task` and `build`; the baseline ID is the one in REF's `done` benchmark records, the current ID the one in the newest record of the run store within 45 days that carries an ID of that family.
- **AC-281.3** Given a model change, when for each of `quick-task` and `build` the newest benchmark record run with this checkout's `plugins/` tree carries the new ID of every changed family, has outcome `done` and at most 1.5 times the tokens of the median `done` run of that workflow on REF, then the gate passes and prints `OK: model change <family> <old ID> -> <new ID> passed the benchmark (run <run_id>)` per workflow; with more tokens it fails naming both counts, with another outcome it fails naming the run.
- **AC-281.4** Given no record of REF carries a model ID (records written before this spec), when the gate runs, then the model check does not fail the gate and prints `no model IDs recorded for <REF>: model change not checked`; `--json` output carries `models: {"checked": false, "changed": []}`, and when checked `{"checked": true, "changed": [{"family", "old", "new"}]}`.
- **AC-281.5** Given `cplat platform release` from a clean `main`, when the eval gate fails for a model change, then the release stops before it creates the release branch with the gate's `model <family>: <old ID> -> <new ID>` lines; when the gate passes with a model change, or `--skip-eval "<why>"` is given, then the release PR body carries a `Models:` line per changed family naming the old ID, the new ID and the benchmark run ids (none with `--skip-eval`).
- **AC-281.6** Given run records of a week in which a model family is first used with an ID different from the ID it used before that week, when the weekly retro report is built, then it lists one `model change` event per family with the old ID, the new ID, the date and the run id of the first run that used the new ID; a week without a change lists no such event.
- **AC-281.7** Given `coordinator_model` in a settings file or `--model` holding `sonnet`, `opus`, `haiku` or a full model ID starting with `claude-`, when a headless run or a benchmark starts, then the coordinator runs on that model and the run records it; any other value is refused before anything starts, with a message naming the three aliases and the `claude-<…>` form (replaces AC-100.5).
- **AC-281.8** Given no prompt changed and no model family changed since REF, when the gate runs, then it passes and says `OK: no prompt and no model changed since the last release; no benchmark needed` (replaces AC-151.1).

## Non-goals

- The gate does not start a session or call the model to find the current IDs: it reads only recorded runs, because a probe needs a Claude session and costs tokens.
- No automatic rollback: pinning is a setting the person sets (AC-281.7); pinning the subagents' models is documented, not automated.
- No new benchmark task and no change to the 1.5 times token limit or the default workflows (spec 151).
- The `ux-plan` and `test-review` benchmarks are not asked for by a model change.
- No model change entry in the changelog; the release PR names it.

## Assumptions

- **A1** The gate decides "the IDs a benchmark of this checkout would use" from recorded runs: per family, the ID of the newest run-store record within 45 days that carries one (benchmark or real run), compared with REF's `done` benchmark records, falling back to REF's real run records when no benchmark record of REF carries an ID (other option: compare only benchmark records, or probe the model with a short session; affects AC-281.2, AC-281.4).
- **A2** Model IDs are compared per family (`opus`, `sonnet`, `haiku`, taken from the ID's name), and a family seen on one side only is no change, because a short run does not call every agent (other option: compare the whole set of IDs; affects AC-281.2, AC-281.3).
- **A3** A model change asks for the default workflows `quick-task` and `build` only, as a prompt change does (other option: also `ship`; affects AC-281.2, AC-281.3).
- **A4** A record from before this spec without IDs does not fail the gate; the gate says it did not check, so the first release after this spec is not blocked (other option: fail until a benchmark with IDs ran; affects AC-281.4).
- **A5** The model change event goes into the weekly retro report only (other option: also `cplat platform runs report`; affects AC-281.6).
- **A6** Rollback pins the coordinator by accepting a full `claude-` model ID in `coordinator_model`; the subagents are pinned through Claude Code's own model settings, described in the guide (other option: a platform setting per subagent; affects AC-281.7).

## Notes for the architect

- Subagent model IDs are already recorded per run (`agents[].model_id`, shown as `model_ids` in the agent report); the coordinator's ID is in the transcripts' `model` field. The gate's existing token check and plugins-tree match can be reused for the model case.

## Open questions

## Changelog

- 2026-12-27 created
- 2026-12-27 priority P1 given by you
- 2026-12-27 approved
- 2026-12-27 building
- 2026-12-27 done
