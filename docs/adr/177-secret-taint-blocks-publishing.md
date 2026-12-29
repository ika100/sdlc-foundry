# ADR-177: Secret taint blocks publishing

**Status:** Proposed (2026-12-28)

## Context

An agent session that reads a secret (.env, keys, tokens) could publish it through git push, gh, curl or an MCP tool, and unattended runs have no person watching. A PreToolUse hook is the one place that sees every tool call of a session.

## Decision

A session that read secret material is tainted by session id and cannot publish outside the machine until a person clears it

## Consequences

A tainted session cannot publish until a person clears it with `cplat taint clear`; unattended runs escalate at the first refusal. Known gaps (`sh -c`, full paths, file arguments to publishers) stay documented as fixtures. Later changes must keep the hook fast and the refusal reason free of command arguments.
