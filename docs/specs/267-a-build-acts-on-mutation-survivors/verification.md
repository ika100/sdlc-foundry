# Verification — 267 The mutation check runs on platform code too

**Result:** pass
**Commit:** 8ea8d239 · **Base:** 9524cb8f · **Trace:** 3/3 active criteria named by tests (AC-267.4 to AC-267.7 withdrawn)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-267.1 | met | `tests/cplat/test_267_mutation_platform.py::test_strong_tests_kill_every_platform_mutant_ac_267_1`, `::test_a_weak_test_leaves_the_boundary_survivor_ac_267_1`, `::test_the_default_limits_are_20_mutants_and_90_seconds_ac_267_1`, `::test_test_files_non_python_and_other_dirs_are_never_mutated_ac_267_1`, `::test_only_pytest_collectable_files_are_run_even_when_fixtures_name_the_criterion_ac_267_1`, `::test_each_mutant_runs_without_bytecode_and_leaves_no_stale_pyc_ac_267_1` | `scripts/cplat/mutation.py:47` (platform → `scripts/cplat`), `:80` (changed lines of the root, test files dropped), `:177` (root per shape), `:173-174` (only collectable test files run), `:153`, `:194`, `:199` (bytecode guard, restore in `finally`) | Tests assert mutant count 3, killed 3 / survivor `scripts/cplat/units.py:2 18 → 19` as `file:line mutation`, source restored to the changed text, defaults 20 and 90, only `scripts/cplat/**/*.py` non-test files mutated, the run files filtered to test files. Mutation kinds and limits are the unchanged spec 152 code. |
| AC-267.2 | met | `tests/cplat/test_267_mutation_platform.py::test_a_branch_without_changed_platform_source_is_skipped_and_the_build_goes_on_ac_267_2` | `scripts/cplat/mutation.py:177-180` | A prompt and docs-only branch returns exactly `{"status": "skipped", "reason": "no changed source line to mutate"}` and runs no test; `--write` exits 0 and writes `Skipped: no changed source line to mutate.` |
| AC-267.3 | met | `tests/cplat/test_267_mutation_platform.py::test_write_puts_the_platform_report_into_verification_md_once_exit_0_ac_267_3`, `::test_shapes_are_the_sources_and_other_shapes_or_missing_tests_are_skipped_ac_267_3`, `::test_red_baseline_is_a_setup_error_that_does_not_stop_the_build_under_write_ac_267_3`, `::test_render_shows_a_setup_error_result_ac_267_3`, `::test_red_baseline_without_write_still_exits_1_ac_267_3` | `scripts/cplat/mutation.py:48` (`SHAPES = tuple(SOURCES)`), `:172`, `:176`, `:185` (`SetupError`), `:371-378` (error result under `--write`), `:212-213` (`Setup error:` render); `plugins/component/commands/build.md:104,106` (unchanged: `--start` before the reviewer, `--write` after it, never fails the build) | Tests assert one section under the fixed heading after two runs, exit 0 with survivors listed, `web-nextjs` and no-criterion-test skips with exact reasons, a red baseline written as `Setup error: the acceptance tests of 007-price-alerts fail before any mutation.` with exit 0 and source restored. |

## Non-goals

No tighten round, equivalence call or second run on survivors; no score threshold (exit code stays 0 for any score); no other language; mutation confined to `scripts/cplat/**/*.py` minus test files (asserted by `test_test_files_non_python_and_other_dirs_are_never_mutated_ac_267_1`); no cross-spec collection command. No template-owned layout touched. ✔

## Deviations from the plan

- `docs/specs/152-a-mutation-check-reports-test-strength/spec.md` changed but is in no task's `files` (AC-152.3 struck as superseded by AC-267.3, which the spec says it replaces); acceptable, spec bookkeeping.
- `tests/cplat/test_267_mutation_platform.py` is in no task's `files`; acceptable, it is the frozen acceptance test file from the test phase.
- No plugin version bump although the spec's architect notes ask for one; acceptable, design.md records the departure (no file under `plugins/` changed).
- t1 is `done: true`; no `ux.md` for this spec.

## Contract

Matches `design.md`: `SOURCES`, `SHAPES`, `SetupError(PlatformError)`, `changed_lines(root, base, source="src")`, the new `error` result shape and its `Setup error: <reason>.` section, and the exit codes (0 under `--write` with a setup error, the error propagates without `--write`). The `--start`/`--copy` path is unchanged, so a setup error in the copy saves nothing and `--write` re-checks in place (`scripts/cplat/mutation.py:258-273`, `:304-324`). ✔

## Mutation check (report only)

3 of 20 mutants tested in 86 s (time budget of 90 s, `--budget`); the score covers the tested ones.

3 of 3 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
