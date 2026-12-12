# Verification — 250 Prod resources exist before their users arrive

**Result:** pass
**Commit:** 494e65f9 · **Base:** 3245bec6^ · **Trace:** 6/6 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-250.1 | met | `tests/cplat/test_250_backup_before_users.py::test_a_database_backup_where_no_component_runs_renders_the_database_ac_250_1`, `::test_a_database_backup_where_no_component_runs_renders_its_bucket_and_chain_ac_250_1`, `::test_the_apps_credentials_are_wired_to_no_component_overlay_ac_250_1`, `::test_an_environment_backup_target_and_a_database_backup_render_together_ac_250_1` | `templates/gitops-app/scripts/render.py:2051` (`backup_databases`), `:2063` (`backup_buckets` without `uses_in`), `:2071` (`addons_in`), `:2086` (`resource_instances`); byte copy in `templates/cluster-gitops/scripts/system_render.py` (no diff to `render.py`) | Tests compare `addons/prod/orders-db/`, `addons/prod/backups/`, `operators/` and the addons ApplicationSet byte for byte with a running consumer, and assert no `overlays/prod/` file and no overlay that reads `shop-orders-db-app` |
| AC-250.2 | met | `tests/cplat/test_250_wait_times.py::test_the_wait_after_the_backup_pr_waits_for_the_addon_apps_ac_250_2`, `::test_the_wait_after_the_backup_pr_is_not_ready_while_an_addon_is_missing_ac_250_2`; `tests/cplat/test_250_backup_before_users.py::test_the_model_lists_the_backup_only_database_and_its_bucket_ac_250_2`, `::test_the_model_and_the_renderer_list_the_same_instances_ac_250_2`, `::test_model_json_lists_the_backup_only_instance_as_model_show_does_ac_250_2` | `scripts/cplat/model.py:744` (`has_instance`), `:758`, `:764`; `render.py` `model_document` `has_instance` (`:4238`) | The wait test asserts `READY: 2 app(s) in staging` with both addon apps; it uses staging in the spec 143 world instead of journey 41's prod, the same code path (env is a parameter) |
| AC-250.3 | met | `tests/cplat/test_250_backup_before_users.py::test_adding_the_component_to_prod_changes_no_addon_file_ac_250_3` | `render.py:2071` (addon set independent of consumers once the backup exists); `database_cluster` and `bucket_files` untouched | Test asserts every `addons/prod/` file and the addons ApplicationSet unchanged and only overlays added; the addon apps are therefore already healthy (0 s) in the promotion wait. The 90 s bound is measured in a recorded journey by assumption A3 and design decision 4, not in CI: still to be measured |
| AC-250.4 | met | `tests/cplat/test_250_backup_before_users.py::test_off_on_a_backup_only_instance_is_refused_with_the_line_and_hint_ac_250_4`, `::test_off_dry_run_on_a_backup_only_instance_is_refused_too_ac_250_4` | `scripts/cplat/dbbackupset.py:88` | Exact error line and hint of design.md, exit 1, no file written, with and without `--dry-run`. `--off` with a consumer is covered by the existing spec 187 tests (green); `resource remove` is not changed in the diff |
| AC-250.5 | met | `tests/cplat/test_250_wait_times.py::test_ready_at_the_first_poll_names_every_app_with_0s_ac_250_5`, `::test_the_seconds_run_from_the_start_of_the_wait_to_the_poll_that_turned_the_app_healthy_ac_250_5`, `::test_an_app_that_left_healthy_counts_from_its_last_turn_ac_250_5`, `::test_the_apps_are_ordered_by_seconds_then_name_ac_250_5`, `::test_a_timeout_names_the_apps_that_were_not_healthy_and_keeps_the_hint_last_ac_250_5`, `::test_a_red_app_ends_with_times_too_ac_250_5`, `::test_inside_a_run_the_wait_entry_keeps_the_seconds_ac_250_5`, `::test_outside_a_run_the_own_run_keeps_the_seconds_and_null_for_a_sick_app_ac_250_5`, `::test_note_apps_merges_into_the_innermost_record_and_later_values_win_ac_250_5`, `::test_a_wait_that_noted_no_app_has_no_apps_key_ac_250_5` | `scripts/cplat/envwait.py:723` (`_times`), `:743-749` (`ended`), `:759-761` (per-poll `since`), every return wrapped; `scripts/cplat/waits.py:158-173` (`note_apps`, `_add_wait`), `:183-199` (`record`) | Exact `TIMES:` lines for READY, RED and TIMEOUT, seconds from the clock, ordering, run record inside a parent run (`product-ship`) and in an own `wait` run. No test runs `system ship land` / `next --wait` (accepted in test review, see below); they reach the same `waits.record` |
| AC-250.6 | met | `tests/cplat/test_250_backup_before_users.py::test_a_database_without_backup_and_consumer_renders_nothing_ac_250_6`, `::test_a_backup_in_another_environment_does_not_create_the_instance_here_ac_250_6`, `::test_the_model_has_no_instance_for_a_database_without_backup_and_consumer_ac_250_6` | `render.py:2051` (only instances with `backup`); `model.py:744` | |

## Non-goals

Only in-cluster databases with a `backup` gain an instance without a consumer (`backup_databases`). Other declared resources are not provisioned ahead. The system ship, the backup chain, restore and discard are unchanged. Nothing is applied outside git. No template-owned layout changed. ✔

## Deviations from the plan

- `tests/cplat/test_143_envwait.py`, `test_867_pod_failfast.py`, `test_child_app_pods_883.py`, `test_db_pull_visible_925.py`, `test_healthy_hides_pods_937.py`, `test_wait_pending_892_902.py` changed but are in no task's `files`. Each change is one line that accepts the new `TIMES:` line after the verdict. The assertions are unchanged. Acceptable: the contract adds that line.
- `spec.md` changed during the build: status `building`, and the `(guard)` label dropped from AC-250.4, with `plan.md` `spec_hash` updated. The wording of the criterion is the same. Acceptable.
- All tasks t1–t4 are `done: true`. `system_render.py` is a byte copy of `render.py`. ✔

## Contract

Matches `design.md`: `backup_databases` signature and rule, the `--off` error line and hint, the `TIMES:` format (healthy apps by seconds then name, then `not healthy`, shared apps left out, `none` when empty), `note_apps`, and `apps` in both wait entries, left out when no app was noted. ✔

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_250_backup_before_users.py` | AC-250.4 | criterion: "--off with a running consumer works as before" passes today, so it cannot be a red test (covered by the existing spec 187 tests) |
| `tests/cplat/test_250_backup_before_users.py` | AC-250.4 | criterion: "resource remove keeps its rules" is a regression guard (no change to `resource remove` in the diff) |
| `tests/cplat/test_250_wait_times.py` | AC-250.5 | criterion: no test for the run records of `system ship land` or `next --wait`; thinner coverage accepted |

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
