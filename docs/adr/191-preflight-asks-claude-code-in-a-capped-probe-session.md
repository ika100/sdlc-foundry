# ADR-191: Preflight asks claude code in a capped probe session

**Status:** Proposed (2027-01-01)
**Extends:** [ADR-076](076-an-unattended-run-gets-its-permissions-per-session-from-a-checked-run-allowlist.md) (the preflight checks what the run's sessions need); spec 207, spec 297

## Context

The preflight of an unattended run predicts Claude Code's permission decisions from the settings files (spec 207). In
week 52 the prediction passed and Claude Code still refused coder and tester subagents the shell partway through a
unit: 9 stops in 4 findings, each after session time was spent. The refusals came from decisions cplat cannot
reproduce: the agent's own worktree, a worktree whose settings differ, a rule form Claude Code reads differently, the
guard on paths outside the working folders. Only Claude Code knows what it will allow, in the place the agent works.

Asking it costs a model session. A session per run would add cost to every dispatcher unit, and a person pays for it
with money, not only with time.

## Decision

1. **The preflight asks Claude Code itself.** After every static check passed, one non-interactive probe session,
   started with the run's own permission flags, settings, plugin folders and extra folders, starts each shell-using
   role agent from its winning definition in a real agent worktree. Each agent runs the exact command text its role
   sends. A command that reaches the shell is allowed. A refusal stops the run before its first session, with the
   agent, the command, the worktree, Claude Code's own words and one fix named.
2. **The probe is capped and rare.** One probe session ends within 300 seconds and USD 0.30 of model usage, outside the
   run's budget and invocations. At most one probe session starts per repo in 60 minutes. Its answer is reused while
   its inputs (commit, settings files, winning definitions, run flags) are unchanged; with changed inputs inside the 60
   minutes, the run goes on with the static checks only.
3. **The probe leaves no trace.** Worktrees, branches and settings files the probe creates are removed in a `finally`,
   also on a timeout or an interrupt, and the preflight verifies the repo is as before.
4. **The static checks stay first.** They cost nothing and name the rule directly. The probe catches what they cannot
   predict, and its category (`subagent-probe`) keeps its findings apart, so the retro can count how often the static
   check misses and how often the probe misses (`probe_missed`).

## Consequences

- A refusal Claude Code makes at run time is found at second 0 of the run for at most USD 0.30, instead of after a
  half-done unit.
- A probe that passed is evidence the retro can hold against a later environment stop: such a stop names a probe gap.
- Every covered run in a new hour pays one probe. The cap is the user's spending decision (spec 297, A8); raising it
  is a spec change.
- The probe depends on Claude Code's stream output naming subagent tool calls and their results. A change there breaks
  the probe loudly (a failed preflight), not silently.
- A later change that adds a role or a command a role sends must add it to the probe's role list too.

## Not included

- A probe for the repo clones a system ship starts later, for one-session runs, or for interactive sessions.
- Proving that the commands succeed: the probe proves only that Claude Code lets each agent run them.
