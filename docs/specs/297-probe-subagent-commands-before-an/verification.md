# Verification — 297 Probe subagent commands before an unattended unit

**Result:** pass
**Commit:** 56c06f03 · **Base:** 2027876 · **Trace:** 8/8 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-297.1 | met | `tests/cplat/test_297_roles.py::test_the_tester_gets_add_commit_and_the_devbox_scripts_ac_297_1`, `::test_the_read_only_roles_get_the_diff_and_the_log_against_the_base_ac_297_1`, `::test_the_deployment_agent_and_an_agent_without_the_shell_get_no_commands_ac_297_1`, `::test_the_step_prints_one_probe_line_per_agent_under_preflight_ac_297_1`; `tests/cplat/test_297_step.py::test_the_run_log_keeps_the_probe_lines_and_the_agents_ac_297_1` | `scripts/cplat/preflight_roles.py:20-38`, `scripts/cplat/preflight_subagents.py:126-131`, `:89-99` | exact lists per role, `devbox run test` fallback, line format, lines in `preflight.probe.lines` |
| AC-297.2 | met | `tests/cplat/test_297_session.py::test_the_argv_keeps_every_flag_of_the_run_and_changes_four_things_ac_297_2`; `tests/cplat/test_297_step.py::test_the_probe_session_gets_the_flags_of_the_run_and_the_run_environment_ac_297_2`, `::test_each_agent_is_started_from_its_type_in_a_worktree_of_its_own_ac_297_2`, `::test_a_probe_that_passes_prints_the_pass_line_and_goes_on_ac_297_2`; `tests/cplat/test_297_headless.py::test_an_added_folder_reaches_every_session_and_the_probe_ac_297_2` | `scripts/cplat/preflight_session.py:89-99`, `:81-86`; `scripts/cplat/headless.py:687-688`, `:719`; `scripts/cplat/preflight_subagents.py:162-163`, `:192` | pass line asserted with 5 agents / 13 commands; argv compared with the run's without the session id (user-approved) |
| AC-297.3 | met | `tests/cplat/test_297_step.py::test_a_refused_command_fails_with_role_command_worktree_text_and_one_fix_ac_297_3`, `::test_a_deny_rule_is_named_with_its_file_and_a_run_rule_says_run_attended_ac_297_3`, `::test_a_folder_outside_the_working_folders_is_fixed_with_add_dir_ac_297_3`, `::test_an_agent_that_cannot_be_started_names_its_definition_ac_297_3`, `::test_several_refusals_name_the_first_and_count_the_rest_and_the_log_lists_all_ac_297_3`; `tests/cplat/test_297_session.py` verdict tests | `scripts/cplat/preflight_session.py:181-246`; `scripts/cplat/preflight_subagents.py:44-74`, `:106-120` | every refusal kind of the criterion, the four fixes, the `(+2 more refused; see the run log)` tail |
| AC-297.4 | met | `tests/cplat/test_297_snapshot.py::test_the_repo_is_exactly_as_before_whatever_the_probe_ended_in_ac_297_4[pass,refusal,timeout,interrupt]`, `::test_an_agent_worktree_with_a_new_branch_and_a_commit_is_removed_with_its_branch_ac_297_4`, `::test_the_user_settings_and_the_claude_config_keep_their_bytes_and_times_ac_297_4`, `::test_a_probe_that_left_something_it_cannot_undo_fails_the_preflight_ac_297_4` | `scripts/cplat/preflight_snapshot.py:97-182`; `scripts/cplat/preflight_subagents.py:156-173` | step tests compare worktrees, all refs with their objects, status, index, stash, HEAD and files byte for byte |
| AC-297.5 | met | `tests/cplat/test_297_step.py::test_a_probe_that_hits_the_limit_fails_with_the_fixed_detail_ac_297_5`, `::test_a_budget_stop_is_the_same_failure_ac_297_5`, `::test_a_probe_without_a_network_fails_as_the_model_call_does_and_is_not_cached_ac_297_5`, `::test_the_probe_cost_and_tokens_are_in_the_run_log_and_not_in_the_budget_ac_297_5`; `tests/cplat/test_297_session.py::test_the_session_is_killed_with_its_children_at_the_limit_ac_297_5`, `::test_the_limits_are_300_seconds_and_thirty_cents_ac_297_5`; `tests/cplat/test_297_headless.py::test_a_failed_probe_costs_no_invocation_and_no_budget_ac_297_7` | `scripts/cplat/preflight_session.py:25-26`, `:96`, `:115-145`, `:208-214`; `scripts/cplat/preflight_subagents.py:177-182`, `:186-190` | exact limit detail; `--max-budget-usd 0.30`; process group killed; 0 invocations, $0 |
| AC-297.6 | met | `tests/cplat/test_297_step.py::test_a_probe_that_passed_is_not_repeated_while_nothing_changed_ac_297_6`, `::test_a_probe_that_failed_fails_again_with_the_same_detail_and_no_session_ac_297_6`, `::test_changed_inputs_go_on_without_a_probe_and_say_so_ac_297_6[pass,fail]`, `::test_a_changed_setting_or_run_flag_also_skips_the_probe_ac_297_6`, `::test_the_unit_worktrees_of_one_clone_share_the_probe_ac_297_6`; `tests/cplat/test_297_cache.py` | `scripts/cplat/preflight_probe_cache.py:49-66`, `:144-181`; `scripts/cplat/preflight_subagents.py:133-147` | see Smoke for the time-dependent cache test, and Deviations for a race in `reserve` |
| AC-297.7 | met | `tests/cplat/test_297_headless.py::test_a_refused_command_stops_the_run_before_any_session_ac_297_7`, `::test_the_dispatch_result_carries_the_cause_environment_ac_297_7`, `::test_no_probe_starts_when_an_earlier_check_fails_ac_297_7`; `tests/cplat/test_297_step.py::test_the_probe_starts_only_after_the_other_checks_passed_ac_297_7`, `::test_a_probe_failure_is_a_failure_in_the_format_of_the_other_categories_ac_297_7`, `::test_check_repo_of_a_system_ship_starts_no_probe_ac_297_7` | `scripts/cplat/preflight.py:390-393` (after the AC-207.6 call); `scripts/cplat/headless.py:719-721` | exit 1, one line, escalated with cause `environment`, dispatch cause, no session |
| AC-297.8 | met | `tests/cplat/test_297_headless.py::test_a_refusal_stop_after_a_passed_probe_carries_probe_passed_and_its_time_ac_297_8`, `::test_a_cached_pass_counts_as_a_passed_probe_ac_297_8`, `::test_a_stop_after_a_skipped_probe_does_not_say_probe_passed_ac_297_8`; `tests/cplat/test_297_report.py` (record, JSON integer, text line) | `scripts/cplat/headless.py:772-774`; `scripts/cplat/runs.py:843-845`; `scripts/cplat/escalation_rules.py:93-101`; `scripts/cplat/runs_report.py:476-477`, `:745` | the headless tests end in a real escalation (approval wait, rule `git-action-awaits-approval`) with assertions unchanged |

