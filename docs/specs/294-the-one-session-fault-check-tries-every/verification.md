# Verification — 294 The one-session fault check tries every fault it can

**Result:** pass
**Commit:** d5a6f45b · **Base:** 0ffbbe9^ · **Trace:** 6/6 criteria named by tests (AC-294.6 only in docstrings: human step) · **Cycle:** 2

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-294.1 | met | `tests/cplat/test_294_fault.py::test_no_maximum_applies_and_the_line_counts_every_fault_ac_294_1`, `::test_an_incomplete_check_counts_all_possible_faults_as_m_ac_294_1`, `::test_an_incomplete_check_tries_a_fault_in_every_changed_file_ac_294_1`, `::test_red_tests_before_the_first_fault_make_n_zero_ac_294_1`, `::test_without_a_changed_source_line_the_check_is_skipped_with_its_line_ac_294_1`, `::test_the_flag_sets_1800_seconds_and_no_maximum_ac_294_1`; `tests/cplat/test_faultcheck.py::test_after_a_hung_fault_the_remaining_time_is_still_used`; `tests/cplat/test_294_drive.py::test_a_complete_check_says_n_of_m_tried_and_c_caught_everywhere_ac_294_1` (+ incomplete, red baseline, skipped); `tests/cplat/test_mutation_one_session.py::test_the_lines_of_the_check` | `scripts/cplat/faultcheck.py:19` (line), `scripts/cplat/faultcheck.py:137-146` (loop and start guard), `scripts/cplat/faultcarry.py:80` (one fault per file first), `scripts/cplat/mutation.py:196`, `scripts/cplat/mutation.py:420`, `scripts/cplat/onesession_drive.py:203`, `scripts/cplat/pr_summary.py:189` | No maximum, the three lines, `m` = all faults, the every-file clause, `n = 0` on a red baseline, the skipped line and no stop are all met, as in cycle 1. **"Goes on until … the time limit is reached":** the frozen test `test_an_incomplete_check_counts_all_possible_faults_as_m_ac_294_1` asserts `len(fake.tried_texts()) == r["tried"]`, so the check must not start a fault that the limit would cut off. With design step 4 read literally (`left >= MIN_RUN`, MIN_RUN 5 s), the 18th fault starts with 90 s left, is cut off (not tried) and the assertion fails (18 texts, 17 tried). Every rule that passes this test has to guess how long the next fault takes. So "time limit reached" means "the time left cannot hold another fault", and a guess is needed. `faultcheck.py:139` guesses with the slowest finished fault. The fix at `faultcheck.py:142` leaves hung faults out of that guess, which removes the cycle-1 case. `test_after_a_hung_fault_the_remaining_time_is_still_used` pins this: the old code tried 1 of 3 faults, the new code tries 3 of 3. What remains is bounded: after a slow survivor, quick faults can still be skipped while the time left is below that survivor's run (at most 2 × hang). This is a careful reading of a criterion the frozen test made more exact, not a gap. |
| AC-294.2 | met | `tests/cplat/test_294_fault.py::test_a_fault_is_a_survivor_only_after_the_whole_suite_passed_ac_294_2`, `::test_a_green_run_of_the_reaching_tests_alone_never_makes_a_survivor_ac_294_2`, `::test_a_hung_run_counts_as_caught_ac_294_2`, `::test_a_run_cut_off_by_the_time_limit_counts_as_not_tried_ac_294_2`, `::test_the_hang_limit_follows_the_baseline_of_the_suite_ac_294_2` | `scripts/cplat/faultcheck.py:153` (`_stage`: hang counts as caught only at `timeout >= hang`), `scripts/cplat/faultcheck.py:164` (`_try`: survivor only after stage 2 is green), `scripts/cplat/faultcheck.py:123` (hang = max(120, 2 × baseline)) | |
| AC-294.3 | met | `tests/cplat/test_294_fault.py::test_the_survivors_of_the_earlier_round_are_tried_first_ac_294_3`, `::test_a_catch_is_taken_over_when_nothing_it_depends_on_changed_ac_294_3`, `::test_every_other_fault_is_tried_again_ac_294_3[*]`, `::test_a_moved_line_is_found_again_by_more_than_its_line_number_ac_294_3`, `::test_an_earlier_survivor_not_reached_stays_marked_ac_294_3`; `tests/cplat/test_294_drive.py::test_a_later_round_gets_the_faults_of_the_earlier_one_and_says_what_it_took_over_ac_294_3`; `tests/cplat/test_mutation_one_session.py::test_taken_over_faults_end_the_line_with_their_count` | `scripts/cplat/faultcarry.py:88` (take-over rule), `scripts/cplat/faultcarry.py:33` (key), `scripts/cplat/faultcheck.py:147-149` (`not tried again`), `scripts/cplat/onesession_drive.py:187` (`_prior`) | |
| AC-294.4 | met | `tests/cplat/test_294_drive.py::test_the_reviewer_gets_every_survivor_sorted_and_grouped_by_line_ac_294_4`, `::test_the_reviewer_is_told_what_not_observable_means_ac_294_4`, `::test_verification_lists_all_survivors_in_the_same_order_with_verdict_and_reason_ac_294_4`, `::test_an_earlier_survivor_not_tried_again_is_marked_for_the_reviewer_ac_294_4`, `::test_a_survivor_of_a_shared_line_without_its_own_verdict_is_a_finding_ac_294_4`, `::test_survivor_rows_sort_by_file_and_line_and_number_them_ac_294_4` | `scripts/cplat/onesession_review.py:33`, `:70`, `:84`, `:279`; `scripts/cplat/onesession_drive.py:213` | |
| AC-294.5 | met | `tests/cplat/test_294_fault.py::test_today_s_path_keeps_its_maximum_of_20_faults_and_its_traced_tests_ac_294_5`, `::test_spec_mutate_without_the_flag_has_its_defaults_ac_294_5`; `tests/cplat/test_mutation_one_session.py::test_without_the_flag_the_traced_tests_run` | `scripts/cplat/mutation.py:190-203` | See the deviation on `mutation.py:133`. |
| AC-294.6 | pending (human step) | none: a done-condition by design (spec, plan `human_steps`) | `docs/FOUNDRY-VS-PLAIN.md` (pending status in the text and in rows I3 and S1) | A person or session closes this after the merge. It does not count as `not met`, because the build cannot meet it. |

