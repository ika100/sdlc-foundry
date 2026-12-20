# Verification — 255 Main reuses the PR's CI when the trees match

**Result:** pass
**Commit:** f63f5c53 · **Base:** 46ae2a3c · **Trace:** 12/12 criteria named by tests (review cycle 3)

Tests: `S` = `tests/cplat/test_255_image_reuse_script.py`, `W` = `tests/cplat/test_255_reuse_workflows.py`. Code lines cite `templates/service-python`. The five other image templates have the same contract: the script copies are byte-identical (`S::test_the_script_is_in_every_image_template_without_jinja_tokens_ac_255_3`), and commit dab57a88 changes all six the same way (+33/-1 each). Since cycle 2 (fec5c70d), only one test (AC-255.3) and the spec text (AC-255.7 amendment, plan `spec_hash`) changed. No code changed. Phase 3: test-fast 5487 passed; `cplat quiet ci` green.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-255.1 | met | `W::test_the_workflow_env_decides_who_pushes_ac_255_1`, `W::test_a_same_repository_pr_builds_both_architectures_a_fork_amd64_alone_ac_255_1`, `W::test_the_pr_build_pushes_by_digest_only_and_scans_ac_255_1`, `W::test_the_image_record_job_writes_the_record_artifact_ac_255_1`, `S::test_record_writes_the_digests_commit_tree_pr_and_run_ac_255_1`, `S::test_record_refuses_a_bad_input_with_one_line_ac_255_1` | `.github/workflows/ci.yml:17` (PUSH_DIGEST), `:528-532` (image-record, `!cancelled()`), `scripts/image-reuse.sh:16-43` | unchanged since cycle 1 |
| AC-255.2 | met | `W::test_a_fork_or_dependabot_pr_builds_amd64_and_pushes_nothing_ac_255_2`, `S::test_the_first_failed_condition_makes_a_full_run_and_is_named_ac_255_3[fork]` | `ci.yml:17`, `:532`; `image-reuse.sh` (fork check) | unchanged since cycle 1 |
| AC-255.3 | met | `S::test_the_default_deadline_is_30_s_for_a_lookup_that_takes_longer_ac_255_3` (new), `S::test_a_decision_past_its_deadline_is_a_full_run_returned_in_time_ac_255_3`, `S::test_the_deadline_defaults_to_30_s_and_a_bad_value_falls_back_to_it_ac_255_3` (6 cases), `S::test_a_decision_within_the_deadline_is_not_cut_short_ac_255_3`, `S::test_the_trees_match_and_every_check_passes_so_main_reuses_ac_255_3`, `S::test_the_first_failed_condition_makes_a_full_run_and_is_named_ac_255_3`, `S::test_the_first_failed_check_in_the_contract_order_names_the_reason_ac_255_3`, `W::test_the_reuse_step_tolerates_a_failed_or_hung_lookup_ac_255_3` | `image-reuse.sh:229` (`${IMAGE_REUSE_DEADLINE_SECONDS:-30}`), `:238` (reason text), `:228-250` (`decide`, kill_tree `:220`), `:45-216` (`decide_body`), `ci.yml:59-103` | cycle-2 TEST LOOSER closed. The new test removes the env var (`slow_decide` pops `IMAGE_REUSE_DEADLINE_SECONDS`, `S:364`), makes the first `gh` call sleep 45 s, and asserts `reuse=false`, reason exactly `the reuse decision took over 30 s`, the summary's first line, and a return under 40 s. This pins the default at 30: a default above 45 lets the lookup finish (reuse, or another reason), a default below 30 prints another number, and no deadline fails the elapsed bound. Together with the bad-value cases (a 4 s lookup is not cut off), the default is 30 s. No template workflow sets the variable (`git grep` finds it only in the six scripts), so CI runs with the 30 s default. |
| AC-255.4 | met | `W::test_reused_gates_conclude_success_under_the_reuse_name_ac_255_4`, `W::test_reused_docker_jobs_keep_their_architecture_in_the_name_ac_255_4`, `W::test_the_reused_image_is_rescanned_off_the_critical_path_ac_255_4`, `W::test_publish_and_pin_dev_are_unchanged_ac_255_4`, `W::test_pr_job_name_returns_the_literal_of_a_reuse_name_ac_255_4` | `ci.yml:105-118`, `:305`, `:446`, `:682`, `:726` | unchanged since cycle 1 |
| AC-255.5 | met | `W::test_a_full_run_runs_every_job_as_today_ac_255_5`, `W::test_empty_reuse_outputs_give_todays_names_and_no_reuse_ac_255_5`, `S::test_a_failed_lookup_is_a_full_run_not_a_failure_ac_255_3`, `S::test_a_missing_tool_is_a_full_run_too_ac_255_3`, `S::test_a_decision_past_its_deadline_is_a_full_run_returned_in_time_ac_255_3` | `ci.yml:92,100-103`; `image-reuse.sh:54-67`, `:236-243` (deadline exits 0 with `reuse=false`) | a lookup that runs out of time is a full run, exit 0 |
| AC-255.6 | met | `W::test_wait_commit_accepts_a_reused_run_through_its_scan_artifacts_ac_255_6`, `W::test_wait_commit_refuses_a_reused_run_whose_scan_artifact_has_a_blocking_finding_ac_255_6`, `W::test_the_release_gates_read_a_reused_run_unchanged_ac_255_6`, `S::test_the_summary_links_the_pr_run_job_behind_each_gate_ac_255_6` | `ci.yml:113-118`; `image-reuse.sh:206-215`; `scripts/cplat/comprelease.py:359,412-443` (unchanged) | unchanged since cycle 2 |
| AC-255.7 | met (build proxy) | `W::test_the_reused_critical_path_is_four_jobs_ac_255_7` | `ci.yml:59-104`, `:726`; `image-reuse.sh:228-250` | Amended 2026-12-20 by the person: the 60 s pin is checked after release by the next journey's record, and a miss is a defect. The build verifies the proxy only: the reused critical path is four jobs, and the decision is bounded at 30 s (AC-255.3, now pinned). Still open: the post-release journey check. |
| AC-255.8 | met | `W::test_the_go_pr_build_passes_the_value_main_passes_ac_255_8`, `W::test_no_build_input_depends_on_the_ref_or_the_event_ac_255_8` | `templates/service-go/.github/workflows/ci.yml:308,327` | unchanged since cycle 1 |
| AC-255.9 | met | `S::test_each_digest_is_verified_against_the_workflow_that_built_it_ac_255_9`, `S::test_a_digest_that_does_not_verify_is_a_full_run_ac_255_9`, `S::test_a_user_owned_private_repository_reuses_on_the_run_record_ac_255_9`, `W::test_attestations_are_made_and_verified_where_github_stores_them_ac_255_9` | `ci.yml:98,376`; `image-reuse.sh:176-193,208-210` | unchanged |
| AC-255.10 | met | `W::test_the_gate_run_strings_stay_for_the_doctor_ac_255_10`, `W::test_the_workflow_is_an_ordinary_template_update_ac_255_10` | `scripts/shapes.py` (`pr_job_name`), `ci.yml` gate `devbox run` steps | unchanged |
| AC-255.11 | met | `W::test_library_and_gitops_app_workflows_are_unchanged_ac_255_11` | no diff under `templates/library-*` or `templates/gitops-app` | unchanged |
| AC-255.12 | met | `S::test_a_digest_without_any_attestation_reuses_on_the_match_with_one_notice_ac_255_12`, `S::test_a_verified_attestation_prints_no_unattested_notice_ac_255_12`, `S::test_a_digest_that_does_not_verify_is_a_full_run_ac_255_9`, `S::test_a_merged_prs_run_with_empty_pull_requests_is_still_found_ac_255_12`, `S::test_the_reason_of_a_full_run_is_in_the_job_log_ac_255_12` | `image-reuse.sh:179-193`, `:112-118`, `:58` | unchanged since cycle 2 |

