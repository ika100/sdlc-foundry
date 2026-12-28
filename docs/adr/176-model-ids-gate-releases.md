# ADR-176: Model ids gate releases

**Status:** Proposed (2026-12-27)

## Context

Agents name a model by alias (`opus`, `sonnet`), so a new model version changes behaviour without any change in this repo. The coordinator's `agents[].model_id` is optional and may itself be an alias (#1471), so it cannot say which model ran. The transcripts do.

## Decision

A model ID behind an alias is part of what a release ships: runs record the IDs from the transcripts and the eval gate compares them per family since the last tag

## Consequences

A new model version is gated like a prompt change: the eval gate compares model IDs per family (opus, sonnet, haiku) since the last tag. The gate always reads the run store; with no store and no prompt change, the model check reports "not checked" and does not fail the release. Run records carry `usage.model_ids` read from the transcripts. A later change must keep that field and the per-family comparison.
