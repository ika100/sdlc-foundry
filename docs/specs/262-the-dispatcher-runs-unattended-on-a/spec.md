---
spec_id: 262-the-dispatcher-runs-unattended-on-a
title: The dispatcher runs unattended without a session
status: done
priority: P1
shape: platform
explored: true
---

# 262 — The dispatcher runs unattended without a session

## Problem

An owner with one Claude subscription cannot let the dispatcher work through the backlog without a person: not on a laptop left running overnight, and not on a machine with no terminal at all. The dispatcher (spec 167) paces subscription work by usage readings (spec 210), but those readings come only from the status line of an interactive Claude Code session. Without such a session, every start in `budget.mode: plan` is held as `plan usage unknown` and nothing runs. There is also no way to check, before leaving it alone, that `cplat` has what it needs to run without a person: credentials in the environment, a writable state directory and a notification channel that reaches someone. The motivation is a wish to operate an instance of the platform by another system (the Castline vision, issue #1503, milestone M0); sdlc-foundry knows nothing about that system, and this spec covers only what `cplat` itself needs.

## Stories

- As an owner with a subscription, I want the dispatcher to pace its work from the usage its own headless runs report, so that it neither stalls nor runs into the plan's limits without an interactive session.
- As an owner, I want one check that tells me whether `cplat` can run unattended here, and what to fix, so that I do not find out from a failed night.
- As an owner, I want proof that a real unit ships from a Linux container with no terminal, so that I can trust the setup before I rely on it.

## Acceptance criteria

Words used below. A **headless run** is a model run the platform starts without a terminal (a unit's session or an agent call of the dispatcher). A **reading** is as defined in spec 210: the `five_hour` and `seven_day` used percentage (0–100), each window's reset time, and when it was taken. **Without a terminal** means standard input and output are not a terminal and no interactive Claude Code session runs on the machine. **Credentials only from the environment** means the Claude and GitHub credentials are environment variables, with no stored interactive login.

Usage readings from headless runs.

- **AC-262.1** Given mode `plan`, when a headless run's output contains a rate-limit event with `five_hour` and `seven_day` windows, each with a utilization between 0 and 1 and a reset time, then a reading is recorded with each window's utilization × 100 as its used percentage, its reset time and the time of the event, and the next `plan` uses it. An event with only one window updates that window and leaves the other window's last reading in place. A test feeds fixture run output, with no subscription and no network.
- **AC-262.2** Given mode `plan`, when `cplat dispatch plan` or `status` runs, then the plan usage line and the JSON name the source in use: a reading from a headless run, a reading from the status line, the estimate, or a usage-limit message. Given readings from both origins, the newest one is used. Given a newest reading older than 30 minutes, the estimate applies as in AC-210.7; given a usage-limit message, starts are held as in AC-210.8. The existing JSON keys and `source` values of AC-210.2 keep their meaning.
- **AC-262.3** Given a headless run whose output has no rate-limit event, or one whose fields are missing, malformed or out of range, when the run ends, then it ends and ships exactly as it would without this spec, no reading is recorded from it, and no error or warning is shown for it. (guard)

Readiness check.

- **AC-262.4** Given any machine, when the platform's doctor runs its unattended check, then it prints exactly five rows, each with `ok` or `fail` and, for a failure, one line saying how to fix it: the Claude credential in the environment, the GitHub credential, a writable state directory, a notification channel other than desktop, and a usable budget mode. It exits 0 when every row is `ok` and non-zero when any row is `fail`. It makes no model call, changes no file outside the state directory's write test, and never prints a credential's value, and it checks nothing about the machine beyond these five rows. Doctor without the unattended check prints the same rows as before this spec.
- **AC-262.5** Given the unattended check, when doctor judges the rows, then: the Claude row fails when neither `CLAUDE_CODE_OAUTH_TOKEN` nor `ANTHROPIC_API_KEY` is set; the GitHub row fails when neither `GH_TOKEN`, `GITHUB_TOKEN` nor the platform's GitHub App token gives an authenticated GitHub user or app; the state row fails when the platform's user state directory cannot be created or written; the notification row fails when no channel other than `desktop` (that is `github`, `slack` or `email`) is configured; the budget row fails when the dispatch policy is missing or invalid as AC-210.1 judges it, or names `budget.mode: plan` while `CLAUDE_CODE_OAUTH_TOKEN` is unset.

Unattended operation.

- **AC-262.6** Given a repo with a valid dispatch policy, a machine without a terminal and credentials only from the environment, when `cplat dispatch start` runs, then it runs cycles, starts a ready unit and carries it to a merged pull request without waiting for any input, and the unit's needs go to the configured non-desktop channel. Given a required credential missing, it exits 1 naming the missing variable instead of waiting for a login. An automated test runs this with model calls faked and no subscription.
- **AC-262.7** Given the release candidate of this spec, when one real unit is shipped once by the dispatcher from a Linux container without a terminal, on a subscription, with credentials only from the environment, then the result is recorded in the platform's performance record: date, Claude Code version, whether a headless reading was recorded, the pull request, duration and outcome. This run is a done-condition, not a CI job.

Starting without a reading.

- ~~**AC-262.8**~~ superseded by AC-272.11 on 2026-12-22: Given mode `plan` and no reading at all from either origin, on any machine, when a cycle runs, then at most 1 unit runs at a time, no other limit of AC-210.6 to AC-210.8 being reached, and `plan` and `status` show `plan usage unknown: 1 unit until the first reading` for that unit and `held: plan usage unknown (waiting for the first reading)` for every other ready candidate. As soon as a first reading is recorded, the next cycle paces by it as in AC-210.6. Given a reading older than 30 minutes without a calibration, starts stay held as today. This supersedes only the no-reading clause of AC-210.7; its stale-reading clause stays in force.

## Non-goals

- An event stream of dispatcher and run events (waits for a later milestone, M2).
- The public JSON outputs of the platform's commands (their own spec).
- Any web UI, server process or daemon inside sdlc-foundry; the dispatcher runs as it does today, started by whatever the owner uses.
- Checks of the machine or server itself (container, cluster, services, network): they belong to whatever system operates sdlc-foundry.
- Any dependency on, or knowledge of, the system that operates sdlc-foundry, and that system's own components (hosting, accounts, billing, provisioning).
- Teams, several owners, or API-key setups beyond what exists today (mode `cost` stays as in spec 210).
- Changes to the laptop status line sensor (spec 210, AC-210.5).
- Pacing across several machines: readings stay per machine.
- A CI job that needs a real subscription token.

## Assumptions

- **A1** This spec covers only what one owner needs for headless operation; an event stream is out of scope and waits for M2, and the public JSON outputs get their own spec (affects all criteria) (decided in explore).
- **A9** sdlc-foundry does not depend on, or know about, the system that operates it. The unattended check covers only what `cplat` itself needs to run without a person and serves a laptop running the dispatcher overnight just as well; checks of a server (container, cluster, services, network) are not part of it (affects AC-262.4, AC-262.5) (decided in explore).
- **A2** Readings from headless runs and from the status line share one store, and the newest reading of either origin is used (other option: prefer headless readings always; affects AC-262.1, AC-262.2).
- **A3** A reading from a headless run counts as fresh for 30 minutes, the same limit as a status line reading (other option: a shorter limit, since every run refreshes it; affects AC-262.2).
- **A4** The source is shown as an extra field and in the text line, without changing the existing `source` values of AC-210.2 (other option: new `source` values per origin; affects AC-262.2).
- **A5** Doctor's unattended check checks credentials by presence, and GitHub by one authenticated request; it never makes a model call, so it costs no usage (other option: one minimal model call to prove the Claude credential; affects AC-262.4, AC-262.5).
- **A6** The budget row requires `CLAUDE_CODE_OAUTH_TOKEN` for mode `plan`, because an API key has no plan limits to pace by (other option: only warn; affects AC-262.5).
- **A7** The unattended check has only `ok` and `fail` rows, no `warn`, so the exit code alone tells a script whether the machine is ready (other option: `warn` rows that exit 0; affects AC-262.4).
- **A8** The real container run is recorded once in the platform's performance record with date, Claude Code version, reading recorded, pull request, duration and outcome (other option: in this spec's verification notes; affects AC-262.7).
- Decided by the user (2026-12-21, stop of spec-262.1): red-tests 262: after 2 tester rounds the red check still reports 4 wrong failures: the guard tests (AC-262.3) test_a_stream_without_a_usable_event_ends_as_without_the_spec_ac_262_3[malformed|no-event|out-of-range] and test_an_agent_call_without_a_result_line_falls_back_to_one_json_document_ac_262_3 fail instead of passing, because they assert stream-json behaviour (added in the review round). They need to become non-guard (tagged AC-262.1 too / fail as missing behaviour) or stop asserting the stream-json call. cplat component build reviewed refuses until the red check exits 0.
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at d2260a16, 1 commits behind origin/main: fixes merged since are not in this run. Answer: "Split each of the 4 tests: the guard part (AC-262.3) asserts only what holds before this spec (the run ends and ships as before, no reading recorded, no error or warning shown) and must pass on main's code; the stream-json part (the headless call uses stream-json, falls back to one JSON document) moves into separate tests tagged AC-262.1 that fail as missing behaviour. No assertion is dropped, only moved. These are this build's own red tests, not yet frozen. Rerun the red check."

## Notes for the architect

- A headless `claude -p --output-format stream-json` run of the current Claude Code version emits a `rate_limit_event` whose `rate_limit_info.unifiedWindows` holds `five_hour` and `seven_day` with `utilization` (0–1) and `resetsAt`. The field is undocumented, so its absence must not break a run.
- The interactive status line sensor (spec 210) stays as it is for laptops; readings from both sources may share the same store.
- The exact name of doctor's unattended check (a flag or a subcommand) is the architect's choice.
- The real container run of AC-262.7 is the proof that unattended operation works without a terminal, not a server feature.
- Spec 210's note that `claude -p` exposes no rate-limit fields is outdated for the current Claude Code version.

## Open questions

- ~~"With no reading yet, at most one unit runs; its first reading unlocks normal pacing" (decided in explore) contradicts AC-210.7, which holds every start as `held: plan usage unknown (install the sensor and open an interactive session)` when there is no reading at all: which holds? (suggested: the new rule holds; a new criterion lets at most one unit run in mode `plan` while no reading exists and resumes normal pacing at its first reading, and the no-reading clause of AC-210.7 is superseded, while its stale-reading-without-calibration clause stays; alternatives: keep AC-210.7 and require a seed reading from an interactive session before unattended work, or allow the single unit only when no status line sensor is installed; affects a new criterion and AC-210.7)~~ Answered 2026-12-21: the new rule holds, on a laptop too; it supersedes only the no-reading clause of AC-210.7; AC-262.8.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-21 created
- 2026-12-21 priority P1 proposed: P1: normal bug or feature
- 2026-12-21 title changed by the user: an unattended check, not a server mode; no dependency on the system that operates sdlc-foundry (A9)
- 2026-12-21 amended: open question answered by the user (one unit without a reading, on any machine); AC-262.8 supersedes the no-reading clause of AC-210.7
- 2026-12-21 approved
- 2026-12-21 building
- 2026-12-21 answer to the stop of spec-262.1 approved by the user: "Split each of the 4 tests: the guard part (AC-262.3) asserts only what holds before this spec (the run ends and ships as before, no reading recorded, no error or warning shown) and must pass on main's code; the stream-json part (the headless call uses stream-json, falls back to one JSON document) moves into separate tests tagged AC-262.1 that fail as missing behaviour. No assertion is dropped, only moved. These are this build's own red tests, not yet frozen. Rerun the red check."
- 2026-12-21 done
- 2026-12-22 AC-262.8 superseded by AC-272.11 (spec 272): `status` shows the waiting candidates as `waits for: first reading` in its queue
