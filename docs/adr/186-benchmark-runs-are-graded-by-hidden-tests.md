# ADR-186: Benchmark runs are graded by hidden tests

**Status:** Proposed (2026-12-31)

## Context

The eval gate of ADR-085 (spec 151) lets changed prompts ship once one benchmark run of `quick-task` and `build` ended `done`. Until now `done` meant "a new PR exists in the sample repo", so a prompt or model change that makes the agents ship wrong code passes the gate. One run also decides a release, though runs of one task vary by about a third. Anthropic's guidance on agent evals asks for outcome grading with held-out tests, a reference solution that proves each task solvable, clean trials, and pass@k / pass^k over several trials. Spec 286 adopts it.

## Decision

A benchmark run of quick-task, build or ship is done only when held-out hidden tests pass on the commit it delivered, and the release gate judges pass^K over the newest K graded runs.

- Each graded task owns a folder `scripts/cplat/benchmark/hidden/<task>/` with self-contained pytest tests that use only the sample's public interface (HTTP) and a `reference.patch` against the pinned sample revision. The folder never enters the session's clone, a pushed branch or the plugins tree; a session that reads it (seen in its transcript) is not `done` (`hidden tests exposed`).
- Grading runs after the session in a fresh clone of the delivered commit (PR head; for `ship` the merge commit), outside the session's clone, within 10 minutes. Only the hidden tests decide; a grader fault is `could not grade`, never a test failure.
- `--check-reference` proves a task without a Claude session: the reference passes every hidden test and the unmodified pin fails at least one.
- The gate counts only records that carry `benchmark.grade`. With K trials (release: 3 for `quick-task` and `build`) it judges the newest K graded records of the tree: pass^K (all `done`) passes, pass@K is reported. A token increase over K > 1 runs fails only above 1.5 times REF's median and outside the larger of the two spreads.

## Consequences

- A benchmark result means "correct", not only "finished"; a model or prompt change that breaks behaviour is caught.
- Every change to the sample's pinned revision or to a graded task needs `--check-reference` green; a task whose reference fails is fixed before any run is spent on it.
- The first release after this decision needs fresh graded runs: older records never count as graded (their tokens still form REF's baseline).
- A release costs three runs of `quick-task` and `build` instead of one.
- A run without the new PR carries `benchmark.grade: null` and so is not a graded trial; pass^K is taken over graded trials only. A later change that wants no-PR runs to count as failed trials must change the graded-record rule, not the grader.
- New graded workflows add a `hidden` folder and its entry in `tasks.json`; the grader and the gate need no change.
