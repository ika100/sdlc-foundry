---
spec_id: 237-the-coordinator-diagnoses-in-a-subagent
title: The coordinator diagnoses in a subagent and releases a system in one call
status: done
priority: P1
shape: platform
tracks: [1264]
---

# 237 — The coordinator diagnoses in a subagent and releases a system in one call

## Problem

In journeys the interactive session that types the sentences (the coordinator) uses more tokens than all repo sessions and subagents together, and each of its calls costs more than the one before. In journey 36 it used 24.6 of 43.2 M tokens (57 %) and USD 9.28 of 19.99. Its largest session made 242 calls, and its context grew from 52.6 k to 169.7 k tokens. The release step alone took 149 calls and 16.5 M context tokens at 110 to 140 k per call. Most of that went into diagnosing a false `RED:` (#1242) inside the coordinator's own context. The two components were released by parallel per-repo calls, and five of them had to be repeated because they ran in the other repo's clone (gates, `pr wait` and three `release wait`; see also spec 170). The approved lean launcher cuts the starting context, but it neither stops the growth nor saves the per-repo round trips. This spec moves diagnosis into a fresh, cheaper context and makes a system release one call to start and one to wait (#1264).

## Stories

As a person driving a journey, I want a failed `cplat` step diagnosed in a fresh Sonnet context that hands back a short verdict and fix, so that my session's context and cost stop growing with every investigation and I still make the decision.

As a person releasing a system, I want one command in the gitops repo that releases every component with unreleased changes and reports once, so that I neither relay each repo's steps nor have them run in the wrong clone.

As the platform maintainer, I want the new prompt rule registered, inside the prompt-size baseline and proven by the benchmark, and the saving measured in the next journey, so that the change stays only if it moves the number.

**Repos:** sdlc-foundry (the platform: `cplat`, the command prompts and the system plugin; the behaviour reaches every component and gitops-app repo).

## Acceptance criteria

Diagnosis in a subagent.

- **AC-237.1** Given a command prompt of the list in A1 that runs a `cplat` command, when that command prints `RED:`, `NO RUN:` or `ESCALATED:`, or ends with an exit code or output the prompt does not describe (a traceback, an unknown exit code), then the coordinator starts exactly one diagnosis subagent on Sonnet with a fresh context. The brief holds the command line, the command's output as printed and the repo path, and nothing else from the coordinator's context. Before that subagent replies, the coordinator opens no log and runs no command of its own to investigate. `TIMEOUT:`, `WAIT:` and a `REFUSED:` that names its next step start no subagent, because the prompt already says what follows them.
- **AC-237.2** Given a diagnosis subagent, when it replies, then the reply has at most 15 lines. It holds one `verdict:` line (`real failure`, `false alarm` or `environment`), one `fix:` line naming the step or the change, and the evidence (log path and lines) it read. The subagent changes nothing: it does not edit, commit, push, tag, merge, rerun a job or file an issue. The coordinator keeps the decision and acts on the verdict under the prompt's existing rules. A `false alarm` verdict never lets the coordinator pass a gate, tag or merge that `cplat` refused, because only the person may overrule a refused gate (spec 048).
- **AC-237.3** Given the change to the command prompts, when `cplat platform rules check` and `cplat platform pr-check` run, then every new or changed rule sentence has a register entry with its class, source #1264 and a reason clause of at least 3 words. The prompts stay within the recorded `baseline.prompt_bytes`, or the baseline is raised only through `cplat platform rules rebaseline` with both benchmarks (`quick-task`, `build`) passing the eval gate (spec 168, spec 151). Tests check that each prompt of A1 points to the diagnosis subagent, never its wording.

A system release in one call.

- **AC-237.4** Given a gitops-app repo whose system lists components, when `cplat system release` runs, then it prints one line per component, either `release <component>: <previous> -> <next version> on <commit>` or `skip <component>: <reason>` (nothing new since the last tag, or the reason the release target refused it). It then starts one detached process, the release driver, and prints `driver: pid <pid>, log <path>` and `next: cplat system release wait`. If no component has unreleased changes, it starts nothing and exits 0 with `nothing to release`. In a repo of another shape it exits 1 with one line naming `/component:release` and changes nothing. If a release driver of the same system is still alive, it starts no second one and prints the existing `driver:` line again.
- **AC-237.5** Given a running release driver, when it releases a component, then it runs the steps of `/component:release` in that component's own clone, in order: target, gates on the target commit, `release wait --commit`, tag on the target commit, `release wait --tag`, follow-up PR with the CHANGELOG entry and the next development version merged after green CI, and linked issues. The refusals stay the same: no tag without a `GREEN:` wait, nothing tagged but the target commit, and no follow-up PR merged before the tag. If the gates do not show a passed CI run on the commit (exit 1), that component stops before the tag with `gates need agents: run /component:release in <repo>`. A stop of one component never stops the others, and no step of one component runs in another component's clone.
- **AC-237.6** Given a system release driver, when `cplat system release wait [--timeout T]` (default 540) runs, then it ends no later than T plus 10 seconds after it started, with exactly one result. Exit 0: `DONE:` and one report: a table with each component's version, tagged commit, tag image job, follow-up PR and issues closed, or `skipped` with its reason. Exit 1: `STOPPED:` and the same table, where each stopped component names its step, the `cplat` lines of that step and the log path, while the components that finished are listed as released. Exit 2: `TIMEOUT:` with the component and step running and the time since the driver's last step. `WAIT:` (exit 0) means the driver made progress during the call and the same wait should run again. With no recorded driver, the wait exits 1 at once with one line naming `cplat system release`.
- **AC-237.7** Given fakes of `gh`, of the component clones and of the CI runs, with no network or cluster, when the release driver runs simulated releases, then the steps each component takes equal, in order, the steps of AC-237.5. The scenarios are: two components to `DONE:`; one component `RED:` at `release wait --commit` while the other is tagged and its follow-up merged; one component with nothing new (skip); gates exit 1 (stop before the tag); a tag image job `RED:` (stop before the follow-up); and a commit of one component never looked up in the other's repo. The suite runs in under 60 seconds.

The measure.

- **AC-237.8** Given the first journey measured after this change is released (`cplat platform runs journey measure`) with the same sentences as journey 36, when its coordinator sessions are read, then together they used at most 18.4 M tokens (journey 36: 24.6 M, 25 % less). In its release step the coordinator ran `cplat system release` once and no per-component `cplat component release` command, and it ran the wait again only after `WAIT:` or `TIMEOUT:`. The result is recorded in the journey's performance rows. If the token target fails, the diagnosis rule of AC-237.1 is retired through the register in the next release.

## Non-goals

- Moving the coordinator session itself to Sonnet (not approved by the maintainer).
- Changing the model of the architect, which stays on Opus, or of any other existing agent.
- The lean tool set and launcher for the journey session: an approved harness change, outside this spec.
- Letting the diagnosis subagent fix, rerun, tag, merge or overrule a gate.
- Running the quality, test and security agent gates inside the system release: a component without a passed CI run on its commit is released with `/component:release`.
- Changing what `/component:release` does for a single component, the release checks of specs 138, 143 and 232, the promote steps or the prod gate.
- Promoting the released versions to staging or prod.
- Fixing the false `RED:` of #1242 itself (its own issue).

## Assumptions

- **A1** The diagnosis rule goes into the prompts the coordinator runs `cplat` verdicts from: `/component:release`, `/component:ship`, `/system:ship`, `/system:release` and `/instance:promote` (other option: every command prompt; affects AC-237.1, AC-237.3).
- **A2** A diagnosis is triggered by `RED:`, `NO RUN:`, `ESCALATED:` or output the prompt does not describe. `TIMEOUT:`, `WAIT:` and a `REFUSED:` with a named next step are handled as today (other option: every non-zero exit; affects AC-237.1).
- **A3** The reply is at most 15 lines with a `verdict:` of `real failure`, `false alarm` or `environment` and one `fix:` line (other option: free text within 15 lines; affects AC-237.2).
- **A4** The subagent is read-only and the coordinator decides; a `false alarm` verdict never overrules a refused gate without the person (other option: let the subagent rerun a failed CI job once; affects AC-237.2).
- **A5** The system release is a new verb `cplat system release` with a detached driver and `cplat system release wait`, as `cplat system ship drive` and `wait` do in spec 216, because a release with its waits outlasts the 10-minute tool limit; `/system:release` in the system plugin relays these two (other option: `cplat component release --all`; affects AC-237.4, AC-237.6).
- **A6** Components are released in parallel, each in its own clone, the clones the system ship uses (other option: one after another; affects AC-237.5, AC-237.7).
- **A7** "Unreleased changes" means the release target finds commits since the component's last tag; a component whose target refuses is skipped with the target's reason and next step (other option: stop the whole release; affects AC-237.4).
- **A8** The system release reuses the CI run as the gates (`release gates` exit 0) and stops a component whose gates need the agent gates, because the driver starts no model session (other option: the driver starts a headless session for the agent gates; affects AC-237.5).
- **A9** The driver writes the follow-up CHANGELOG entry from the commit subjects between the previous tag and the new one, grouped `fix` → Fixed, `feat` → Added, others → Changed, as in AC-193.6 and A9 of spec 193 (other option: a release agent writes it per component; affects AC-237.5).
- **A10** Running `/system:release` is the person's go-ahead for every listed component; no confirmation is asked per tag, since tag pushes are pre-approved for releases (other option: one confirmation after the list of AC-237.4; affects AC-237.4).
- **A11** The measure is read from the first journey after release with journey 36's sentences. A missed token target retires the diagnosis rule, as spec 216 did with its switch (other option: average two journeys; affects AC-237.8).
- **A12** A new rule in an agent or command prompt needs a register entry with a reason and must stay within the prompt-size baseline or pass the benchmark for a rebaseline (spec 168, `docs/rules/README.md`) (affects AC-237.3) (decided in triage, 2026-12-06).

## Notes for the architect

- The release driver can reuse the detach, alive and wait seams of the system ship driver (spec 216) and the component ship (spec 200).
- An ADR may be needed for "the coordinator diagnoses in a subagent", next to ADR-082 (who decides on a `TIMEOUT:`).
- `/platform:next` in a gitops-app repo (AC-193.7) could offer `/system:release` as its Release step; a follow-up if the report shows it is wanted.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-06 created
- 2026-12-06 priority P1 given by you
- 2026-12-06 approved
- 2026-12-07 building
- 2026-12-07 done
