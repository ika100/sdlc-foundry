# ADR-154: Repo rules judge acceptance tests before freeze

**Status:** Accepted (2026-12-11, spec 240)

## Context

The 2026-W49 retro (#1280) found that stray `# interface:` marks and a changelog glob in new acceptance tests froze
and then broke 6–7 meta-tests after merge. The four test-file rules of `cplat platform rules check` only ran in CI,
after the tests were frozen. Builds on [ADR-121](121-red-tests-fail-for-the-missing-behaviour-before-they-freeze.md) and
[ADR-103](103-prompt-tests-check-structure-not-wording.md).

## Decision

In the platform repo, the four test-file rules of cplat platform rules check judge the acceptance tests a build changed before they freeze, and the reviewed commit refuses while one finding remains.

`cplat component build tests <id> --red` prints one `rules:` line per finding (`sentence-pin`, `short-interface`,
`stray-interface`, `changelog-glob`) over the test files the build changed since its base, plus an `on escalation:`
line. `cplat component build reviewed` refuses while one remains. Other shapes are untouched. Tester events with reason
`rules finding` record each finding sent back.

## Consequences

- Findings share the red check's 2 tester rounds; a finding left after that escalates with cause `code`.
- A pin that a later task creates is still only caught after merge.
- Other shapes are unaffected, and the full `cplat platform rules check` is unchanged.
