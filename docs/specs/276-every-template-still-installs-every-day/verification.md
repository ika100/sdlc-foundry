# Verification — 276 Every template still installs, checked every day

**Result:** pass
**Commit:** 75c504f3 · **Base:** b715df51 · **Trace:** 8/8 criteria named by tests · review cycle 2

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-276.1 | met | `tests/cplat/test_276_workflow_pins_update.py::test_workflow_runs_daily_by_hand_and_on_pull_requests`, `::test_workflow_install_job_is_one_matrix_job_per_template`, `::test_workflow_installs_without_any_cache`; `tests/cplat/test_276_template_install.py::test_check_fresh_renders_removes_the_lock_installs_and_probes` | `.github/workflows/template-install.yml:10`, `:49-74`; `scripts/template-install.py:260` (render with defaults), `:284-285` (lock removed), `:293` (install), `:310` (one probe per package) | Daily cron, `ubuntu-latest`, one matrix job per template, `enable-cache: false`, no `actions/cache`. The tests check that the lock is gone before the install and that one probe runs per package. |
| AC-276.2 | met | `test_276_template_install.py::test_check_names_the_package_that_does_not_install`, `::test_check_names_every_broken_package`, `::test_check_reports_a_combination_when_no_package_fails_alone`, `::test_check_names_a_package_whose_probe_fails`, `::test_check_a_failed_render_is_stage_render_of_setup`; `test_276_workflow_pins_update.py::test_workflow_install_job_is_one_matrix_job_per_template` (`fail-fast: false`) | `scripts/template-install.py:299-303` (isolation), `:354-365` (annotation with template and package, last 30 lines, exit 1); `.github/workflows/template-install.yml:56` | The tests check the exact annotation text and the last error line. |
| AC-276.3 | met | `tests/cplat/test_276_install_issues.py` (all 15 tests: filing, labels, one issue per package, daily limit, issue filed today, template list edit, first green, missing result, red after green, CLI exit 1); `test_276_template_install.py::test_check_retries_a_failed_download_twice_after_30_and_90_seconds`, `::test_check_is_red_after_three_failed_downloads`; `test_276_workflow_pins_update.py::test_workflow_report_job_files_only_on_schedule_and_dispatch`; `tests/cplat/test_238_workflow.py::test_the_ci_workflow_alone_may_write_issues_ac_238_2` | `scripts/template_install_issues.py:98-119` (file, edit, red comment at most once a day), `:120-131` (green comment); `scripts/cplat/autoissue.py:32-35`; `scripts/template-install.py:146-168` (two retries after 30 s and 90 s); `.github/workflows/template-install.yml:82-102` | The user widened AC-238.2 on this branch so that the report job may write issues. |
| AC-276.4 | met | `test_276_template_install.py::test_select_takes_every_template_of_shapes_yml`; `test_276_workflow_pins_update.py::test_workflow_names_no_template_so_a_new_one_needs_no_change`, `::test_workflow_decide_job_selects_with_the_script` | `scripts/template-install.py:71-81`; `.github/workflows/template-install.yml:37-46`, `:58` | |
| AC-276.5 | met | `test_276_template_install.py::test_every_template_renders_with_a_complete_lock` (all 12 templates), the `lock_problems` tests (`test_a_complete_lock_has_no_problem` … `test_a_non_jdk_entry_without_the_macos_build_is_a_problem`) | `templates/*/devbox.lock` (12); `scripts/template-install.py:106-135` | Every rendered lock names a 40-hex nixpkgs commit per package, with `systems` for `aarch64-darwin`, `x86_64-linux` and `aarch64-linux` (the `jdk*` macOS exception follows design.md). The pull request locked check (`:305-309`) proves on Linux x86_64 that the install keeps these commits. No test installs on macOS or Linux arm64; the `systems` entries stand in for that, as design.md decides. |
| AC-276.6 | met | `test_276_template_install.py::test_another_python_version_keeps_every_other_locked_commit_after_install` (tightened in 75c504f3), `::test_another_python_version_leaves_only_the_python_entries_stale` | none of its own: relies on devbox's lock behaviour (design.md); `templates/service-python/devbox.lock` | The new test renders `python_version=3.13`, runs a real `devbox install`, and asserts that every non-python entry keeps its `resolved` and that python is resolved. Together with the older test (rendered lock equals the template's, only python entries stale), this states the criterion. The test is skipped where devbox is missing, and the CI runner has no devbox (`.github/workflows/ci.yml:377`), so it runs only locally. Cycle 1's TEST LOOSER is resolved. |
| AC-276.7 | met | `test_276_workflow_pins_update.py::test_refresh_locks_regenerates_the_lock_from_scratch`, `::test_refresh_locks_leaves_a_lock_whose_packages_did_not_change`, `::test_refresh_locks_keeps_the_old_lock_and_names_a_failed_install`, `::test_main_refreshes_the_locks_after_the_pin_bumps`, `::test_the_weekly_pin_update_has_devbox_for_the_lock_refresh`; `test_276_template_install.py::test_select_pr_*`, `::test_check_locked_installs_from_the_lock`, `::test_check_locked_stops_at_a_lock_problem`, `::test_check_locked_is_red_when_the_install_moves_a_locked_entry` | `scripts/bump_template_pins.py:171-199`, `:311-318`; `.github/workflows/bump-template-pins.yml:57-64`, `:81`; `scripts/template-install.py:76-81`, `:286-291`, `:305-309` | |
| AC-276.8 | met | `test_276_workflow_pins_update.py::test_the_repos_own_lock_is_put_back_after_copier`, `::test_a_repo_without_a_lock_does_not_get_the_templates`, `::test_without_a_lock_before_or_after_nothing_happens`, `::test_a_lock_that_copier_removed_comes_back`, `::test_execute_guards_the_lock_around_copier_and_before_the_owned_files_drop` | `scripts/cplat/update.py:176-182`, `:1182-1184` | `refresh_devbox_lock` is unchanged, so the repo's own lock is refreshed as before. |

