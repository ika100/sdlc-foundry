---
spec_id: 299-retire-the-explore-commands
title: Retire the explore commands
status: done
priority: P2
shape: platform
docs: needed
---

# 299 — Retire the explore commands

## Problem

`/component:explore` and `/system:explore` (spec 188) were built to reduce rework: decisions made in conversation should lead to fewer revised assumptions and amendments. The weekly retro of 2026-W52 (issue #1811) shows no such benefit, and the kill rule of AC-188.8 is met: 17 explored specs have a mean of 0.12 revised assumptions against 0.10 for the 87 others, and 6.18 amendments against 2.40. Explored topics may simply have been harder, but nothing shows that exploring helped. The commands also cost room: the agent prompts stand at 428,015 of 428,035 allowed bytes, so other prompt changes no longer fit. On 2026-12-31 the user decided to retire both commands as tombstones.

## Stories

- As someone who still types an explore command, I want one line that names the command to use now, so that I am not left with an unknown command.
- As the platform owner, I want issues that are too open to spec to stay open and untouched in triage without the explore commands, so that nothing is closed or decided by accident.
- As a maintainer of the platform, I want the explore prompts, helpers and measurements gone, so that the prompts have room for changes with a proven benefit.

**Repos:** sdlc-foundry.

## Acceptance criteria

- **AC-299.1** Given `/component:explore` or `/system:explore` with any or no argument, when a person runs it, then it runs no script, agent or file change, and answers with exactly one line that says the command is retired and names `/component:spec <description>` (from `/system:explore`: `/system:spec <description>`); the model cannot start either command by itself. (replaces AC-188.1)
- **AC-299.2** Given the marketplace, when it is read, then the only tombstone commands in any plugin are `/component:explore` and `/system:explore`; it still has no `app` and no `gitops` plugin and no folders for them, and `shared` and `svc` stay installable with their agents, hooks, launcher and skills, and have no commands. (replaces AC-274.1)
- **AC-299.3** Given a request too ambiguous to build, when `/component:spec` or `/system:spec` asks about it, then it is a normal open question: the suggested answer is the most likely reading of the request, marked "(Recommended)", with one or two other readings as alternatives; the draft spec is kept, and no option, prompt or suggested answer names an explore command, `explore first` or a `DECIDED:` block. (replaces AC-188.9)
- **AC-299.4** Given an issue that `/issue:triage` classifies as `needs-exploring`, when the overview, the confirmation and the result are shown, then they say that it is too open to spec and stays open, its next step is `nothing`, and no explore command is named or offered; after `act` its labels, comments and open state are the same as before, and the next `batch` lists it again. (replaces AC-188.10)
- **AC-299.5** Given a caller of a removed part of the command line, when it runs `cplat explore` with any arguments, then it exits 2, does nothing and prints one line to stderr that says it is retired and names `cplat spec related "<topic>"`; and `cplat spec new --explored`, `cplat spec discard` and `cplat platform runs benchmark explore-stop` exit 2 with the normal usage error and create, remove or start nothing. `cplat spec related "<topic>"` gives the same result as before. (replaces AC-188.2)
- **AC-299.6** Given existing specs with `explored: true`, when this change is merged, then those lines are unchanged and `cplat spec check` accepts them as before, `cplat spec list --json` no longer has an `explored` field, and the weekly `/platform:retro` report has no Explore section and no explore kill rule. (replaces AC-188.8)
- **AC-299.7** Given a spec with a "Notes for the architect" section or an assumption ending `(decided in explore)`, when `cplat spec check` runs, then it accepts both, does not count the notes as criteria, and a changed note leaves the criteria hash as it was; and when the architect departs from a note, then the design names the note and the reason. (guard)
- **AC-299.8** Given the change, when `cplat platform rules check` and the docs check run, then both pass; the measured prompt size is at least 6,000 bytes lower than without the change, and the recorded limit is not raised; no reader page, diagram or command list presents an explore command as usable; ADR-107 says that it is retired, with the figures of the Problem section; and a `breaking` changelog fragment names both commands and every removed `cplat` command and flag of AC-299.5, each with what to use instead or "no replacement". (replaces AC-188.12)

## Non-goals

- A replacement for exploring: no new command, mode or question style. A person can still talk a topic through in the normal chat and then run the spec command.
- A new triage class, label or automatic reminder for issues that are too open.
- Rewriting finished specs, released changelog sections, old retro reports or old benchmark records that mention explore.
- Removing the tombstones themselves; that belongs to the next major version after the one that ships them (ADR-054).
- Finding out why explored specs had more amendments.

## Assumptions

- **A1** The triage class keeps its name `needs-exploring` and its rule (no label, no comment, stays in the queue); only the pointer to a command goes, so AC-196.1 stays true (other option: rename it to `too-open`, which changes AC-196.1 and more tests; affects AC-299.4).
- **A2** An ambiguous request gets a normal open question with the most likely reading as the suggested answer (other option: stop and ask for a clearer request before a spec exists; affects AC-299.3).
- **A3** A `DECIDED:` block loses its special meaning; text in that form is read like any other part of the request, and conflicts with other specs still become open questions (other option: keep the block for hand-written decisions, about 1 KB of prompt text; affects AC-299.3).
- **A4** The `explored: true` lines stay in the 18 specs that carry them as history, but nothing sets or reads the mark any more; `cplat spec list --json` is an internal output (AC-263.2), so its field may go (other option: delete the lines too; affects AC-299.6).
- **A5** `cplat explore` leaves a one-line pointer like a tombstone, because a near replacement exists; `--explored`, `cplat spec discard` and the `explore-stop` benchmark served only explore and go without a pointer (other option: keep `cplat spec discard` as a general command; affects AC-299.5).
- **A6** The retro section goes completely, and the final figures are kept in ADR-107 (other option: keep the comparison without the kill rule; affects AC-299.6, AC-299.8).
- **A7** This is a breaking change, as for the tombstones of 5.0 and the removals of 6.0: the fragment is `breaking`, `component` and `system` get a new major version, and **the next platform release becomes 7.0.0**. The tombstones stay for that major and go in the one after (other option: a `changed` fragment and minor versions, so that the next release stays 6.x and only the later removal of the tombstones is breaking; affects AC-299.8).
- **A8** All criteria of spec 188 are superseded: .1, .3, .4 and .11 by AC-299.1; .2 by AC-299.5; .5 by AC-299.7, which keeps its part about notes; .6 and .9 by AC-299.3; .7 and .8 by AC-299.6; .10 by AC-299.4; .12 by AC-299.8. AC-274.1 is superseded by AC-299.2, which keeps the rest of it. No criterion of spec 176, 177 or 196 changes (affects all criteria).
- **A9** Approving this spec approves deleting the frozen tests that test only the retired parts, and changing the expectations of the others where they name explore (specs 114, 176, 188, 274, 284). Tests that also cover kept behaviour, such as the notes for the architect, keep those checks; the pull request lists every changed frozen test (other option: ask per test during the build; affects all criteria).
- Decided by the user (2027-01-01, stop of spec-299.1): Keep A1 (class name needs-exploring in act --json/overview) and loosen the blanket "explor" not in assertions in test_299_triage.py to check only that no explore command is named, or keep the rename to too-open and amend A1/AC-196.1? Answer: "The user decided: assumption A1 stands, triage shows the class name needs-exploring. The test now forbids the word explore (the commands) instead of explor; it is recorded with test-diff --approve. The too-open display name is removed again (7ace6f94), and 265 triage and prompt tests pass. Run the verification again, update verification.md and go on to the PR and the land."
- Decided by the user (2027-01-01, stop of spec-299.1): The final summary of plugins/component/commands/spec.md and rule 3 backticks of product-manager.md were trimmed to hit the 6,000-byte target: keep the trim and justify it in the PR, or revert? Answer: "The user decided: revert these cuts. Done and committed: the final summary in plugins/component/commands/spec.md and rule 3 of product-manager.md read as on main again. cplat platform rules check passes, and the prompts stay more than 6,000 bytes below main."
- Decided by the user (2027-01-01, stop of spec-299.2): Re-plan the tasks that touch scripts/cplat/cplat.py against current main and rebuild them? Answer: "The user approved: main is merged into this branch (b3f01422); in scripts/cplat/cplat.py the events command of 282 stays and explore is gone. The 35 tests of spec 299 and the rules check pass. Run the checks again and land PR #1946."
- Decided by the user (2027-01-01, stop of spec-299.3): Send https://github.com/ika100/sdlc-foundry/pull/1946 back to the build for another land re-plan? Answer: "yes, answer to re-plan again"

## Notes for the architect

- `cplat spec related` uses the topic matching of the explore helper, and its test uses a helper of the spec 188 tests; both must survive the removal.
- An existing check demands that no plugin holds a tombstone, and another lists the working commands of each noun; both need the two new tombstones.
- The untrusted-text checks of spec 284 list the explore prompts among the prompts that receive fenced text.
- Explore also appears in the site's comparison and domain-model pages, the spec-documents page and its diagram, and the rule register.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-31 created
- 2026-12-31 priority P2 given by you
- 2026-12-31 approved
- 2026-12-31 building
- 2027-01-01 answer to the stop of spec-299.1 approved by the user: "The user decided: assumption A1 stands, triage shows the class name needs-exploring. The test now forbids the word explore (the commands) instead of explor; it is recorded with test-diff --approve. The too-open display name is removed again (7ace6f94), and 265 triage and prompt tests pass. Run the verification again, update verification.md and go on to the PR and the land."
- 2027-01-01 answer to the stop of spec-299.1 approved by the user: "The user decided: revert these cuts. Done and committed: the final summary in plugins/component/commands/spec.md and rule 3 of product-manager.md read as on main again. cplat platform rules check passes, and the prompts stay more than 6,000 bytes below main."
- 2027-01-01 done
- 2027-01-01 answer to the stop of spec-299.2 approved by the user: "The user approved: main is merged into this branch (b3f01422); in scripts/cplat/cplat.py the events command of 282 stays and explore is gone. The 35 tests of spec 299 and the rules check pass. Run the checks again and land PR #1946."
- 2027-01-01 back to building: re-plan after a land conflict (spec 266)
- 2027-01-01 answer to the stop of spec-299.3 approved by the user: "yes, answer to re-plan again"
- 2027-01-01 done
