# ADR-182: Local event list

**Status:** Proposed (2026-12-29)

## Context

A waiting session needs to learn what happened on the machine (a run ended, a claim finished). The dispatcher's events are per repo and carry a shared `seen` flag, so two readers would steal each other's events (spec 282, AC-282.3).

## Decision

Each machine keeps one append-only event list under its state directory; readers keep their own position and writers never fail the work they describe.

The list reuses the dispatcher's pattern (file lock, numbering under the lock, atomic rewrite) but is a separate file, so the dispatcher's events and `cplat dispatch wait` stay unchanged (AC-282.11).

## Consequences

Several readers can follow the list at once, each at their own position. A writer that cannot append logs and goes on, so an event is never a reason for work to fail. A later change must keep the list append-only and must not add a shared read flag. See `docs/specs/282-local-events-tell-a-waiting-session-when/design.md`.
