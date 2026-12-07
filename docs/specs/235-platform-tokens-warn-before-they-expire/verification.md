# Verification — 235 Platform tokens warn before they expire and name themselves on a 401

**Result:** pass
**Commit:** 64974995 · **Base:** ca0c125e · **Trace:** 8/8 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-235.1 | met | `tests/cplat/test_235_templates.py::test_the_template_runs_the_token_check_daily_at_0500_and_by_hand`, `::test_the_template_passes_exactly_the_secrets_it_holds`, `::test_every_holder_has_the_same_token_check_script`, `::test_the_token_files_are_not_project_owned_so_platform_update_delivers_them`, `::test_token_check_sh_runs_cplat_tokens_check_for_each_secret`, `::test_the_run_store_asset_checks_the_retro_token_daily`, `::test_runs_init_adds_the_token_workflow_to_a_new_store`, `::test_runs_init_leaves_an_existing_token_workflow_alone`; `tests/cplat/test_235_check.py::test_one_request_per_secret_against_the_repo_the_token_must_reach`, `::test_the_gitops_token_is_checked_against_the_first_gitops_app`, `::test_the_systems_token_is_checked_against_the_first_system_by_name`, `::test_the_retro_token_is_checked_against_the_run_store_itself`, `::test_a_secret_that_is_not_set_is_skipped_with_a_notice_and_files_nothing` | `templates/*/.github/workflows/tokens.yml` (cron `0 5 * * *` + `workflow_dispatch`), `templates/gitops-app/scripts/token-check.sh:28`, `scripts/cplat/retro_setup.py:34-42`, `scripts/cplat/assets/workflows/cplat-tokens.yml`, `scripts/cplat/tokens.py:97` (registry/targets), `:293-307` (skip notice, one probe per secret) | the eight holder templates (gitops-app, cluster-gitops, six component shapes) and the run store; files are not in `_skip_if_exists`, so `/platform:update` delivers them |
| AC-235.2 | met | `test_235_check.py::test_a_token_that_expires_in_14_days_gets_one_issue_and_a_green_run`, `::test_a_token_that_expires_in_15_days_files_nothing`, `::test_a_token_that_expires_today_or_yesterday_is_expiring`, `::test_the_probe_reads_the_expiry_header_as_a_utc_date`, `::test_no_expiry_header_means_no_expiry` | `scripts/cplat/tokens.py:140` (header), `:185` (classify, `<= 14`), `:198` (title), `:265-267` (create), `:316` (exit stays 0) | boundary 14 vs 15 days asserted; exact title and exit 0 |
| AC-235.3 | met | `test_235_check.py::test_a_rejected_token_gets_an_issue_at_once_and_a_red_run[401/403]`, `::test_a_rejection_wins_over_an_expiry_date`, `::test_an_unknown_answer_changes_nothing` (rate-limited 403/429), `::test_the_probe_marks_a_rate_limited_403` | `scripts/cplat/tokens.py:171` (rate limit), `:187` (rejected first), `:318-320` (exit 1) | |
| AC-235.4 | met | `test_235_check.py::test_the_same_problem_twice_files_one_issue_and_no_comment`, `::test_the_title_and_body_follow_the_current_state_and_a_changed_state_gets_one_comment`, `::test_rejected_to_expiring_is_a_state_change_with_one_comment`, `::test_an_unchanged_state_updates_the_seen_time_but_adds_no_comment`, `::test_each_issue_carries_the_signature_of_repo_and_secret_and_the_label`, `::test_the_signature_differs_by_repo`, `::test_several_open_issues_keep_the_oldest_and_close_the_others` | `scripts/cplat/tokens.py:251-278` (reconcile), `:221` (signature line), `scripts/cplat/autoissue.py:31,48,362` (kind `token`, label, `GhTracker.edit`) | no `triage` label asserted |
| AC-235.5 | met | `test_235_check.py::test_a_renewed_token_comments_once_and_closes_the_issue[none/30/15 days]`, `::test_an_expiring_token_issue_is_closed_by_a_renewal_too`, `::test_a_still_expiring_token_is_not_closed` | `scripts/cplat/tokens.py:257-264` | exact comment texts for both forms |
| AC-235.6 | met | `test_235_check.py::test_the_issue_names_the_secret_repo_state_needs_and_the_command`, `::test_a_rejected_issue_names_the_status_and_when_it_was_seen`, `::test_every_secrets_issue_has_its_own_needs_and_command`, `::test_no_token_value_or_part_of_one_is_written_anywhere`, `::test_a_probe_error_text_never_leaks_the_token`; `test_235_read_side.py::test_the_fix_text_keeps_todays_wording` | `scripts/cplat/tokens.py:204-221` (body from names/dates/status only), `:109-114` (needs/fix shared with doctor) | 9-character sliding window over every title, body, comment, edit and log line |
| AC-235.7 | met | `tests/cplat/test_235_read_side.py::test_a_rejected_token_is_a_failing_row_with_the_issue_and_the_fix`, `::test_an_expiring_token_is_a_warning_row`, `::test_a_set_secret_without_an_open_issue_says_so`, `::test_the_real_gitops_token_row_gets_the_ok_text_when_the_list_was_read`, `::test_the_holder_of_a_platform_repo_is_the_run_store_and_cplat_tokens_yml`, `::test_an_expiring_token_is_shown_in_the_first_group_with_its_fix`, `::test_a_token_comes_before_specs_issues_and_a_release`, `::test_a_token_and_a_stopped_run_share_the_first_group_oldest_first`, `::test_a_token_and_a_reached_budget_share_the_first_group`, `::test_a_notified_token_shows_its_age`, `::test_the_also_waiting_line_names_platform_tokens_to_renew`; the rest of the group order (specs, issues, release) stays covered by `tests/cplat/test_192_screen.py` | `scripts/cplat/doctor.py:1027` (rows FAIL/WARN with URL and `tokens.fix`), `:1052` (first, OK text), `scripts/cplat/tokens.py:368` (holder: run store for the platform repo), `scripts/cplat/nextstate.py:63,407`, `scripts/cplat/nextscreen.py:191-199,238,417`, `scripts/cplat/nextquestions.py:223` | the Fix/Your-part matches join wrapped lines, as the user approved (spec Assumptions, stop 235.2). Doctor has a `secret <S>` presence row only for GITOPS_TOKEN, SERVICE_REPOS_READ_TOKEN and ALERTS_TOKEN, so `set; no expiry warning open` shows for those; SYSTEMS_TOKEN and RETRO_GH_TOKEN have no presence row to relabel (the AC adds no presence check), and their issue rows do appear |
| AC-235.8 | met | `test_235_templates.py::test_pin_dev_names_the_secret_on_a_401_and_keeps_the_exit_status[6 shapes]`, `::test_pin_dev_prints_no_line_for_another_failure_and_the_same_status`, `::test_the_service_ref_check_names_the_secret_on_a_401`, `::test_the_contract_pins_check_names_the_secret_once_on_a_401`, `::test_the_systems_check_names_the_secret_once_per_run_on_a_401`; `tests/cplat/test_235_401_platform.py::test_the_alert_poll_names_the_secret_once_when_a_service_repo_rejects_it`, `::test_the_alert_poll_keeps_its_exit_status_with_and_without_the_line`, `::test_the_retro_names_the_secret_on_a_401_and_still_fails` | `templates/service-*/.github/workflows/ci.yml` and `templates/web-nextjs/.github/workflows/ci.yml` (pin-dev, about line 370), `templates/gitops-app/scripts/check-service-crds.py:133,156`, `check-contract-pins.py:159,182`, `templates/cluster-gitops/scripts/check.py:267`, `scripts/cplat/alerts.py:144,154`, `scripts/cplat/retro.py:270-275` | exactly one line asserted per step; the exit status is compared with the run without the line |

