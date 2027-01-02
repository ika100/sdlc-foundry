# Verification — 298 Unattended runs refresh stale gate samples

**Result:** pass
**Commit:** b272b5df · **Base:** d75bba85 · **Trace:** 9/9 criteria named by tests · second cycle (cycle 1: AC-298.1, AC-298.5, AC-298.7 not met, TEST LOOSER)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-298.1 | met | `tests/cplat/test_298_refresh.py::test_the_real_capture_renders_the_commit_sets_the_runner_and_captures_the_pr_main_and_tag_runs`, `::test_a_scan_line_change_is_captured_in_the_account_and_on_the_runner_set_for_captures`, `test_298_capture_gh.py::test_the_repository_is_created_private_with_the_marker_in_the_creating_call`, `tests/cplat/test_298_gate_samples_script.py` (6 tests), `test_gate_refresh.py::test_a_capture_commits_only_the_gates_paths_with_a_sign_off` | `scripts/cplat/gate_refresh.py:206-265` (`_pipeline`), `:144-155` (`_render` from `git archive HEAD`), `:268-277` (`_copy_back`, `commit -s -- GATES`), `:334-336` (the line), `scripts/cplat/gate_capture_gh.py:157-165` | The new test runs the real `_pipeline` with only `gh`, `copier` and the github.com remote faked. It asserts the render from the committed workflow (the uncommitted file is left out), `CI_RUNNER` and `CI_DOCKER_MATRIX` set to the capture runner before the first push, the PR from `capture` to `main` waited for before main moves, main as the merge of the PR branch (the image reuse path), `v0.1.0` on that commit, samples taken from the main and tag runs, a commit of only the gates paths and the manifest with sign-off, the exact line with count and "is removed", the repository deleted, `gate-samples.py check` exit 0, and no sample naming the owner or the repository. |
| AC-298.2 | met | `test_298_refresh.py::test_samples_that_match_the_workflow_change_nothing_and_create_no_repository`, `::test_a_workflow_change_a_restamp_accepts_is_restamped_with_a_reason_and_committed`, `::test_an_explicit_reason_is_the_recorded_reason` | `scripts/cplat/gate_refresh.py:115-126`, `scripts/cplat/gate_restamp.py:24-39` | `create` is stubbed to raise, and the seam calls stay empty. |
| AC-298.3 | met | `test_298_refresh.py::test_a_github_call_failing_after_the_create_exits_3_and_removes_the_repository`, `::test_a_failed_removal_is_one_warning_line_and_the_exit_code_stays`, the two real-pipeline tests of AC-298.1 and AC-298.5 (removal after success and after exit 1), `test_298_capture_gh.py::test_a_good_removal_deletes_the_images_then_the_repository_and_warns_of_nothing`, `::test_an_image_that_cannot_be_removed_keeps_the_repository_and_warns`, `::test_a_repository_that_cannot_be_removed_warns_with_its_name_and_the_command`, `test_gate_refresh.py` (TimeLimit, signal 143) | `scripts/cplat/gate_refresh.py:304-329`, `scripts/cplat/gate_capture_gh.py:239-246` | The removal after success and after exit 1 now runs through the real pipeline. The time limit and signal cases are still covered only by unit tests in `test_gate_refresh.py`; the signal test raises `_Signalled` directly, so no real signal reaches the handler at `gate_refresh.py:304-306`. |
| AC-298.4 | met | `test_298_refresh.py::test_leftovers_are_listed_before_any_repository_is_created`, `::test_leftovers_lists_each_with_its_age_images_and_no_other_repository`, `::test_removing_a_leftover_with_an_image_removes_the_image_then_the_repository`, `::test_remove_refuses_a_repository_without_the_pattern_and_the_marker`, `test_298_capture_gh.py::test_only_a_repo_with_the_name_pattern_and_the_marker_of_its_id_is_a_leftover`, `::test_removing_leftovers_older_than_three_hours_touches_only_the_old_marked_one` | `scripts/cplat/gate_capture_gh.py:268-291`, `scripts/cplat/gate_refresh.py:289-296`, `:342-371` | |
| AC-298.5 | met | `test_298_refresh.py::test_a_failed_ci_job_is_one_exit_1_line_with_the_kept_log_and_the_samples_stay`, `::test_a_capture_that_fails_is_returned_unchanged_and_the_committed_samples_stay`, `test_298_capture_gh.py::test_the_failed_job_log_is_kept_in_the_given_file`, `test_298_build_gate.py::test_a_failed_capture_is_a_defect_of_the_branch_naming_the_workflow_tasks` | `scripts/cplat/gate_refresh.py:188-199` (`_wait`), `:318-319`, `scripts/cplat/build_gate.py:105-108` | The new test reaches the real `_wait` through a failing `docker` job. It asserts exit 1, exactly one line `capture failed: job "docker" failed in <owner/name>; log: <common dir>/cplat-gate-capture/<name>/pr-101.log`, the log text kept there, HEAD, the manifest and the worktree unchanged, and the repository removed. The branch-defect handling (`DEFECT:`, no stop) is asserted. |
| AC-298.6 | met | `test_298_refresh.py::test_without_the_setting_the_refresh_creates_nothing_and_exits_3_with_one_line`, `::test_a_failed_preflight_exits_3_with_its_reason_and_creates_nothing`, `::test_check_*`, `::test_the_cli_check_exits_0_or_3_and_prints_the_one_line`, `::test_the_cli_refresh_exits_3_without_the_setting`, `test_298_capture_gh.py::test_preflight_*` (10), `test_gate_capture_gh.py::test_wait_run_reports_a_missing_runner`, `test_gate_refresh.py::test_a_github_failure_is_exit_3_with_the_cannot_line_and_the_repository_is_removed` | `scripts/cplat/gate_capture_gh.py:118-147`, `scripts/cplat/gate_refresh.py:106-112`, `:127-130`, `:219`, `:322-323` | For the 15-minute case, one test checks that `RunnerMissing` is raised and another that a `PlatformError` becomes exit 3 after the removal. `runner_wait=RUNNER_WAIT` at `gate_refresh.py:219` is read in code review only. |
| AC-298.7 | met | `test_298_capture_gh.py::test_a_capture_says_which_repository_uses_the_full_login_before_its_first_call` (limited and not limited), `::test_the_refresh_calls_use_the_full_login_say_so_once_and_leak_no_token`, `::test_the_login_message_comes_once_and_before_the_first_call`, `::test_a_gh_call_outside_the_refresh_keeps_the_app_token`, `::test_preflight_says_github_is_not_reachable_and_masks_a_token` | `scripts/cplat/gate_refresh.py:286-288` (announce before the leftover listing), `scripts/cplat/gate_capture_gh.py:57-78`, `:168-172` | Fixed in b272b5df: the line is now said before the leftover listing, which made the first call of the capture come before it in cycle 1. The new test runs a real capture in both modes. It asserts `using your full GitHub login: capture gate samples in <owner/name>` exactly once in the output, said no later than the first `gh` call or `git push` after the preflight's `api -i user`. It also asserts that every `gh` call and every push carries `CPLAT_GH_LOGIN=1`, that the create, push, package and repo removal calls happen, that no App token is in the output, and that the process environment is left unchanged. |
| AC-298.8 | met | `tests/cplat/test_298_build_gate.py` (10 tests tagged AC-298.8) | `scripts/cplat/build_gate.py:59-121`, `scripts/cplat/buildcmd.py:325-329`, `:365-369` | |
| AC-298.9 | met | `tests/cplat/test_298_land_replan.py` (7 tests), `test_266_unlisted_files.py::test_a_refused_restamp_is_captured_and_stops_only_when_the_capture_exits_3`, `test_land_replan_unassigned.py::test_the_restamp_runs_in_the_last_resolved_and_a_capture_exit_3_stops` | `scripts/cplat/land_replan.py:237-246`, `:457-468` | |

