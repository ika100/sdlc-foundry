---
spec_id: 297-probe-subagent-commands-before-an
title: Probe subagent commands before an unattended unit
status: done
priority: P1
shape: platform
tracks: [1811]
docs: needed
---

# 297 — Probe subagent commands before an unattended unit

## Problem

Before an unattended `/component:build`, `/component:ship` or `/system:ship` starts its first session, the preflight checks whether the coder's commands are allowed by the permission rules and whether every shell-using agent's definition grants the shell (spec 207, AC-207.2 and AC-207.3). It works out these answers itself from the settings files. Claude Code decides at run time, and in week 52 its decision differed: coder and tester subagents were refused the shell partway through a unit, so they could not run tests or commit. That caused 9 stops in 4 findings (retro 2026-W52, proposal 3), each after the preflight had passed. Each stop cost session time and tokens, and a person had to change permissions and run again. The gaps: the static check matches only the coder's commands against rules it reads itself. It cannot see refusals that come from Claude Code's own decision in the agent's worktree (the folder the agent works in, a worktree whose settings differ, a rule form it reads differently, the guard on paths outside the working folders). A check that really asks Claude Code, in the place where each agent will work, finds these before any session time is spent.

## Stories

As someone shipping unattended, I want the run to try each subagent's commands for real in the worktree where that subagent will work, before the first session starts, and to stop with the agent, the command and Claude Code's refusal named, so that I fix the permissions once instead of finding a half-done unit later.

As the person reading the weekly retro, I want an environment stop that happens after a passed probe to say so, so that I can see whether the probe misses refusals.

**Repos:** sdlc-foundry (the platform: `cplat headless` and its preflight; the behaviour reaches every repo that runs an unattended build or ship).

## Acceptance criteria

These build on the preflight of spec 131 (AC-131.8 to AC-131.12) and spec 207 (AC-207.2 to AC-207.8). The probe works in agent worktrees like those that unit-mode batches use (AC-159.1, AC-159.7).

- **AC-297.1** Given a covered run (AC-131.8) that starts role agents, when the preflight works out what to probe, then each shell-using agent the run starts (AC-207.3) gets its role's commands. The coder gets AC-207.2's list. The tester gets `git add <file>`, `git commit -s -m "<subject>"` and `devbox run <script>` for each devbox script the plan names (`devbox run test` when the plan names none). The reviewer, security and quality agents get `git diff <base>...HEAD` and `git log --oneline <base>..HEAD`. The list shows in the run log under `preflight`, one line `probe: <role>: <command>; <command>…` per agent.
- **AC-297.2** Given a run whose checks up to and including AC-207.6 passed, when the preflight runs, then it starts one probe session. That session gets the same permission flags, allowlist, refused rules, plugin folders and extra working folders as the run's own sessions. In it, each agent of AC-297.1 is started from its winning definition, in its own agent worktree at the place Claude Code creates agent worktrees (AC-207.4), and tries each of its commands. If every command is allowed, the preflight prints `preflight: probe passed (<n> agents, <m> commands)` and goes on.
- **AC-297.3** Given a probe in which Claude Code refuses a command (a deny or ask rule, no allow rule in a non-interactive session, the worktree or working-folder guard, or an agent that cannot be started), when the probe ends, then the preflight fails with category `subagent-probe`. The detail names the role, the command, the worktree it was tried in, the last line of Claude Code's refusal, and one fix (the rule to add or remove and its settings file, or the folder to pass with `--add-dir`). When several commands are refused, the detail names the first and ends `(+<k> more refused; see the run log)`, and the run log lists every refusal.
- **AC-297.4** Given a probe that passed or failed, when the preflight goes on or stops, then the repo is exactly as before. Its worktree list, branches, refs, working tree, index and stash are unchanged. Nothing was committed to any branch or pushed, and no settings file and no trust record was created or changed (AC-131.9). This holds also when the probe times out or is interrupted.
- **AC-297.5** Given a probe session, then it ends within 300 seconds and spends at most USD 0.30. One that has not finished by then is stopped, and the preflight fails with category `subagent-probe`, detail `the probe did not finish within 300 s (or USD 0.30): run again after 60 min; if it repeats, run the command attended`. A probe that fails for want of a network fails as AC-207.6 does, with `could not reach the model API`. The probe's cost and tokens are recorded in the run log under `preflight`. They are not counted as invocations or in the run's budget, so a failed preflight still shows 0 invocations and $0 (AC-131.12).
- **AC-297.6** Given a probe that passed for the same repo within the last 60 minutes, with the same commit, the same settings files on every layer, the same winning agent definitions and the same run flags, when the preflight runs again (another dispatcher unit, a resumed run), then it does not probe again. It prints `preflight: probe passed <m> min ago; not repeated`. At most one probe session starts per repo in any 60 minutes; one that could not reach the model API does not count. Within that time, a failed probe with unchanged inputs fails the preflight again with the same category and detail, without a new session. If any input changed since the last probe, passed or failed, the preflight goes on without a probe and prints `preflight: probe skipped: last probe <m> min ago, inputs changed`; such a run does not count as one whose probe passed (AC-297.8).
- **AC-297.7** Given a probe failure, then the outcome is the one AC-207.8 gives the other categories. No session starts. The run exits 1 with `preflight failed: subagent-probe: <cause>: <fix>`. It is recorded as escalated with cause `environment` and reason `preflight failed: subagent-probe`, and a dispatcher unit's result carries cause `environment`. The probe runs after AC-207.6, the last of the existing checks, so only a run whose other checks all passed starts a probe session.
- **AC-297.8** Given a run whose probe passed, when the run later escalates with cause `environment` because a subagent was refused a command, then its escalation record carries `probe: passed` with the probe's time. `cplat platform runs report` then prints `environment stops after a passed probe: <n>` for the report window (`--json`: key `probe_missed`, an integer).