## Non-goals

No CI skip on the PR and no reuse across different trees. Release tags still re-tag unchanged, the library and gitops-app workflows are unchanged, and there is no GHCR retention policy or merge queue. No template-owned layout change. Cycle 3 adds only a test. ✔

## Deviations from the plan

- `tests/cplat/test_255_image_reuse_script.py` appears as `tests/cplat/test_image_reuse_script.py` in the t2/t10 `files`. Acceptable: it is the same file with the spec-number prefix.
- `tests/cplat/test_255_reuse_workflows.py` is in no task's `files`. Acceptable: these are the acceptance tests the testers wrote.
- `tests/cplat/fixtures/gates/*` are in no task's `files`. Acceptable: the user decided on 2026-12-19 to recapture them from a real run.
- `tests/cplat/test_1370_maven_packages.py` and `tests/cplat/test_ci_gates.py` are not in the t1 `files`. Acceptable: they only accept a step `if` prefix, and no assertion was dropped.
- `docs/adr/157-main-reuses-the-pr-image.md` and `docs/adr/README.md` are in no task's `files`. Acceptable: an ADR is the repo convention for a lasting decision.
- Cycle 3: `plan.md` changes only its `spec_hash`, which follows the AC-255.7 amendment. Acceptable. Every task has `done: true`. There is no `ux.md`.

## Contract

Matches `design.md`, including the `IMAGE_REUSE_DEADLINE_SECONDS` input (default 30) and the reason text `the reuse decision took over <n> s` added in cycle 2. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_255_image_reuse_script.py` | AC-255.12: unattested path (`reused unattested` notice) and no notice after a verified attestation | yes: the `no attestations found` branch runs, and exactly one notice is asserted |
| `tests/cplat/test_255_reuse_workflows.py` | AC-255.6: `release wait --commit` against a reused run (GREEN, and RED naming a CVE) | yes: real reuse job names, the run poll and the scan-artifact downloads are asserted |
| `tests/cplat/test_255_image_reuse_script.py` | AC-255.3: the default deadline is asserted at 30 s (no env, 45 s lookup, reason `took over 30 s`, returned under 40 s), plus the earlier 2 s mechanism and bad-value fallback tests | yes: the exact reason text names the default, and the elapsed bound fails without a deadline |

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_255_reuse_workflows.py` | assertions kept | AC-255.12 amendment decided by the person: main reuse must find a merged PR's run whose `pull_requests` is empty; tests added, none removed | no: `test_empty_reuse_outputs_give_todays_names_and_no_reuse_ac_255_5` evaluates both names in the same matrix context and still compares them for equality |

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
