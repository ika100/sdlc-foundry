# ADR-141: Guard criteria pass at red time

**Status:** Proposed (2026-12-06)

## Context

The red check (ADR-121, ADR-131) refuses tests that pass before the feature exists. A criterion that keeps existing behaviour has only such tests. Journey 36 and a run on 2026-12-06 escalated on them.

## Decision

A criterion ending with (guard) keeps existing behaviour: its tests must pass at red time. The spec marks such criteria `(guard)`. The red check expects their tests to pass and sends a failing one back to the tester. A test that also traces to an unmarked criterion is judged by that criterion. The build never adds the marker itself.

## Consequences

Product managers mark guards. An unmarked guard still escalates, with a reason that names the fix.
