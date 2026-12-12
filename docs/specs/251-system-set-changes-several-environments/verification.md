# Verification — 251 system set changes several environments in one PR

**Result:** pass
**Commit:** d9fc8d63 · **Base:** 84b496e~1 (feature commits only) · **Trace:** 7/7 criteria named by tests · cycle 2 (since cycle 1, only `tests/cplat/test_251_system_set_environments.py` changed)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-251.1 | met | `tests/cplat/test_251_system_set_environments.py::test_several_groups_change_every_environment_render_once_and_open_one_pr_ac_251_1`, `::test_a_key_applies_to_the_environment_before_it_not_to_the_next_one_ac_251_1`, `::test_dry_run_with_several_groups_writes_nothing_and_plans_each_key_ac_251_1` | `scripts/cplat/systemset.py:146` (`parse`, `_Env`/`_Key` actions), `scripts/cplat/systemset.py:289` (one render), `scripts/cplat/systemset.py:299` (one branch) | asserts all three environments in `system.yaml`, `len(renders) == 1`, one PR on `system/set-staging-prod-dev` |
| AC-251.2 | met | `::test_one_env_keeps_branch_title_body_and_json_keys_ac_251_2`, `::test_one_env_text_report_has_no_wait_hint_ac_251_2`, `::test_one_env_still_takes_a_key_before_its_env_ac_251_2`; `tests/cplat/test_envwait_multi_env.py::test_one_env_keeps_todays_lines` | `scripts/cplat/systemset.py:306` (one-group PR unchanged), `scripts/cplat/systemset.py:178` (fixed key order for one group) | exact branch, title and body; no new JSON keys; the existing `test_system_set.py` suite still passes (test-fast 2265 passed) |
| AC-251.3 | met | `::test_a_failing_group_changes_nothing_and_names_its_key_ac_251_3` (7 cases: unknown env, bad value, dev promote, bad placeholder, group without key, same env twice, key before the first `--env`) | `scripts/cplat/systemset.py:156` (`check_group`, runs for every group before `require_clean`) | asserts exit 1, the key words in the error, unchanged files, no PR, clean `git status` |
| AC-251.4 | met | `::test_the_long_title_falls_back_to_the_environments_ac_251_4`, `::test_a_title_that_fits_lists_each_environments_keys_ac_251_4`, `::test_the_title_is_never_over_72_characters_ac_251_4`, `::test_the_body_lists_each_environment_with_its_changed_keys_ac_251_4`, `::test_json_reports_changed_and_the_keys_per_environment_ac_251_4` | `scripts/cplat/systemset.py:224` (`pr_title`), `scripts/cplat/systemset.py:256` (`environments` JSON), body at `:300` | exact title strings, body items in order, `changed` and per-environment `keys` |
| AC-251.5 | met | `::test_two_app_environments_share_one_wait_command_ac_251_5`, `::test_json_joins_two_app_environments_in_one_wait_command_ac_251_5` (new, `gitops_two_apps` fixture: api runs in dev and staging), `::test_the_report_names_one_wait_and_the_environments_that_need_none_ac_251_5`, `::test_json_names_the_wait_command_and_the_environments_without_one_ac_251_5`, `::test_no_app_anywhere_means_no_wait_command_ac_251_5`, `::test_runs_apps_says_which_environments_run_an_app_ac_251_5` | `scripts/cplat/systemset.py:215` (`wait_hint`, `:220` joins one `--env` per app-running environment), `scripts/cplat/systemset.py:315`, `scripts/cplat/envwait.py:239` (`runs_apps`) | the new tests check that the fixture really runs an app in staging (`runs_apps(m, "staging") is True`), then assert the exact command `cplat system wait --env staging --env dev --refresh`, that it appears once, `prod runs no app: it needs no wait` with no such line for staging, and JSON `wait`/`no_wait == ["prod"]`. A bug that kept only the first environment now fails. The cycle-1 TEST LOOSER finding is fixed |
| AC-251.6 | met | `::test_one_wait_for_several_environments_ends_in_one_ready_ac_251_6`, `::test_progress_lines_carry_the_environment_of_the_app_ac_251_6`, `::test_an_environment_without_an_app_is_reported_and_not_waited_for_ac_251_6`, `::test_the_timeout_names_the_environment_of_every_app_not_ready_ac_251_6`, `::test_the_timeout_shares_one_deadline_across_environments_ac_251_6`, `::test_a_red_app_ends_the_wait_naming_its_environment_ac_251_6`, plus the refusal tests; `test_envwait_multi_env.py::test_two_contexts_share_one_deadline` | `scripts/cplat/envwait.py:820` (`systems_wait`), `:838` (no-app line), `:762` (env prefix), `:864`/`:866` (one result line), `:917` | one READY, one fetch, env-prefixed progress lines, TIMEOUT names only the late environment, deadline 60 to 70 s across both environments |
| AC-251.7 | met | `::test_the_command_makes_one_set_call_with_a_group_per_environment_and_one_wait_ac_251_7` | `plugins/system/commands/set.md` (code block, step 1 rule, step 3 wait), `docs/rules/plugins/system/commands/set.yml` R7 | a prompt criterion; the test checks the coordinator's copied lines show the group form, one wait with several `--env`, after the merge |

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_251_system_set_environments.py` | AC-251.5: no test put two app-running environments into the wait hint (commit d9fc8d63 adds a `gitops_two_apps` fixture and two tests) | yes: the exact two-environment command from the criterion, once, plus the per-environment "needs no wait" line, in text and JSON. The change only adds assertions; no existing assertion was loosened |

## Non-goals

No new keys or values for `system set`, no component or resource changes, no promotion path touched. No template-owned layout touched.

## Deviations from the plan

- `tests/cplat/test_251_system_set_environments.py` is in no task's `files`: it is the frozen acceptance test file, written before the build and tightened in d9fc8d63. Acceptable.
- `spec.md` status line changed (`building`): part of the spec lifecycle, not code. Acceptable.
- Every task has `done: true`. No other file lies outside the plan's tasks.

## Contract

Matches `design.md`: group syntax, error messages and order, branch, title fallbacks, body, `environments`/`wait`/`no_wait` JSON, `targets_of`/`runs_apps` signatures, `system wait` multi-environment result lines and one deadline. One-group paths in both commands keep today's output.

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
