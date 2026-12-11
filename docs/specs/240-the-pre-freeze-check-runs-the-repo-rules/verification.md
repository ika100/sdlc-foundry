# Verification — 240 The pre-freeze check runs the repo rules check over new acceptance tests

**Result:** pass
**Commit:** b6326f2b · **Base:** d53f7336 (spec 240 work judged from df341a1d, the plan commit) · **Trace:** 8/8 criteria named by tests · cycle 2 (cycle 1: AC-240.6 not met, fixed in b6326f2b)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-240.1 | met | `tests/cplat/test_240_rules_before_freeze.py::test_the_scanners_take_an_optional_file_list_ac_240_1`, `::test_the_judged_set_is_what_the_build_added_or_changed_ac_240_1`, `::test_findings_name_the_rule_file_and_line_and_the_text_has_the_documented_form_ac_240_1`, `::test_only_the_four_test_file_rules_run_and_nothing_from_the_prompts_ac_240_1`, `::test_the_red_check_prints_the_rules_lines_before_its_command_ac_240_1` | `scripts/cplat/red_rules.py:20` (RULES/FIXES), `:58` (changed_tests, `--diff-filter=AM` since merge base), `:69` (findings, platform only, no `rulescheck.check`); `scripts/cplat/promptpins.py:60`, `scripts/cplat/changelogpins.py:36`; `scripts/cplat/buildtests.py:135`, `:214` | unchanged since cycle 1 |
| AC-240.2 | met | `::test_four_seeded_problems_give_exactly_four_finding_lines_ac_240_2`, `::test_the_unchanged_and_the_clean_file_report_nothing_ac_240_2`, `::test_an_explicit_file_list_judges_only_those_files_ac_240_2` | `scripts/cplat/red_rules.py:69` | exactly four lines, rule and file:line checked against the seeds; clean and unchanged file absent |
| AC-240.3 | met | `::test_the_findings_come_in_the_one_message_of_the_red_check_ac_240_3`, `::test_the_freeze_is_refused_while_a_finding_remains_ac_240_3`, `::test_the_tests_freeze_once_the_findings_are_fixed_ac_240_3`, `::test_a_fixed_finding_leaves_the_others_in_the_next_round_ac_240_3`, `::test_build_phase_1_sends_the_rules_lines_and_records_them_ac_240_3` | `scripts/cplat/testreview.py:96` (gate), `plugins/component/commands/build.md:35` (`rules:` lines in the same round message) | |
| AC-240.4 | met | `::test_the_escalation_line_names_each_finding_ac_240_4`, `::test_the_red_check_prints_the_escalation_line_for_the_build_ac_240_4`, `::test_no_reviewed_commit_is_made_with_a_remaining_finding_ac_240_4` | `scripts/cplat/red_rules.py:80`, `scripts/cplat/testreview.py:96`, `plugins/component/commands/build.md:35` ("lines left after 2 rounds (the `on escalation:` text) → escalate `--cause code`") | cause `code` and "before any coder" are prompt behaviour (see unresolved test-review finding); the mechanical part, escalation text naming `<rule> <file>:<line>` and no reviewed commit, is asserted |
| AC-240.5 | met | `::test_twenty_files_finish_within_ten_seconds_and_start_no_test_process_ac_240_5` | `scripts/cplat/red_rules.py:43` (only `git` started) | 20 files, < 10 s, every spawned process is `git` |
| AC-240.6 | met | `::test_each_rules_finding_is_one_tester_event_ac_240_6`, `::test_a_malformed_rules_finding_is_no_event_and_never_fails_ac_240_6`, `::test_the_report_counts_the_events_and_lists_the_cause_ac_240_6`, `tests/cplat/test_240_rule_names.py::test_every_red_rules_name_is_one_tester_event_ac_240_6` | `scripts/cplat/runs_agents.py:532` (`_rules_finding` validates against `red_rules.RULES`, local import, no cycle: `red_rules` does not import `runs_agents`); `scripts/cplat/runs_report.py:652` | fixed in b6326f2b: the local `RULE_NAMES` (missing `short-interface`, carrying `pr-body-pin`) is gone; the new test records one finding per `red_rules.RULES` name and asserts all four events, `short-interface` included |
| AC-240.7 | met | `::test_each_rule_has_its_fix_text_ac_240_7`, `::test_the_printed_lines_carry_the_fix_of_their_rule_ac_240_7` | `scripts/cplat/red_rules.py:20` | fixes reuse `PIN_MESSAGE` / `changelogpins.MESSAGE` verbatim; two new texts as specified |
| AC-240.8 | met | `::test_another_shape_prints_no_rules_line_and_freezes_as_before_ac_240_8` (service-python, library-python) | `scripts/cplat/red_rules.py:71` (`repo_shape != "platform"` → `[]`) | no `rules:` line, JSON `rules` empty, reviewed commit made as before |

## Non-goals

No rule of `cplat platform rules check` changed: `promptpins.scan` / `changelogpins.scan` take an optional file list, and without it they iterate every test file as before (`test_the_scanners_take_an_optional_file_list_ac_240_1`). The full check, the meta-tests and other shapes are not run before the freeze. Spec 230 is not amended. No template-owned layout changed.

## Deviations from the plan

- `tests/cplat/support_212.py` and `tests/cplat/test_172_quiet.py` (commit 4b21556a) lie outside every task's `files`; they keep `TEST_FAST_WORKERS` out of two unrelated test-fast script tests. Acceptable: test isolation only, no assertion changed.
- `tests/cplat/test_240_rule_names.py` (commit b6326f2b) is a new file outside the plan's task files. Acceptable: it adds a stricter AC-240.6 test for the cycle-1 fix.
- `runs_agents.TESTER_REASONS` did not gain `rules finding`; `_counts` adds the key only when one exists (`scripts/cplat/runs_agents.py:178`), which keeps the frozen count maps. Acceptable: behaviour matches AC-240.6.
- Contract 5 now holds: rule names are checked against `red_rules.RULES`.
- All tasks t1 to t4 are `done: true`. ADR (`docs/adr/153-…`), version bump (component 1.32.1 → 1.33.0 in both places) and fragment `docs/changelog.d/1301-pre-freeze-rules-check.added.md` present. `ux.md`: none.

## Contract

Matches `design.md` Contracts 1 to 6.

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_240_rules_before_freeze.py` | assertions kept | fixture `world()` used `root.mkdir()` without `parents=True`, so `world(tmp_path/'second')` failed; `parents=True` added | no: fixture setup only; the assertions are unchanged and still reach the behaviour |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_240_rules_before_freeze.py::test_the_red_check_prints_the_escalation_line_for_the_build_ac_240_4` | AC-240.4 | criterion: cause code and before-any-coder are prompt behaviour, not mechanically testable |

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