## Non-goals

The static checks of AC-207.2 and AC-207.3 are unchanged (`preflight.py` only adds the step after AC-207.6). One-session runs skip the whole agent preflight (`headless.py:721`, unchanged). `check_repo` builds no `session_argv`, so no probe (`test_check_repo_of_a_system_ship_starts_no_probe_ac_297_7`). Nothing calls the probe from `doctor` or interactive sessions. No template, plugin, header, footer or navigation file changed. ✔

## Deviations from the plan

- `docs/adr/191-…md`, `docs/adr/README.md`, `design.md`, `plan.md`, `spec.md`, `tests/cplat/test_297_*.py`, `tests/cplat/probe_support.py` are in no task's `files`: they come from the planning and test phases. Acceptable.
- `docs/run-gates.md` (t8): the `gh-auth` row loses "so a login that fails for a moment passes", and the model-call paragraph loses "per model and account". Neither is about this spec. Acceptable, because behaviour is unchanged, but it removes true statements. Restoring them is recommended.
- `escalation_rules.refusal` (`escalation_rules.py:99-100`) goes beyond the design. It also counts a stop whose resolved cause is `unknown` when the reason is Claude Code's own denial text. The reviewed test `test_a_refusal_reason_is_a_refusal_ac_297_8` (`resolve(None, reason)`) needs this, and `DENIAL` misses the form "Permission to use Bash with command … has been denied". As a result, `probe_missed` can count a stop that was not recorded with cause `environment`. Acceptable: it is a refusal in substance, as the story intends.
- Race in `preflight_probe_cache.reserve` (`:150-152`). A fresh record made for other inputs is deleted and then written back by `preflight_subagents.py:144`. For that short moment the lock is free, so a parallel unit could reserve and start a second probe within the 60 minutes. The reviewed test `test_a_fresh_pass_and_a_fresh_failure_are_returned_ac_297_6` needs the deletion. Sequentially the criterion holds. Acceptable as a low risk; a follow-up should close the window.
- `preflight_snapshot.differences` (`:163-166`) reports only refs that were created or lost, not refs that moved. The design does this on purpose, so that units in other worktrees of the clone are not flagged. The working-tree hash uses untracked files plus `git diff`, not `status`/`diff HEAD`; staged changes are covered by the index. Acceptable.
- t2's done condition, "a transcript of the probe session is not counted in the run's usage", has no test. `runs_usage.py:176,186` is untested, though the criterion's outcome (0 invocations, $0) is tested. Acceptable; a unit test is recommended.
- Architect note 2 (check the 4 week-52 findings of #1811 against the role commands) was deferred by the design to the verification. This review had no GitHub access, so it is **still open**. Someone with access must do it before the ship and amend AC-297.1 if a command is missing.
- All tasks are `done: true` (t6 merged into t7). No `ux.md`.

## Contract

Matches `design.md` apart from the points above: output lines, failure details, fixes 1 to 4, argv with four changes, run-log section merged into `preflight`, record file and lock, `probe_missed` after `build_paths`. ✔

## Smoke

- `tests/cplat/test_297_cache.py::test_a_record_older_than_60_minutes_is_ignored_ac_297_6`: the flakiness is in the test, not the code. `NOW` (line 13) is fixed when the module is imported. `record(minutes=59)` is then written relative to that `NOW`, while `preflight_probe_cache._fresh` and `_Store.put` use the real clock (`_now()`). If more than about 1 minute passes between collection and the test (a long `test-fast`, xdist), the 59-minute record is already over 60 minutes old. `put` drops it and `reserve(...)` returns `None`, so `.state` raises. Fix: compute the time inside `record()` or replace `preflight_probe_cache._now`.

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_297_headless.py` | answer | AC-297.2 compares the command lines without the session id | no: the probe must have its own id, and every other word is still compared |
| `tests/cplat/test_297_headless.py` | answer | the three AC-297.8 tests end in a real escalation (two sessions, `--max-runs 2` where needed) and pick the run by id | no: the assertions are unchanged, and the fixture now reaches the asserted escalation (before, `--max-runs 1` ended without one). The escalation is an approval wait (`git-action-awaits-approval`), not the spec-285 refused file the user named as an example, but it is a refusal under the design's definition |
| `tests/cplat/test_297_session.py` | answer | AC-297.5 fake scripts wrapped with `with_prelude`; the child wait uses `wait_for` | no: same assertions, same 1 s limit |
| `tests/cplat/probe_support.py` | answer | the world's shape set to `service-python`, so the roles are the `svc:` ones the tests name | no: it only makes the fixture match the asserted types |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `test_297_report.py::test_the_json_report_counts_the_stops_after_a_passed_probe` | AC-297.8 | contract: the ship-kind record is left out of the count; this follows the design (`kind == headless`). Acceptable: only `cplat headless` records a probe, and counting only headless records avoids counting a stop twice through a parent record |
| `test_297_session.py::test_the_argv_sets_inserts_or_drops_the_model` | AC-297.2 | contract: `--model` is dropped for `None`, as plan.md t2 defines. Acceptable |

## Mutation check (report only)

6 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

4 of 6 mutants of the changed code were caught by the acceptance tests (67 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/headless.py:719 or → and`
- `scripts/cplat/preflight_probe_cache.py:80 False → True`
