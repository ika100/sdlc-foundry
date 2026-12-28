---
spec_id: 253-one-session-per-task-chain
title: One session per task chain
status: done
priority: P1
shape: platform
---

# 253 — One session per task chain

## Problem

An unattended ship or build runs one headless `claude -p` session per unit (spec 131), and each plan task is a unit of its own unless it shares a `batch:` with other `parallel_safe` tasks (spec 159). Every session pays a cold start and a briefing before its coder starts. When the tasks can only run one after another, nothing is gained by splitting them, and the split costs time:

- Journey 44's plan had 1 task; the build took 19 min.
- Journeys 45 and 46 had 2 dependent tasks. The second task's unit took 2.7–3.0 min, while its coder worked 0.9 min.
- In journey 46, t1's `cplat validate run` was red because the acceptance tests needed t2, which the next session built.

## Stories

As someone shipping a component unattended, I want a plan whose tasks must run in order to be built in one session, so that the run does not pay a cold start and a briefing per task.

As that person, I want a run that stopped in the middle of such a plan to go on at the first open task, so that no task is built twice.

## Acceptance criteria

- **AC-253.1** Given a committed plan of 3 or more tasks that form a chain (each topological level holds one task, so every task after the first depends on the one before it) and none is `parallel_safe`, when the units are derived (`units.prepare`, `units.reschedule`), then all the tasks are one unit `task:<id>,<id>,…` in dependency order, whatever `--parallel` says, and the supervisor starts one session for it.
- **AC-253.2** Given a committed plan of 1 or 2 tasks, when the units are derived, then they are one unit `task:<id>[,<id>]` in dependency order (plan order inside a level), also when both tasks are `parallel_safe`.
- **AC-253.3** Given a plan of 3 or more tasks with a level of 2 or more tasks or a `parallel_safe` task, when the units are derived, then they are the same as before this spec: one `task:` unit per task or `batch:` units (specs 131, 159). (guard)
- **AC-253.4** Given a `task:` unit of several tasks whose session ended with some of its tasks `done: true` in a commit and the others open, when the next session of that unit starts (in the same run, or in a new run after an escalation), then the unit keeps its id and its done tasks, `cplat component ship unit` names only the open tasks as missing, and the unit reaches its checkpoint only when every one of its tasks is done in a commit.
- **AC-253.5** Given a `task:` unit of several tasks, when its session starts, then its briefing holds the sections of a sequential task (as for `task:<id>`) and its unit row says to build the tasks in the listed order, skip a done one, and mark each done and commit it before the next; the dispatcher's build mode for a plan of 1 or 2 tasks is `single`.

## Non-goals

- Changing how a plan with independent tasks is split: those keep one unit per task or `batch:` units.
- Changing Phase 2 inside a session: one coder per task, merged and marked done as today.
- Changing budgets or the stall rule: a session that moved the feature head is progress, as for a batch.

## Assumptions

- **A1** The rule ignores `--parallel`: the dispatcher starts every `single`-mode ship with `--parallel 1`, which are exactly the plans this spec is about (other option: `--parallel 1` keeps one unit per task; affects AC-253.1, AC-253.2). For these plans this replaces AC-159.8's "same as before".
- **A2** Two independent `parallel_safe` tasks also run in one session, one after another, since a batch of two pays the worktree probe and the merges for little gain (other option: keep their batch; affects AC-253.2).
- **A3** A resumed unit keeps its id and the session skips the done tasks, as a partly done batch does (AC-159.4) (other option: split the done tasks into units of their own; affects AC-253.4).

## Open questions

None. The user approved the change on 2026-12-14.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-14 created
- 2026-12-14 priority P1 given by you
- 2026-12-14 approved
- 2026-12-14 building
- 2026-12-14 done
