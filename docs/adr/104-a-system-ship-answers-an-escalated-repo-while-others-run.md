# ADR-104: A system ship answers an escalated repo while others run

**Status:** Proposed (2026-11-12)

## Context

In a recorded journey the API repo escalated on a decision while the web repo was still building. The coordinator learned of
it only when web finished, about 10 minutes later, because `cplat system ship next --wait` returned nothing for an
escalated repo while another one ran. The question had a suggested answer all along.
The full design is in the [spec](../specs/186-the-journey-waits-less/design.md).

## Decision

next returns answer for an escalated repo while others run; the coordinator resumes decision escalations with a suggested answer and holds the rest

## Consequences

- Easier: a question no longer waits for the other repos, and their sessions run on untouched while it is answered.
- Harder: `next` has one more action (`answer`), and every coordinator must handle it before `wait` and `start`.
- A later change must keep the limit on what the coordinator settles alone: only cause `decision`, and only when every question
  has a suggested answer. Every other escalation is held for the person, and `escalate` still means that nothing runs and
  nothing can start.
- In an attended run the coordinator asks at once instead of holding (#986).
