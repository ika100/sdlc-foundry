# ADR-181: One session build trades locked tests for fault check and independent review

**Status:** Proposed (2026-12-29)

## Context

Today's build splits one change among an architect, a tester, coders, a quality and security agent, a reviewer and a docs
writer, and freezes reviewed acceptance tests before any code exists (ADR-026 decision 5, ADR-101, ADR-121, ADR-131,
ADR-149, ADR-152, ADR-154). The unattended merge of ADR-028 rests on those tests. On one hard task (PR #1849) the same
result came from one session with only the repo's `CLAUDE.md`, hooks and checks at about a quarter of the cost and a
fifth of the time; coordination was about half of the cost, and the locked tests caused about 100 of 367 stops in 45
days. The evidence is one Python service and two runs per setup, so the default must stay, and the alternative needs a
safety net of its own before it can be measured (spec 292).

## Decision

An opt-in one-session build (`--one-session` on `/component:build` and `/component:ship`) writes code, tests and docs in
one session without locked acceptance tests; `cplat` runs the checks, a 30-minute fault check and a fresh read-only
reviewer that judges every criterion, every surviving fault and every changed test or loosened check, and a person
merges every PR.

- The steps between the building session and the reviewer are code (`cplat component build one-session submit|wait`),
  never a coordinating session or a subagent, because coordination is the cost the option removes.
- The reviewer is a new `claude -p` process with only Read, Glob and Grep, whose input `cplat` composes from records
  (spec, diff against `main`, check results, survivors, the change list) and never from what the builder said.
- In place of the lock: the fault check (`cplat spec mutate --one-session`, every possible fault within 1,800 s per round, the tests that import the changed module first and the whole fast suite for each fault still alive, spec 294) and the
  listed, judged changes to tests that exist on `main` and to check settings. An unjudged item counts as refused.
- Red checks and refusals share one limit of 3 rounds; the next one stops the build without a PR.
- Only `service-python`, `library-python` and `platform` repos, specs without a `parent:` and with at most 12 active
  criteria, on a branch where today's path has not started. The path is fixed by a commit trailer at the start.
- A one-session ship always stops at the open PR with green CI (`merge: false`, `--merge` refused), and a conflict with
  `main` stops for the person instead of a re-plan.
- Every run record holds `build_path`; one-session records never count for the eval gate, the release gate or as `full`
  in a benchmark comparison.

ADR-026 decision 5, ADR-101, 121, 131, 149, 152, 154 and ADR-028 stay in force for today's path, as does AC-267.3.

## Consequences

- Two build paths exist until a later spec decides the default from a comparison of three tasks with three runs each;
  the run report shows both side by side.
- A first comparison of two tasks with three runs each (2026-12-30, `docs/FOUNDRY-VS-PLAIN.md`) found the same hidden-test
  result at less than half the cost, but fewer planted faults caught on the harder task (94 % against 98 %). So it
  supports the option and not a new default.
- A one-session build cannot merge or deploy without a person; lifting that belongs to the same later decision.
- The fault check covers Python source only: a platform change to prompts or templates alone rests on the review and
  says `fault check skipped: no changed source line`.
- The reviewer's prompt for this path lives in `scripts/cplat/onesession_review.py`, not in `reviewer.md`; a change to it
  is a code change with its tests, and the rule register does not see it.
- New shapes join only with a fault check of their own; a change to the refusals or the round limit needs a spec.
