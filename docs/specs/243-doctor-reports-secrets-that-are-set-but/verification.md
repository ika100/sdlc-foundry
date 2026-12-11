# Verification — 243 Doctor reports secrets that are set but never reach CI

**Result:** pass
**Commit:** 5f8d7c2f · **Base:** d53f7336 (spec 243 range judged: 113d4964..1a8facee; the merge of origin/main touched no spec 243 file) · **Trace:** 7/7 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-243.1 | met | `tests/cplat/test_243_delivery_ci.py::test_one_line_per_needed_name_from_the_booleans`, `::test_no_secret_value_reaches_a_line`, `::test_tokens_check_prints_the_run_store_lines_before_the_token_lines`, `::test_every_template_workflow_passes_a_boolean_per_needed_name_on_its_job`, `::test_the_run_store_workflow_reports_its_secrets_and_asks_for_the_run_store_scope` | `scripts/cplat/delivery.py:17`, `scripts/cplat/tokens.py:348`, `scripts/cplat/tokens.py:378`, `templates/*/.github/workflows/tokens.yml` (job `env:`), `scripts/cplat/assets/workflows/cplat-tokens.yml:15` | Exact line lists asserted per scope; a test value set in the env appears in neither `report()` nor `tokens check` stdout/stderr. Workflows pass `secrets.X != ''` booleans only, so no value enters the step. The delivery code stores nothing beyond the log lines. |
| AC-243.2 | met | `tests/cplat/test_243_doctor_delivery.py::test_a_secret_the_last_run_did_not_deliver_fails_with_the_fix`, `::test_not_delivered_fails_wherever_the_api_lists_the_secret`, `::test_a_run_of_exactly_seven_days_still_counts`, `::test_a_variable_the_last_run_did_not_deliver_fails_with_the_variable_fix` | `scripts/cplat/doctor_delivery.py:177`, `:114` (fix), `:170` (7-day freshness), `scripts/cplat/doctor.py:1151` | Exact detail and fix strings asserted; repo, environment and organization listings each covered. |
| AC-243.3 | met | `tests/cplat/test_243_doctor_delivery.py::test_a_delivered_secret_is_ok`, `::test_a_delivered_variable_says_variable`, `::test_an_organization_secret_the_run_saw_is_ok_even_on_a_free_private_repo` | `scripts/cplat/doctor_delivery.py:179`, `scripts/cplat/doctor.py:1144` | Exact row and `delivery` key asserted. See the note on `run_checks` below. |
| AC-243.4 | met | `tests/cplat/test_243_doctor_delivery.py::test_an_organization_secret_on_a_free_private_repo_fails_without_a_run`, `::test_an_old_run_result_does_not_stop_the_free_plan_verdict`, `::test_the_free_plan_verdict_needs_all_of_its_conditions` | `scripts/cplat/doctor_delivery.py:181`, `:155` | Exact detail and fix; public repo, paid plan and also-repo-secret each fall back to WARN. |
| AC-243.5 | met | `tests/cplat/test_243_doctor_delivery.py::test_never_run_warns_with_the_workflow_run_command`, `::test_an_older_run_names_its_date`, `::test_an_unreadable_log_counts_as_no_result`, `::test_an_unknown_plan_is_not_assumed_free`, `::test_a_repo_without_the_delivery_workflow_is_told_to_update`, `::test_the_run_store_fix_replaces_the_asset_when_its_workflow_has_no_delivery_line`, `::test_the_doctor_reads_one_run_and_one_log_per_holder_and_starts_nothing` | `scripts/cplat/doctor_delivery.py:184`, `:188`, `:196` | `since <date>` vs `never`, the `/platform:update` and run-store fixes, and the no-`gh` guard (no workflow run started) all asserted. |
| AC-243.6 | met | `tests/cplat/test_243_console_banner.py::test_the_banner_names_each_failing_or_warning_delivery_row_with_the_doctors_text`, `::test_the_page_banner_renders_detail_and_fix_with_the_delivery_heading`, `::test_a_mixed_banner_keeps_the_old_heading_and_the_missing_wording_for_prerequisites`, `::test_the_live_banner_script_renders_detail_entries_too` | `scripts/cplat/console/sources.py:161`, `scripts/cplat/console/layout.py:71`, `scripts/cplat/console/static/console.js:540` | Banner entries carry the doctor row's own name, detail and fix; OK delivery rows are excluded. The JS test is a text check of `console.js` (no browser run). |
| AC-243.7 | met | `tests/cplat/test_243_doctor_delivery.py::test_the_existing_checks_keep_their_rows_for_a_repo_that_does_not_need_the_secret`, plus `::test_a_name_no_list_holds_keeps_its_old_row`, `::test_a_secret_the_repo_does_not_need_gets_no_delivery_row`, `::test_a_library_without_a_tokens_workflow_keeps_its_row` | `scripts/cplat/secret_needs.py:49`, `scripts/cplat/doctor_delivery.py:233`, `scripts/cplat/doctor.py:970`, `:1016`, `:1038` | Unset or unneeded names leave the row list unchanged (asserted by equality). |

Note: no test runs through `doctor.run_checks`. The wiring (`doctor.py:1151`) and the guard that keeps `_with_token_issues` from overwriting the detail of an OK delivery row with the no-expiry warning (`doctor.py:1144`) are checked in the code only. I recommend a follow-up test. It does not change a verdict: the acceptance tests assert the stated rows on `doctor_delivery.apply`, which design.md names as the contract's entry point.

## Non-goals

No token validity check, no setting, copying or moving of secrets, no GitHub App work, no org-wide settings check. `NVD_API_KEY` is ignored (`parse_log` keeps only registry names, `delivery.py:36`). No template-owned layout (header, footer, navigation) changed. ✔

## Deviations from the plan

- `tests/cplat/support_243.py` and `tests/cplat/test_243_*.py` are in no task's `files`. Acceptable: they are the frozen acceptance tests, written before the tasks.
- `secret_needs.shape()` prefers the declared shape over `detect-shape.sh`, so `check_service_repos_token` and `check_alerts_token` now use it too. Acceptable: this is the plan's t1 note, and the declared shape is authoritative.
- Every task has `done: true`. The contract matches design.md (seams, row table, fixes, `delivery` key, banner shape). No `ux.md`.

## Contract

Matches `design.md`. ✔

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_243_doctor_delivery.py` | assertions kept | `CPLAT_RUNS_REPO` was set before `Seams(...)`, which clears it, so no run store was configured. The `setenv` moved after `Seams` (commit 7f9abdad), assertions unchanged | no: the test now reaches the run-store behaviour it asserts; before, it could not pass at all |

## Unresolved test-review findings

None. The test review raised 2 findings (design 1, criterion 1), both resolved in 8ab73e57.

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
