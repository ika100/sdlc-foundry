# ADR-148: Test review checks the whole design and test pairs

**Status:** Accepted (2026-12-07, spec 230)

## Context

The pre-freeze test review of [ADR-101](101-acceptance-tests-are-reviewed-once-before-they-freeze.md) compared each
acceptance test with its criterion and the contract section of the design. In week 47 builds still stopped 42 times
because a frozen test contradicted another design decision (for example a message read from stdout that the design
writes to stderr) or contradicted another test (the same input expected to give two outcomes). Both are visible before
the tests freeze, but the reviewer saw neither the whole design nor the other tests, and its findings carried no kind,
so the retro could not tell which check missed what.

## Decision

The pre-freeze test review checks each acceptance test against its criterion, the whole design and the other tests, and records every finding with one of five kinds

The reviewer reads the whole `design.md` and every traced test together. Each finding line names one kind: `fixture`,
`contract`, `design`, `test pair` or `criterion` (`testreview.KINDS`). `cplat component build reviewed` takes one
`--finding '<kind>'` per finding, refuses an unknown kind, and writes `findings: <n> (<kind> <count>, …)` into the
reviewed commit. `--findings <n>` stays for old callers. See the design of spec 230, Contracts 1 and 2.

## Consequences

- The retro can count findings by kind and see which contradictions the review catches.
- It stays one review and one tester round (AC-179.6); only the reviewer's inputs and reply format grow.
- A change to `plugins/svc/agents/reviewer.md` is proved by the `test-review` benchmark, not by CI.
