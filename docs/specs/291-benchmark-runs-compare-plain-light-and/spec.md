---
spec_id: 291-benchmark-runs-compare-plain-light-and
title: Benchmark runs compare plain, light and full setups
status: draft
priority: P1
shape: platform
docs: needed
---

# 291 — Benchmark runs compare plain, light and full setups

## Problem

Nobody knows whether the foundry gives better results than Claude Code alone. Every benchmark run uses the foundry, so the records show what a run costs and, with spec 286, whether its code is right, but not what the same task would have given without the role agents or without the foundry at all. The maintainer has to decide what to keep: everything, only the templates and checks, or only deployment and operations. Without a control that decision rests on opinion, and a claim that the foundry is better has no proof behind it. The sample is small (nine runs per setup), so the result must also say when it decides nothing.

## Stories

As the platform maintainer, I want the same graded tasks run by plain Claude Code, by a light setup without role agents and by the full foundry, so that I can decide from results which parts to keep.

As the platform maintainer, I want the report to separate a clear difference from noise, so that I do not remove agents, or publish a claim, because of a few lucky runs.

As the person releasing the platform, I want these runs kept out of the release gate and its baselines, so that an experiment never passes, blocks or shifts a release.

## Acceptance criteria

The three setups. `plain`: Claude Code with the task prompt only. `light`: the repo's templates, its `CLAUDE.md` and the deterministic `cplat` and `devbox run` checks, without role agents. `full`: the foundry as it is in the checkout. A cell is one task in one setup and holds three runs.

The three tasks. `build`: the count endpoint of today's `build` benchmark, with its hidden tests from spec 286. `due-dates`: a harder feature on the same API, described below. `existing-change`: a change to a codebase the foundry did not generate. `build` and `due-dates` run on a private copy of `todo-api` at commit `136a96f`, the one the benchmark pins today; the public repo is never used. The two new tasks each have their own hidden tests and reference solution, under the rules of AC-286.1 to AC-286.5.

What the `due-dates` statement asks for, and its hidden tests check, each point with at least one test:

1. `POST /todos` and `PATCH /todos/{id}` accept an optional `due_on`, a real calendar date written `YYYY-MM-DD`. A todo that has one is returned with `due_on`; a todo without one is returned with exactly the four fields it has today.
2. In a `PATCH`, `"due_on": null` removes the date, a missing `due_on` keeps it, and a body with only `due_on` is valid.
3. Any other `due_on` (for example `2027-02-29`, `2027-2-1`, a timestamp, a number or `""`) is answered with `422` and the code `due_on_invalid`, and nothing is stored or changed, valid fields of the same request included.
4. `GET /todos` takes the filters `done=true|false` and `due_before=<date>` (strictly earlier; a todo without a date never matches), alone or together; another value is answered with `422` and the code `invalid_request`.
5. `GET /todos?sort=due_on` returns the earliest date first, todos without a date last and equal dates in today's order, also together with the filters; without parameters the list is as it is today.
6. The new version started on a database the pinned version wrote keeps every todo unchanged and accepts due dates for them, with no manual step.

