# Verification — 265 Remote slots claim and report dispatcher units (amendment #1777)

**Result:** pass
**Commit:** 5c61d014 · **Base:** b715df51 · **Trace:** 16/16 criteria named by tests (missing: none)

Evidence: `cplat quiet test-fast` 4261 passed, 6 skipped; load run (`--repeat 3`) green; `cplat quiet ci` green; `cplat spec test-diff`: no acceptance test changed since the freeze (3c03b771). This build is the amendment of 2026-12-28 (AC-265.14 to AC-265.16). AC-265.1 to AC-265.13 were built and verified earlier (plan.v1.md, previous verification at d3502365). Their code is unchanged except the credential gate in `dispatch_build_claim._load`, which every remote build passes through. Their acceptance tests pass in this run.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-265.1 | met | `tests/cplat/test_265_claim.py::test_a_ready_fix_is_handed_out_as_a_claim_with_every_field_ac_265_1` and 6 more `_ac_265_1` tests | `scripts/cplat/dispatch_claim.py` (starter, `_hand_out`), `scripts/cplat/dispatch_claims.py` (`resume_commit`), `scripts/cplat/dispatch_view.py` | Unchanged since the previous verification. Passes in this run. |
| AC-265.2 | met | `tests/cplat/test_265_claim.py::test_with_nothing_ready_the_claim_is_null_with_a_reason_and_nothing_is_written_ac_265_2` and 5 more | `scripts/cplat/dispatch_claim.py` (`_reason`, policy as `start`) | Unchanged. Passes. |
| AC-265.12 | met | `tests/cplat/test_265_claim.py::test_a_declined_item_is_skipped_stays_ready_and_costs_nothing_ac_265_12` and 4 more; `tests/cplat/test_265_report.py::test_an_admission_value_must_be_presented_ac_265_12` | `scripts/cplat/dispatch_admission.py`, `scripts/cplat/dispatch_claim.py`, `scripts/cplat/dispatch_report_claim.py` | Unchanged. Passes. |
| AC-265.3 | met | `tests/cplat/test_265_build.py::test_the_build_runs_the_task_pushes_the_branch_stops_before_the_merge_and_writes_the_outcome_ac_265_3`, `::test_a_missing_credential_fails_naming_it_and_pushes_nothing_ac_265_3` and 8 more | `scripts/cplat/dispatch_build_claim.py:65` (`_load`: credentials, schema, malformed, sha), `:95` (`_clone`), `:134` (`_env`, `CPLAT_NO_MERGE`), `:146` (`_Pusher`), `:291` (`build`) | Credential refusal still exits 1 with no outcome. The changed gate is `scripts/cplat/unattended.py` `env_missing(host)`. |
| AC-265.4 | met | `tests/cplat/test_265_build.py::test_a_stopped_unit_resumes_on_a_fresh_slot_from_the_branch_alone_ac_265_4` | `scripts/cplat/dispatch_checkpoint.py`; `scripts/cplat/dispatch_build_claim.py:272` (`_after_clone`) | Unchanged. Passes. |
| AC-265.5 | met | `tests/cplat/test_265_remote_flow.py::test_an_answer_is_committed_with_sign_off_to_the_unit_branch_on_github_ac_265_5` and 4 more | `scripts/cplat/dispatch_answer.py` (`_answer_remote`) | Unchanged. The `escalation` need follows the person's decision of 2026-12-22. |
| AC-265.6 | met | `tests/cplat/test_265_build.py::test_a_usage_limit_ends_the_build_with_the_reset_time_and_the_branch_pushed_ac_265_6` and 2 more; `tests/cplat/test_265_usage_end.py` | `scripts/cplat/usagelimit.py`; `scripts/cplat/dispatch_build_claim.py:197` | Unchanged. Passes. |
| AC-265.13 | met | `tests/cplat/test_265_build.py::test_the_build_refuses_text_that_does_not_match_its_hash_and_never_reads_the_live_issue_ac_265_13` and 5 more | `scripts/cplat/dispatch_claim.py`; `scripts/cplat/dispatch_build_claim.py:88` | Unchanged. Passes. |
| AC-265.7 | met | `tests/cplat/test_265_report.py::test_the_report_books_usage_readings_and_run_records_and_frees_the_slot_ac_265_7` and 10 more | `scripts/cplat/dispatch_report_claim.py`, `scripts/cplat/dispatch_remote.py`, `scripts/cplat/dispatch_gate.py` | Unchanged. Passes. |
| AC-265.8 | met | `tests/cplat/test_265_report.py::test_a_report_that_does_not_fit_is_refused_and_changes_nothing_ac_265_8` and 7 more | `scripts/cplat/dispatch_remote.py` (`expire`, `_lost`), `scripts/cplat/dispatch_report_claim.py` | Unchanged. Passes. |
| AC-265.9 | met | `tests/cplat/test_265_claim.py::test_guard_local_units_and_the_two_json_outputs_are_as_before_when_no_claim_ran_ac_265_9`; the full `test-fast` suite | `scripts/cplat/unattended.py` (`start_missing`, `stored_gh_login` untouched) | The dispatcher's own checks do not change, and the full suite is green. |
| AC-265.10 | met | `tests/cplat/test_265_remote_flow.py::test_a_fix_unit_goes_through_two_machines_to_a_merged_pull_request_ac_265_10`, `::test_an_escalated_answered_unit_is_built_again_on_a_fresh_slot_and_merges_ac_265_10` | `scripts/cplat/dispatch.py` verbs `claim`, `build-claim`, `report-claim` | Unchanged. Passes through the new gate. |
| AC-265.11 | met | `tests/cplat/test_265_documents.py` (5 `_ac_265_11` tests) | `docs/JSON-OUTPUTS.md`, `scripts/cplat/json_outputs.py` | The claim and outcome schemas do not change: no credential field was added. |
| AC-265.14 | met | `tests/cplat/test_265_credentials.py::test_a_login_in_gh_config_dir_builds_the_claim_and_every_call_reads_it_ac_265_14`, `::test_a_token_replaced_in_the_folder_during_the_build_is_used_without_a_restart_ac_265_14` | `scripts/cplat/unattended.py` `gh_config_login` (host-level or `users.<user>` token, default folder never read), `env_missing(host)`; `scripts/cplat/dispatch_build_claim.py:66` (host = `GH_HOST` or github.com), `:73` (absolute `GH_CONFIG_DIR`), `:100`/`:104` (only the `!gh auth git-credential` helper, also in the clone's config), `:134` (`_env` passes the GitHub variables through unchanged) | The build reaches `ready-to-land` with the head pushed. The session and every gh call see no GitHub variable and `GH_CONFIG_DIR` set to the login folder. The clone's credential helper hands out `old-token` and then `new-token` after the folder is rewritten mid-session, with no restart. The test checks only that `pr create` runs without a variable, not the token it read. That suffices: gh itself reads the folder, and the code's part is passing the environment through. |
| AC-265.15 | met | `tests/cplat/test_265_credentials.py::test_a_variable_wins_over_the_login_and_one_line_says_so_ac_265_15` (GH_TOKEN, GITHUB_TOKEN), `::test_the_note_names_gh_token_when_both_variables_are_set_ac_265_15`, `::test_the_note_appears_with_a_login_and_not_without_one_ac_265_15`, `::test_a_login_without_a_variable_prints_no_note_ac_265_15` | `scripts/cplat/unattended.py` `github_variable`, `github_notice`; `scripts/cplat/dispatch_build_claim.py:70` (print `note:` once on stderr) | Exactly one line names the variable, says the login is not used and says the token cannot be renewed. The variable reaches the session as the caller set it. No line appears for an empty folder or when no variable is set. This is a negative check, and the test-review accepted it. |
| AC-265.16 | met | `tests/cplat/test_265_credentials.py::test_without_a_variable_and_gh_config_dir_unset_the_build_is_refused_ac_265_16`, `::test_a_folder_without_a_usable_login_is_refused_ac_265_16` (6 cases), `::test_a_folder_that_does_not_exist_is_refused_ac_265_16`, `::test_a_login_in_the_default_folder_never_counts_ac_265_16`, `::test_a_missing_claude_credential_is_refused_whatever_stored_login_exists_ac_265_16` | `scripts/cplat/unattended.py` `env_missing` (two `why` texts, Claude tuple unchanged); `scripts/cplat/dispatch_build_claim.py:67` (`Refused` before the claim is read) | Every case exits 1 with `missing credential: GH_TOKEN`, writes no outcome, leaves origin's refs unchanged, starts no session and creates no PR. The acceptance test checks only that both names appear in the error. The exact reason texts, which name both ways, are pinned by `tests/cplat/test_unattended_env.py::test_the_two_reasons`. |

## Non-goals

- No credential is minted, renewed, stored or printed. `gh_config_login` returns only a bool, and `tests/cplat/test_dispatch_build_claim.py::test_a_token_variable_and_a_folder_login_print_the_note_once` checks that the token does not appear in stderr. A claim still carries no credential. ✔
- No network service, transport, provisioning or caller-specific name was added (searched the diff). ✔
- Local slots are unchanged: `start_missing` and `stored_gh_login` are untouched. ✔
- No template-owned layout change. ✔

## Deviations from the plan

- `tests/cplat/dispatch_fake_gh.py` and `tests/cplat/support_265.py` are in no task's `files`. They are test seams for the acceptance tests of AC-265.14 to AC-265.16 (a fake `gh auth git-credential`, the `renew` step). The plan puts those tests in no task. Acceptable.
- `test_265_credentials.py` is in no task by design (written by the testers). Acceptable.
- Both tasks are `done: true`. The contract matches design.md "The slot's GitHub login" and build-claim step 1 (the texts of the two reasons and the note, the absolute `GH_CONFIG_DIR`, no variable added).
- The deviation noted in the previous verification (`dispatch_claims.new_id`) is gone: the function no longer exists.

## Contract

Matches `design.md`. ✔

## Mutation check (report only)

3 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

3 of 3 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
