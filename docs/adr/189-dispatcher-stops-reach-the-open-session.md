# ADR-189: Dispatcher stops reach the open session

**Status:** Proposed (2027-01-01)

## Context

A dispatcher item that stops waits for a person, who learns of it only from a desktop notice or a GitHub reminder, while an interactive Claude session in the same repo stays silent (spec 300). A hook that runs on every message must stay below 100 ms and make no network call, so it cannot collect the needs from GitHub itself, and the normal `cplat` start through uv is too slow for it. Two sessions of one repo must not work on the same stop.

## Decision

A dispatcher stop reaches the person through hook notices in an open Claude session of its repo, read from a local record by a stdlib fast path, and one session works on it under a take that lapses when the session ends or after two hours.

- The dispatcher cycle writes the stops of its repo into a small local record (`stops.json` next to its state), built from the merged `needs you` list and the unit files, with the cause, the questions and a stable stop id. The record is written only when the needs were read; its age is its own.
- The hooks (`SessionStart`, `UserPromptSubmit`, `SessionEnd`) run a stdlib-only module with `python3 -I`, as the taint hook does (spec 285). They read only files on this machine and fail silent: any error prints nothing and exits 0.
- Resolving a stop (answer, resume, skip) writes a resolved mark at once, so a stop disappears before the next cycle rewrites the record.
- A session takes a stop with `cplat dispatch take`; the take is a lease in a locked file that ends with the session (its `SessionEnd` hook, or its process gone) or two hours after it was taken.

## Consequences

The person is asked where they already work, and technical stops can be looked into without them. The notice text is code and hook output, not prompt text, so it is tested and not held to the prompt size. A later change must keep the hook free of network calls and of non-stdlib imports, keep the record a file the cycle writes (not a query at hook time), and keep the take command the only way a session claims a stop. Reasons from stopped runs are untrusted: every place that shows them must keep the one-line, nonce-quoted form. See `docs/specs/300-open-stops-are-shown-and-asked-in-the/design.md`.
