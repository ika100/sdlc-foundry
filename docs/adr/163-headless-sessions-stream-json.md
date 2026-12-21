# ADR-163: Headless sessions stream json

**Status:** Proposed (2026-12-21)

## Context

An unattended dispatcher needs the usage-limit reading of its headless sessions. The rate-limit event exists only in the `stream-json` output; `--output-format text` never includes it.

## Decision

Headless claude sessions run with --output-format stream-json --verbose; cplat renders the result event back to today's text log and reads rate-limit events on the side

## Consequences

`headless.run_once` reads stdout line by line: a `result` event writes its text plus a newline to the log (what text mode printed), a `rate_limit_event` becomes a reading, other events are dropped, a non-JSON line is written unchanged. The log, `last_message`, usage-limit detection and the stop gate stay unchanged (AC-262.3). Later changes must keep the log byte-compatible with text mode. See spec 262, design.md.