## Non-goals

- No new App permissions and no wider session token: the login goes only through `ghaccess.full_login` (ADR-184), switched per call by `_env` (`gate_capture_gh.py:68-70`). ✔
- No refresh in CI or on a schedule, no other templates, no change to which samples exist, no change to the restamp rules (`scripts/gate-samples.py` restamp is untouched). ✔
- The command refuses a generated repo (`gate_refresh.py:101-103`). ✔
- No template-owned layout changes. ✔

## Deviations from the plan

- `docs/adr/188-gate-samples-captured-in-a-throwaway-repo.md` and `docs/adr/README.md` are in no task's `files`. Acceptable: the design names this ADR.
- The acceptance tests (`tests/cplat/support_298.py`, `test_298_*.py`) are in no task's `files`. Acceptable: they are the frozen tests of the spec; the tightening of 7125a9e6 is listed below.
- `tests/cplat/test_178_fake_prelude.py` is in no task's `files`; it adds one allowlist entry for the stubs that `preflight` only looks up on PATH. Acceptable.
- The fix b272b5df (`gate_refresh.py`, `gate_capture_gh.py`) is within t2's and t3's `files`. Acceptable.
- Every task is `done: true`. `ux.md`: none.

## Contract

The code matches `design.md` except in two places:

- Outside a limited session the full-login line goes to stderr (`gate_capture_gh.py:65`). The design says stdout. Acceptable: the criterion only says "prints", and the line appears once in both modes, as the new test asserts.
- The push uses the step text `capture gate samples in https://github.com/<owner/name>.git` (`:169`), and the leftover listing uses `list gate sample captures in <owner>` (`:270`). So a capture prints more "using your full GitHub login" lines after the one the criterion names. Acceptable: the criterion's line comes first and once, and each extra line names a call that uses the login.

