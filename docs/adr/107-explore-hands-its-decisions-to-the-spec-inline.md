# ADR-107: Explore hands its decisions to the spec inline

**Status:** Retired (2026-12-31), with spec 299. Accepted 2026-11-12, with spec 188.

## Context

A person who talks an idea through before writing a spec makes decisions in
that chat. When the spec command runs afterwards, those decisions are lost
unless the person retypes them. The spec then decides the same points again,
and the person finds out at review: the work comes back as revised
assumptions and amendments to the approved spec.

[ADR-084](084-a-spec-decides-by-default.md) made a spec decide by default and
ask only what it may not decide. That keeps unattended runs moving, but it
leaves no place for a person who wants to settle a point first.

## Decision

Exploration (`/component:explore`, `/system:explore`) is read-only and started
by a person only. It writes no file. When the person is done it hands its
decisions to the spec inline, as a `DECIDED:` block in the request of the spec
command. Each decision is sorted into one of three kinds:

- **behaviour**: becomes an acceptance criterion;
- **constraint**: a binding assumption in the spec, ending
  `(decided in explore)`;
- **hint**: a non-binding bullet under `## Notes for the architect`, which the
  architect may depart from with a named reason in `design.md`.

Explore is the person-only path for what the spec would otherwise decide under
ADR-084. The default is unchanged: without a `DECIDED:` block the spec decides
as before.

## Consequences

- A spec gains a `## Notes for the architect` section. It sits outside the
  criteria hash, so a hint can change without invalidating the approval.
- A spec made from an exploration carries `explored: true`. The retro compares
  explored specs with other specs (revisions and amendments after approval).
  If the explored specs are not better 6 weeks after the release, the feature
  is removed (kill rule).
- The explore prompts are person-only: they are absent from unattended
  allowlists, so an unattended run cannot start one.
- Nothing is stored between explore and spec, so a decision not carried in the
  `DECIDED:` block is lost; the explore prompt must list them before handing
  over.

## Retired (spec 299)

Retired on 2026-12-31 with [spec 299](../specs/299-retire-the-explore-commands/spec.md). The retro of 2026-W52 (issue #1811)
compared the 17 explored specs with the 87 others: the explored ones had a mean of 0.12 revised assumptions and 6.18 amendments after
approval, the others 0.10 and 2.40. The explored specs were not better, so the kill rule above is met. The two prompts also held
428,015 of the 428,035 prompt bytes the register allows.

`/component:explore` and `/system:explore` are one-line tombstones until the next major; `cplat explore`, `cplat spec new --explored`,
`cplat spec discard` and the `explore-stop` benchmark workflow are gone. A person who wants to settle a point first talks it through in
the chat and runs `/component:spec` with what they decided; an ambiguous request becomes a normal open question with its most likely
reading as the suggested answer.

What stays: the `## Notes for the architect` section of a spec (now hints from the request), the `(decided in explore)` assumptions of
old specs, and `cplat spec related "<topic>"`.
