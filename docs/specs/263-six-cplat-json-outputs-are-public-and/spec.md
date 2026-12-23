---
spec_id: 263-six-cplat-json-outputs-are-public-and
title: Six cplat JSON outputs are public and stable
status: done
priority: P1
shape: platform
explored: true
---

# 263 — Six cplat JSON outputs are public and stable

## Problem

A tool that reads `cplat`'s JSON to watch or operate an instance of the platform has nothing to rely on today. Many commands print `--json`, several carry a `schema` number, but no page says which fields exist, what they mean, or which outputs may change in the next release. A consumer must read the code and can break on any release. Promising every `--json` output would freeze the CLI, so only the outputs a consumer needs become public. The motivation is a separate system that operates sdlc-foundry on a server (Castline, issue #1503); sdlc-foundry knows nothing about it, and this spec covers only the public outputs.

## Stories

- As the author of a tool that reads `cplat`'s JSON, I want one page that lists the public outputs and their fields, so that I can build on them without reading the code.
- As the author of such a tool, I want a field to disappear or change its meaning only with a higher `schema` number and a changelog entry, so that I notice a breaking change when I move to a new release.
- As a platform maintainer, I want every other `--json` output to stay free to change, and a test that stops me from silently breaking a public one, so that the promise costs little.

## Acceptance criteria

Words used below. The **six outputs** are `cplat next --json`, `cplat needs --json`, `cplat dispatch status --json`, `cplat dispatch plan --json`, `cplat dispatch report --json` and `cplat runs --json` (the run report: the list of active and recent runs). The **page** is the documentation page of the public JSON outputs. A **field** is a key of an output's document, nested keys and keys of list items included. The **check** is the test that compares the outputs with the page.

- **AC-263.1** Given the platform's documentation, when a reader opens the page, then it names exactly the six outputs and, for each, its current `schema` number and every field a consumer may rely on, each with its type, whether it may be null, and its meaning in one line.
- **AC-263.2** Given the page, when a reader looks for the rules, then it states: every other `--json` output of `cplat` is internal and may change in any release; a field may be added to a public output in any release and consumers ignore fields they do not know; removing or renaming a field, changing its type or changing its meaning raises that output's `schema` number and gets a changelog entry; a release serves one schema per output, so consumers pin a release.
- **AC-263.3** Given each of the six outputs produced from test fixtures, when the check runs, then it fails, naming the output and the field, when a field the page lists is missing or has another type than listed, or when the top-level integer `schema` differs from the number the page names; a field that may be null passes with null. Extra fields the page does not list never fail the check.
- **AC-263.4** Given a field the page of the latest release lists for an output, when the field is missing from the page or from the output now, or its listed type changed, and that output's `schema` number is not higher than in the latest release, then the check fails naming the output and the field.
- **AC-263.5** Given an output whose `schema` number on the page is higher than in the latest release, when the house-rule check of a pull request runs, then it fails unless a changelog fragment of that pull request names the output and its new number.
- **AC-263.6** Given the release that ships this spec, when each of the six outputs is produced, then it carries `"schema": 1` and every field it carried before this spec, with the same meaning, including the field naming the plan usage source that AC-262.2 adds to `dispatch plan` and `dispatch status`. (guard)

## Non-goals

- An event stream of dispatcher and run events (waits for a later milestone, M2).
- Any other `--json` output, `cplat platform runs report --json` included; more become public only when a consumer needs them, each by its own change.
- Serving older schemas: no flag, setting or compatibility layer selects an earlier `schema` number.
- A server, API or web UI inside sdlc-foundry; consumers run `cplat` themselves.
- The text output, exit codes and error messages of these commands: they stay as they are and are not part of this promise.
- A choice of schema file format (such as JSON Schema) beyond what the check needs; that is the architect's choice.
- Any dependency on, or knowledge of, the system that operates sdlc-foundry, and that system's own code.
- Headless operation of the dispatcher (spec 262).

## Assumptions

- **A1** This spec covers only the public JSON outputs; headless operation is spec 262, and an event stream is out of scope and waits for M2 (affects all criteria) (decided in explore).
- **A2** sdlc-foundry does not depend on, or know about, the system that operates it: the page and the criteria speak of consumers, and issue #1503 is not tracked by this spec, because this spec covers only one part of it (affects AC-263.1, AC-263.2) (decided in explore).
- **A3** The page documents every field to the depth a consumer reads, nested fields and list items included, not only top-level keys (other option: top-level keys only; affects AC-263.1, AC-263.3, AC-263.4).
- **A4** The breaking-change baseline is the latest release: the check compares with what that release's page listed (other option: a committed snapshot of fields per output, refreshed when the number rises; affects AC-263.4).
- **A5** A type change counts as breaking like a removal; a change of meaning cannot be detected by a test and is left to review against the rules on the page (other option: treat a type change as allowed; affects AC-263.2, AC-263.4).
- **A6** The changelog entry for a raised number is a changelog fragment of the same pull request that names the output and its new number, checked by the existing house-rule check (other option: a review-only rule without a check; affects AC-263.5).
- **A7** Every public output keeps its `schema` key at the top level as an integer, starting from today's value 1; no output's number rises with this spec (other option: start all at 2 to mark the promise; affects AC-263.3, AC-263.6).
- **A8** The page lives with the platform's other documentation and is reachable from its index; the place is the architect's choice (other option: a section in the CLI help; affects AC-263.1).

## Notes for the architect

- `cplat next`, `needs`, `dispatch status`, `dispatch plan` (its plan document already carries `schema`), `dispatch report` and `cplat runs` already print a top-level `"schema": 1`. `cplat platform runs report --json` prints no `schema` key.
- Spec 262 (approved) adds a field naming the plan usage source to `dispatch plan` and `dispatch status`; the page documents it once it exists.
- `cplat runs` was written as the run list of the local console (spec 122), which issue #1556 removes in 6.0; making it public means it stays when the console goes.

## Open questions

- ~~Which output is "the run report": `cplat runs --json` or `cplat platform runs report --json`? (suggested: `cplat runs --json`: one row per active and recent run, with phase, stage, budget, last activity, escalation and session, read from this machine's records plus the run store when one is set; it already carries `"schema": 1`, needs no run store and shows what an operator watches now, and it must then survive the console's removal in 6.0. Alternative 1: `cplat platform runs report --json`: aggregates over a window (30 days by default) of outcomes, phase durations, escalation causes, agent metrics, tokens and cost; it needs a configured private run store, carries no `schema` key today, so a new criterion adds `"schema": 1`. Alternative 2: both, making seven public outputs. Affects AC-263.1, AC-263.3, AC-263.6, and a new criterion for alternative 1 or 2.)~~ Answered 2026-12-21: the run report is `cplat runs --json`; `cplat platform runs report --json` stays internal; AC-263.1 to AC-263.6.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-21 created
- 2026-12-21 priority P1 proposed: P1: normal bug or feature
- 2026-12-21 amended: open question answered by the user (the run report is `cplat runs --json`; `cplat platform runs report --json` stays internal)
- 2026-12-21 approved
- 2026-12-21 building
- 2026-12-21 done