## Non-goals

The default is unchanged: `--one-session` is still an option. The round cap stays 3. The fault kinds and languages are the same. There is no minimum score and no extra session that only strengthens tests. Today's path keeps 20 faults, 90 s and the traced tests (`mutation.py:190-203`). ✔

## Deviations from the plan

- `scripts/cplat/pr_summary.py:189` is outside every task's `files`. Every fault line now comes first among the risks, so that the PR summary states the line AC-294.1 asks for. Acceptable.
- `scripts/cplat/mutation.py:133` (shared fault finder): a constant fault is now spliced without parentheses. The mutant behaves the same, and today's counts, report and score do not change. Acceptable.
- `scripts/cplat/faultcheck.py:139` does not start a fault when the time left is below the slowest finished, non-hung fault. design.md step 4 says `left >= MIN_RUN`. The frozen AC-294.1 test (`tried_texts == tried`) cannot pass with step 4 read literally, so the design and the frozen test disagree, and the code follows the test. Since `faultcheck.py:142`, a hang no longer feeds the guess. Acceptable. Update design.md step 4 to say what the code does.
- `docs/unattended-delivery.md`: the unrelated sentences deleted in cycle 1 are back (frozen-test needs and `dispatch answer`, the recorded answer, the conflict with `main`, "does not see what the builder said", "or build it on today's path", `after 3 rounds: <n> open findings`, the blank line). To stay within the docs length check (spec 161), five sentences of the headless section were cut instead:
  - "Until 4.5.0 this was `dontAsk` …": history, and the changelog keeps it. Acceptable.
  - "`cplat headless` always passes `--model`": ADR-036 states it. Acceptable.
  - "Any other name is refused before anything starts, with a message naming the three aliases and the `claude-<…>` form": this is the only guide text for AC-281.7's refusal. **Not acceptable: keep it.**
  - "The architect, reviewer and product-manager agents have their own model and keep it": without it, the rollback paragraph suggests that the alias settings pin every agent. **Not acceptable: keep it.**
  - "The record names the plugins (`dir`, `commit`, `dirty`) and the coordinator model": no other guide says what a benchmark record carries. **Not acceptable: keep it.**

  Find the room elsewhere, for example by shortening spec 294's own **Fault check** paragraph (its last two sentences repeat ADR-181), or by cutting other text of this spec. This is a docs fix only and changes no verdict.
- Every task has `done: true`. No `ux.md` exists.

## Contract

Matches `design.md` apart from the start guard at `faultcheck.py:139` (see Deviations): the seams `SuiteRun`/`run_suite`, the result keys, the `faultcarry` signatures, the reviewer input, the driver record with `carried` and `faults`, and the CLI without `--max`.

## Corrections pending approval

| File | Criterion | Change | Looser |
|---|---|---|---|
| `tests/cplat/test_294_fault.py` | AC-294.1 | C1: `run_secs` 100 → 1 in `test_no_maximum_applies_and_the_line_counts_every_fault_ac_294_1` | no. At 100 s each, 30 faults need 3,000 s, more than the 1,800 s limit AC-294.1 sets (the fixture contradicts the assertion). The assertions are unchanged (30 of 30 tried and caught, the exact line, 30 distinct texts). |

## Mutation check (report only)

6 of 20 mutants tested in 85 s (time budget of 90 s, `--budget`); the score covers the tested ones.

6 of 6 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