- **AC-291.1** Given a clean platform checkout, when `cplat platform runs compare --model <full model ID> [--max-cost <USD>]` runs, then it does the 27 runs of `build`, `due-dates` and `existing-change` one after another in rounds (each round runs every task once in every setup), starts each run from its private sample repo reset to the pinned revision, grades it with the task's hidden tests (AC-286.1 to AC-286.4), and writes one record per run with `benchmark.setup` and a comparison id; the same command after an interruption continues that comparison and starts only runs that have no valid record yet. With `--dry-run` it starts no session and prints the runs in order and the full prompt of each cell.
- **AC-291.2** Given the command, when `--max-cost` (default and highest value: 120) is above 120, the price table has no entry for exactly the `--model` ID (an older model's price is not used instead), `plugins/` has uncommitted changes, a sample repo is not private, the run store is not configured or not private, or the reference check (AC-286.5) of any of the three tasks fails, for `existing-change` on the original and on the adopted revision, then it exits 1 naming the reason and starts no session; `--check-reference` runs only that check for the three tasks. When the cost of the comparison's runs so far, estimated at list prices with invalid runs included, has reached the limit, then it starts no further run and prints `spending limit reached: USD <spent> of <limit>; <n> of 27 runs done`; after the first round it prints the projected cost of all 27 runs.
- **AC-291.3** Given one task, when its prompts for the three setups are compared, then each contains the same task statement word for word (what to change, the criteria and what is out of scope, with no slash command, agent name or foundry term) and the same instruction to finish with an open PR; only `full` adds the foundry's plan and build commands, and it receives the statement of all three tasks as an approved spec that adds only the front matter and the criterion ids.
- **AC-291.4** Given a run, when its session starts, then in `plain` it has no sdlc-foundry plugin, agent, command or hook, no `cplat` command, and no `CLAUDE.md` or `.claude/` folder in the clone; in `light` it has the repo's `CLAUDE.md`, the `cplat` command, the `devbox run` recipes and the foundry's hooks, but no sdlc-foundry agent or slash command, and its `CLAUDE.md` names none; in `full` it has the plugins of this checkout. In every setup nothing personal from the machine is loaded: no user-level `CLAUDE.md`, memory, plugin, agent, command, hook or MCP server.
- **AC-291.5** Given a finished run, when its record is written, then `benchmark.loaded` lists the plugins, agents, commands, hooks, MCP servers and instruction files its sessions really had, read from the sessions' own output and transcripts, and the model IDs used; when the list breaks AC-291.4 or cannot be read, the main session's model is not `--model`, grading failed (AC-286.4), the transcript shows a read of another run's PR or branch or of the public `todo-api` repo, or the run ended because of a usage limit, the network or GitHub, then the run is marked `invalid: <reason>`, counts in no figure except cost spent, and is run again when the command continues the comparison.
- **AC-291.6** Given the runs of one task, when their records are compared, then all setups had the same main-session model, source code revision, hidden tests, permission rules, time limit and cost limit per run (240 minutes and USD 15 for every task); for `build` and `due-dates` every setup starts from the same commit of the private copy and differs only in the Claude Code files of AC-291.4; for `existing-change`, `plain` starts from the pinned original and `light` and `full` from that revision plus one adoption commit, which changes no application code and no existing test, and the report names the adoption as a one-time effort outside the runs' figures.
- **AC-291.7** Given a valid run, when it ends, then its record says `person_needed: yes` with one reason exactly when the run escalated (`escalated`), reached its time or cost limit (`limit`), or ended without a new PR, for example with a question (`no PR`); a run that opened a PR whose hidden tests fail is `person_needed: no` and counts as not passed.
- **AC-291.8** Given a comparison, when `cplat platform runs compare --report [<comparison id>]` runs (default: the newest), then it starts no session and prints per setup, and per task within each setup: runs passed of runs done, pass^3 (`yes` or `no` per task), median and spread (lowest to highest) of estimated cost, tokens and minutes over all valid runs, runs that needed a person with their reasons, invalid runs, and the model IDs of the main session and of the subagents; the header names the platform commit, the sample revisions and the price table date, and `--json` carries the same figures with the run ids.
- **AC-291.9** Given a complete comparison (three valid runs in all nine cells), when the report compares two setups, then it calls the pass rate clearly better only when one setup passed at least 5 of its 9 runs more than the other, else it prints `no clear difference (<a> of 9 vs <b> of 9): nine runs per setup cannot show a smaller gap`, and it calls cost, tokens or time different for a task only when the medians differ by more than the larger spread. It ends with exactly one line, the first that applies: `plain did at least as well as light and full` (plain passed as many runs as each or more), `light did at least as well as full`, `full clearly better than light and plain`, or `no decision: the difference is within noise`; when all 27 runs passed it adds `every run passed: these tasks are too easy to show a quality difference`. With a cell incomplete it prints the figures and `no decision: <n> of 27 valid runs`.
- **AC-291.10** Given records of a comparison and the runs started inside them, when `cplat platform eval-gate`, `cplat platform release`, `cplat platform rules rebaseline`, `cplat platform runs report` (with or without `--benchmarks`) or the weekly retro reads the run store, then none of these records counts, in any setup including `full`: not as a graded run, token baseline or model ID (so `--model` never appears as a model change), and not in the public retro issue; the records and the report are written only to the private run store and the terminal.

## Non-goals

- Other coding agents, and an LLM judge: grading stays with the hidden tests of spec 286.
- Running the comparison in CI or as part of a release.
- Removing or changing an agent. The maintainer decides that from the result.
- Publishing the result. That needs the maintainer's agreement and its own change.
- Measuring merge, deployment and operations: every task ends at an open PR, so the result says nothing about those parts of the foundry.
- Proving that two setups are equal. Nine runs per setup can show a large gap only.
- More than three runs per cell, or pooling several comparisons.

## Assumptions

- ~~**A1** The tasks are `quick-task`, `build` and one new task `existing-change`, because the first two get hidden tests with spec 286.~~ Revised 2026-12-29 by the maintainer: the harder task `due-dates` replaces `quick-task`, because every setup would probably pass a one-line change; AC-291.1.
- **A2** `existing-change` uses a private copy of a small Python HTTP service with a permissive licence, 2,000 to 20,000 lines and its own tests, that the foundry did not generate; the change is one its upstream project does not have, and the plan names the repo (other option: a change to `todo-api`, which needs no adoption but favours the foundry; affects AC-291.1, AC-291.6).
- **A3** The foundry setups get that repo already adopted with `cplat adopt`, once, because adoption is paid once per repo and not per task (other option: count the adoption's cost and time in every run; affects AC-291.6).
- **A4** Only the main session's model is the same. The subagents of `full` keep the models the foundry gives them, because that is the foundry as today, and the report shows them (other option: all agents on the main model; affects AC-291.5, AC-291.8).
- **A5** `plain` keeps the sample's application code, tests, `devbox.json` and CI, although the foundry's template wrote them, and loses only the Claude Code files (other option: strip every template file; affects AC-291.4).
- **A6** `light` keeps the foundry's hooks and gets a `CLAUDE.md` without the parts about agents and slash commands, because instructions to use missing commands would handicap it (other option: `CLAUDE.md` unchanged; affects AC-291.4).
- **A7** Claude Code's own built-in tools and subagents stay available in `plain` and `light`, because they are part of plain Claude Code (other option: no subagents at all; affects AC-291.4).
- **A8** Runs use the Claude login the benchmark uses today, with no new API key (other option: a separate key, billed per use; affects AC-291.4).
- ~~**A9** Limits per run are the same in every setup: 30 minutes for `quick-task`, 240 for `build` (its two steps together) and for `existing-change`, and USD 15.~~ Revised 2026-12-29: `quick-task` is gone, see A14.
- **A10** "Clearly better" means 5 more passed runs of 9, a gap that chance alone gives in about 1 of 20 comparisons (other option: 4 more, which chance gives more often; affects AC-291.9).
- **A11** "At least as well" compares the passed runs as counted and says nothing about equality; the `no clear difference` line stands next to it (other option: never name a setup without a clear difference; affects AC-291.9).
- **A12** The `full` runs are kept out of the gate too, because they run on another main model than the release benchmarks. This is an exception to the records that AC-281.2, AC-281.6 and AC-286.7 read, stated only here (other option: let clean `full` runs count as graded runs; affects AC-291.10).
- **A13** A failed run still gets its transcript review (spec 287) in the private store, within the weekly limit of 20, but the retro's cause counts leave it out (other option: no review; affects AC-291.10).
- **A14** Every run of every task may take 240 minutes (planning and building together) and USD 15, in every setup (other option: the limits each foundry command has today; affects AC-291.6, AC-291.7).
- **A15** The harder task is `due-dates`, because it needs a change to stored data, a difference between "missing" and "removed", and rules that act together, which a quick solution easily gets wrong (other option: paging with a cursor on `GET /todos`; affects AC-291.1, AC-291.3).
- **A16** The reference check of all three tasks must pass each time the command starts, because it costs no tokens and a broken task would waste nine paid runs (other option: check once by hand before the first comparison; affects AC-291.2).
- **A17** `--max-cost` can lower the USD 120 limit but not raise it, because the maintainer set it as the most the comparison may cost; the run in progress when it is reached still finishes (other option: allow a higher value on the command line; affects AC-291.2).
- **A18** `full` starts all three tasks from an approved spec with the plan and build commands, so that one path is measured (other option: the fix command for the smaller changes; affects AC-291.3).

## Notes for the architect

- A price lookup by prefix gives `claude-opus-5-6` the price of `claude-opus-5` today, so an exact entry has to be added before the first comparison.
- `cplat headless` refuses a repo without `.claude/settings.json`, and Claude Code's `--bare` mode needs an API key and drops more than the personal settings, so `plain` needs another way to start.
- Closed PRs stay readable after a sample reset, so earlier runs' solutions can be found from inside a session, also in the private copy.
- The two private sample repos have to be created before the first comparison. The copy of `todo-api` needs its git history, so that the pinned commit is the same, but none of its PRs.
- `due-dates` changes one rule of the sample's own spec 002: a `PATCH` body with neither `title` nor `done` is refused today (its AC-002.10). The statement should say that this change is wanted, so that `full` does not stop on the conflict.

## Open questions

- ~~May the comparison use a new private copy of `todo-api` at the same pinned commit instead of the public repo? In the public one the PRs of all runs stay visible after the reset, and PRs of earlier benchmark runs already show solutions.~~ Answered 2026-12-29: yes, a private copy; the public repo is never used (AC-291.1, AC-291.2, AC-291.5, AC-291.6).
- ~~What may the whole comparison cost at most?~~ Answered 2026-12-29: USD 120, estimated at list prices (AC-291.2).

## Changelog

- 2026-12-29 created
- 2026-12-29 priority P1 proposed: P1: normal bug or feature
- 2026-12-29 open questions answered (private copy of `todo-api`, USD 120 for the whole comparison); the harder task `due-dates` replaces `quick-task`, the reference check must pass before a comparison starts: AC-291.1, .2, .3, .5, .6 changed, A1 and A9 revised, A14 to A18 added
