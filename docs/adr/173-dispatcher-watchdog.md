# ADR-173: Dispatcher watchdog

**Status:** Proposed (2026-12-24)

## Context

Spec 271: the dispatcher could sit idle with open work, run a unit far beyond its usual time, or leave a need unanswered, and nobody was told. The person only learned of it by looking.

## Decision

The dispatcher watches its own delivery in each cycle: idle, slow and reminder notices are need items or notify events of the dispatcher, delayed by quiet hours and never acting on units

## Consequences

Stalls become visible without a person polling. The watchdog only notifies: it never starts, stops or changes a unit. Quiet hours delay its notices. Later changes must keep it read-only towards units and keep its thresholds in the `watchdog:` policy keys.