## Non-goals

None of the excluded work was added: no GitHub App, no automatic renewal, one request per secret only, no non-GitHub credentials, no local `gh` login check, no other notification channel (the token items are a separate `nextstate` source; `needs`, the console and the dispatcher are unchanged). No template-owned layout was changed. ✔

## Deviations from the plan

- `docs/adr/145-platform-tokens-checked-by-their-holder.md` and `docs/adr/README.md`: in no task's `files`, but the design names this ADR. Acceptable.
- `tests/cplat/test_retro_setup.py`: changed for the second put `runs init` now makes (AC-235.1 asks for it); the code it tests is unchanged. Acceptable.
- Contract: the SERVICE_REPOS_READ_TOKEN and ALERTS_TOKEN doctor fixes still come from `doctor.SERVICE_REPOS_TOKEN_FIX`/`ALERTS_TOKEN_FIX` (`scripts/cplat/doctor.py:915,939`), not from `tokens.fix` as the design says. The wording is the same (`test_the_fix_text_keeps_todays_wording`). Acceptable, but the text now exists twice.
- Cosmetic: `scripts/cplat/retro.py:279` reads `ap =argparse...` (missing space). Acceptable.
- Spec 192 already marks AC-192.3 `superseded by AC-235.7` with a Changelog line (`docs/specs/192-the-delivery-process-guides-the-person/spec.md:75,172`). ✔
- All tasks t1–t6 are `done: true`; `ux.md` does not exist.

## Contract

Matches `design.md` (registry, `cplat tokens check` lines and exit codes, probe/classification order, issue titles, body and signature, the next item shape, the 401 text). The one difference is the duplicated doctor fix text listed above. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_235_templates.py` | type-only change; definitions, assertions and ids unchanged (the approved `CPLAT_FEEDBACK_REPO` setenv at line 158 is from stop 235.1) | yes |
| `tests/cplat/test_235_read_side.py` | AC-235.7 Fix/Your-part matches join wrapped lines (user-approved, stop 235.2) | yes: same words, AC-192.9 80-column limit kept |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_235_read_side.py::test_the_also_waiting_line_names_platform_tokens_to_renew` | AC-235.7 | The `Also waiting` kind names are tested on a hand-built state, because tokens sit in the first group |
| `tests/cplat/test_235_read_side.py` (doctor OK-text tests) | AC-235.7 | The real producers of the SERVICE_REPOS_READ_TOKEN and ALERTS_TOKEN OK rows stay stubbed; a registry-driven test covers all five names |
| `tests/cplat/test_235_read_side.py::test_an_issue_without_a_secret_and_state_line_is_ignored` | AC-235.7 | `parse_issue` is tested through `open_issues` (the contract gives no signature) |

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