The exit codes, lines, reasons, marker, name pattern, setting validation and the build and land hooks follow the contract.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_298_capture_gh.py` | AC-298.7: a real capture (not `--check`) says `using your full GitHub login: capture gate samples in <owner/name>` once, before its first call, and its create, push, read and removal calls carry the login without an App token in the output | yes |
| `tests/cplat/test_298_refresh.py` | AC-298.1: the real capture pipeline runs with fakes (render from HEAD, runner variables, PR, main merge, tag, samples, sign-off commit, line, freshness, scrub). AC-298.5: the real failed-job path (`_wait`) gives the exit-1 line and keeps the log | yes |
| `tests/cplat/support_298.py` (helper) | `CaptureWorld`: fake `gh` with `{SHA}` and `-D` files, fake `copier`, fake `git push` into local bare repositories; it makes the two tests above possible | yes: it fakes only the outside world, and the code under test runs as is |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_298_refresh.py` | AC-298.5 | criterion: a failed CI job's exit-1 line and kept log cannot be reached without the `wait_run`/`JobFailed` internals (plan only). Now reached through `CaptureWorld` without internals. |
| `tests/cplat/test_298_refresh.py` | AC-298.6 | criterion: the 15-minute no-runner exit 3 needs a faked clock and the `RunnerMissing` internals |
| `tests/cplat/test_298_refresh.py` | AC-298.3 | criterion: removal on success and on exit 1 needs the pipeline to run past the push and the runs. Now covered by the two real-pipeline tests. |
| `tests/cplat/test_298_capture_gh.py` | AC-298.7 | fixture: the login shim swaps `GH_TOKEN`; the tests assert `CPLAT_GH_LOGIN=1` |

**Result:** pass

## Mutation check (report only)

3 of 20 mutants tested in 88 s (time budget of 90 s, `--budget`); the score covers the tested ones.

2 of 3 mutants of the changed code were caught by the acceptance tests (67 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/build_gate.py:99 return value → None`