## Non-goals

- The daily check does not install on macOS: every install job runs on `ubuntu-latest`. ✔
- The build touches no `uv.lock`, `pnpm-lock.yaml` or Maven dependencies and does not replace devbox. ✔
- Existing repos keep their own lock (AC-276.8). ✔
- The build changes no template-owned layout. ✔

## Deviations from the plan

- t5 and t6 list `tests/cplat/test_bump_template_pins.py` and `tests/cplat/test_update_devbox_lock.py`. Neither file was changed. The tests are in the frozen acceptance file `tests/cplat/test_276_workflow_pins_update.py` instead. Acceptable.
- Files in no task's `files`:
  - `docs/adr/187-templates-ship-a-devbox-lock.md` and `docs/adr/README.md`: design.md asks for this ADR; renumbered as the user decided. Acceptable.
  - `tests/cplat/test_238_workflow.py` and the plan and spec of 238: user-approved widening of AC-238.2. Acceptable.
  - The `tests/cplat/test_276_*.py` acceptance files: written in the test phase. Acceptable.
- Every task has `done: true`.

## Contract

The build matches `design.md` except in these points (unchanged since cycle 1; only the test file changed in 75c504f3):

- **Download failure after the retries.** `scripts/template-install.py:294-298` reports a pseudo-package `(setup)` with stage `install` and skips isolation. The contract says "Still failing: isolation". So a network outage files one issue for `(setup)`, not one per package. Acceptable, because a network failure is no package's fault. Record it in design.md.
- **Issue body.** `scripts/template_install_issues.py:71-80` builds the body itself instead of calling `autoissue.render`, because render's scrub reads `pip-audit@2.10.1` as an e-mail address. The evidence is still scrubbed, and the sections and the `Signature:` line follow the contract. Acceptable.
- **Docs.** The new `devbox.lock` row in `docs/templates.md` marks the `/platform:update` guard as **[checked]** "(the `template-install` workflow)". The unit tests of AC-276.8 check the guard, not that workflow. A minor inaccuracy, acceptable; fix the attribution.
- **Interpolation note.** `.github/workflows/template-install.yml:74` puts `${{ matrix.template }}` straight into `run:`. The values come from `shapes.yml` and the token is read-only, so the risk is low. Passing the value through `env:` would be cleaner.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_276_template_install.py` | AC-276.6: the test did not check that non-python packages keep their locked commits after an install; added `test_another_python_version_keeps_every_other_locked_commit_after_install` | Yes. It runs a real install of `python_version=3.13` and compares every non-python `resolved`. Limit: it is skipped without devbox, which includes CI. |

## Mutation check (report only)

0 of 5 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

No mutant was tested: the acceptance tests alone used the time budget (spec 152, report only).
