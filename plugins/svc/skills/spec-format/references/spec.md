# spec.md

The **what** of one feature, in the user's language. No code, no file names, no library choices.

```markdown
---
spec_id: 007-price-alerts          # equals the folder name: <NNN>-<slug>
title: Price alerts
status: draft                      # changed only by `cplat spec approve|set-status`
priority: P1                       # P0 | P1 | P2
shape: service-python              # the repo's shape (omitted in a repo without one)
tracks: [42]                       # optional: GitHub issues this spec answers
parent: acme/shop-gitops:012-checkout   # optional: the system spec this component's spec is a slice of
environments: [dev]                # optional: promotion refuses other environments
explored: true                     # optional: set by `cplat spec new --explored`, never by hand
ux: needed                         # optional, website specs: needed | none; without it, criteria naming a visible element mean needed
docs: needed                       # optional, service specs: needed | none; without it, `cplat spec docs` decides from the criteria
roadmap: offline-mode              # optional: an item of the repo's docs/roadmap.md
---

# 007 — Price alerts

## Problem

Who has the problem, what it costs today, why now. Two to five sentences.

## Stories

As a trader, I want an alert when a watched symbol crosses my threshold, so that I can react without watching the chart.

## Acceptance criteria

- **AC-007.1** Given a rule "AAPL above 200", when a tick at 200.01 arrives, then one email is sent to the rule's owner within 60 seconds.
- **AC-007.2** Given a rule with a webhook URL, when it fires, then the URL receives a POST with `symbol`, `price` and `rule_id`.
- **AC-007.3** Given a rule that fired, when further ticks stay above the threshold, then no further alert is sent until the price has crossed back.
- **AC-007.4** Given a webhook that answers 5xx, when the alert fires, then delivery is retried 3 times with backoff and the failure is visible in the rule's history.
- ~~**AC-007.5**~~ withdrawn 2026-10-09: SMS moved to spec 009.

## Non-goals

- SMS and push notifications.
- Alerts on derived values (moving averages).

## Assumptions

- **A1** A rule fires again only after the price crossed back below its threshold (other option: once per hour; affects AC-007.3).
- ~~**A2** Alerts go by email only.~~ Revised 2026-10-09: webhooks too, AC-007.4.

## Notes for the architect

- Keep the rule history in one table.

## Open questions

- May a rule call a webhook outside the company network? (suggested: no, only allow-listed hosts; affects AC-007.4)

## Changelog

- 2026-10-08 created
- 2026-10-08 approved
```

## Writing good criteria

- **One observable behaviour each**, in Given / when / then, so that a tester can write a test from the line alone.
- **Concrete:** numbers, limits, field names the user sees, error responses; "fast" is no criterion.
- **Cover the unhappy paths:** invalid input, missing permission, a dependency down, limits reached.
- **Behaviour, not implementation:** "the price is stored" is untestable from outside; say what a caller can observe.
- **Environment-neutral:** no host ports, local hostnames or machine paths (`:8088`, `todo-web.todo-dev.localhost`, `/Users/...`). Say what is observable wherever the system runs.
- **Smoke marker:** end a criterion line with `(smoke)` when its behaviour is observable through the service's public URL; after deploy `devbox run smoke` checks it in dev against `SMOKE_BASE_URL`, because the smoke run reaches nothing else. Use it for deployable shapes and for behaviour a test can check using the base URL alone.
- **Small features have few criteria:** three to eight; over twelve means two specs.
- **Guard marker:** a criterion that keeps existing behaviour must end with `(guard)` (also after `(smoke)`), since its tests pass at red time.

## Assumptions and open questions

A spec decides by default and asks only what may not be decided by default, so that the user answers few questions.

- **Assumptions:** every decision with a sensible default (a limit, a format, an order, a status code, a wording, a small scope call) is taken, written into the criteria and listed as `- **A<n>** <decision> (other option: <…>; affects AC-…)`. The user approves them together with the spec. A changed assumption is struck through with the date and the new decision, never deleted, because the user approved the old one.
- **Open questions** are only: (a) security, access or secrets; (b) money: paid services, quotas, cost limits; (c) deleting, migrating or exposing existing data; (d) a request so ambiguous that the default may build the wrong feature. Write each with a **suggested answer** and what it affects, so that the user can answer in one word.
- **Notes for the architect** (optional section, after Assumptions): non-binding hints from an exploration, no criteria and not in the hash, because they are advice and not a contract. An assumption decided in an exploration ends with `(decided in explore)`.
- Answered questions are struck through, the answer folded into a criterion or non-goal. `cplat spec approve` refuses while an unstruck question remains; assumptions block nothing.

## Amending

- Add new criteria with the next free number. Change the text of an existing one only to clarify the same behaviour, because tests that cite the id keep proving it; a changed behaviour withdraws the old id and adds a new one.
- A criterion that changes behaviour an active criterion of another spec in this repo defines ends with `(replaces AC-<NNN>.<n>)`; in the same change the old one is never left active but becomes `- ~~**AC-<NNN>.<n>**~~ superseded by AC-<MMM>.<m> on <date>: <its old text>`, with one Changelog line in the old spec (status unchanged), because the old behaviour stops being counted. The old text keeps that spec's `spec_hash`; `cplat spec check` refuses an unstruck target.
- Add a Changelog line for every amendment. The orchestrator moves an approved spec back to `draft`: it needs a new approval and, if criteria changed, a new plan (`spec_hash` drift).