## Non-goals

- Changing the static checks of AC-207.2 and AC-207.3. They stay as they are and run first, because they cost nothing and name the rule directly.
- One-session runs (spec 292), which start no role agents and skip the agent preflight. The deployment agent and the agents of `/component:spec` or `/component:plan` sessions are also out.
- Probing the repo clones a system ship starts later (`check_repo`). As in spec 207, they get the static checks only.
- Permissions that change or credentials that expire during a run. The probe checks once, at the start.
- Running the probe from `cplat platform doctor` or from interactive sessions.
- Proving that the commands succeed, for example that the tests pass. The probe proves only that Claude Code lets each agent run them.

## Assumptions

- **A1** The probe extends spec 207 rather than replacing it. AC-207.2 and AC-207.3 stay active, and no criterion of theirs is superseded (other option: replace AC-207.2 by the probe; affects AC-297.1, AC-297.7).
- **A2** The commands per role are those of AC-297.1: the coder's from AC-207.2, the tester's git and devbox commands, and two read-only git commands for reviewer, security and quality (other option: read each role's commands from its agent definition, which names none today; affects AC-297.1).
- **A3** A new category `subagent-probe` keeps a refusal Claude Code made apart from one the static check `subagent-tools` predicted, so the retro can count them separately (other option: reuse `subagent-tools`; affects AC-297.3, AC-297.5, AC-297.7).
- **A4** The probe is one session per run, for `/component:build`, `/component:ship` and the start folder of `/system:ship`, cached for 60 minutes on its inputs. Dispatcher units of one repo usually share one probe (other option: one probe per unit with no cache; affects AC-297.2, AC-297.6).
- **A5** The probe's limits are 300 seconds and USD 0.30. A probe that times out fails rather than passes, because a run that would stall later is the cost being avoided (other option: let a timed-out probe pass with a warning; affects AC-297.5).
- **A6** The probe runs after the model calls of AC-207.6, so it never starts on a model the account cannot use (other option: before AC-207.5; affects AC-297.7).
- **A7** One failure line names the first refusal and counts the rest, so AC-131.11's one-line format holds; the run log lists every refusal (other option: one line per refusal; affects AC-297.3).
- **A8** The probe may spend up to USD 0.30 of model usage per run, outside the run's budget and at most once per 60 minutes per repo (affects AC-297.5, AC-297.6) (decided by the user 2026-12-31).
- **A9** When the limit of A8 blocks a new probe and the inputs changed, the run goes on with the static checks only, because waiting up to 60 minutes would hold up every fix and every dispatcher unit on a new commit (other options: stop the run until the 60 minutes are over, or allow a new probe on changed inputs, which needs a wider spending limit from the user; affects AC-297.6).
- Decided by the user (2027-01-01, stop of spec-297.1): AC-297.2 test line 116 compares probe[--allowedTools:] with the run session argv tail, but the run appends --session-id <sid> after --disallowedTools (test_headless_131.py:77 requires that order) and the probe has its own id: amend the test to compare up to --disallowedTools values? Answer: "The user approved: compare the two command lines without the session id; everything else in the test stays."
- Decided by the user (2027-01-01, stop of spec-297.1): AC-297.8 tests (lines 121-149) use behave say-approval with --max-runs 1, which ends "stopped after 1 runs" = outcome failed, no escalation, so rec["escalation"] is missing; and two runs in one test get random run ids with a frozen clock, so stored(store)[-1] picks either run. Amend the tests to end in a real refusal escalation (e.g. the spec-285 refused file) and to pick the run by id? Answer: "The user approved: the three AC-297.8 tests end in a real refusal escalation and pick the run by its id; what they check stays the same."

## Notes for the architect

- The probe must ask Claude Code itself, in a non-interactive session started with the run's own flags. A command that reaches the shell counts as allowed. The probe may stop such a command before it does anything (for example, so that `devbox run test` does not run the whole suite), as long as Claude Code's permission decision has already been made on the exact command text the role would send.
- Read the 4 week-52 findings (issue #1811, proposal 3; escalation reasons 1, 14, 18 and 20) before building. Check that each refusal is one a probe of AC-297.2 would have hit, and if one is not (for example, a command the role list misses), add it to AC-297.1's list in an amendment.
- Spec 207's non-goal put Claude Code's worktree guard out of scope as a matter for the coder's instructions. The probe catches what the guard does to the commands of AC-297.1 as written, not every command form a coder might invent.

## Open questions

None.

## Changelog

- 2026-12-31 created
- 2026-12-31 priority P1 proposed: P1: normal bug or feature
- 2026-12-31 open question answered by the user (yes): the probe may spend up to USD 0.30 per run, outside the run's budget, at most once per 60 minutes per repo; AC-297.5 and AC-297.6 state the limit, A8 and A9 added
- 2026-12-31 approved
- 2027-01-01 building
- 2027-01-01 answer to the stop of spec-297.1 approved by the user: "The user approved: compare the two command lines without the session id; everything else in the test stays."
- 2027-01-01 answer to the stop of spec-297.1 approved by the user: "The user approved: the three AC-297.8 tests end in a real refusal escalation and pick the run by its id; what they check stays the same."
- 2027-01-01 done
- 2027-01-01 correction C1 approved by the user: tests/cplat/test_297_session.py (sha256 56c358acb07a1a362a73b00f6c521f467bd21543bb586a61bbbf3bd50998a277)
