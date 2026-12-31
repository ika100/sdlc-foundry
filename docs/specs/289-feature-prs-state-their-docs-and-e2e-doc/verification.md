# Verification of spec 289

**Result:** pass

Reviewed `BASE_REF..HEAD` (38 files). Tests are in `tests/cplat/test_289_docs_gate.py`, `test_289_doc_samples.py`, `test_docs_none_open.py`, `test_docs_required_ci.py`, `test_docsamples_e2e_guard.py` and `test_pr_rules_docs.py`.

## Criteria

| Criterion | Verdict | Tests | Implementation |
|----|---------|------|------|
| AC-289.1 | met | `test_a_feat_without_reader_page_or_docs_line_is_one_docs_error_ac_289_1`, `test_a_bang_title_is_breaking_ac_289_1`, `test_a_fix_with_an_added_breaking_fragment_is_in_scope_ac_289_1`, `test_the_cli_text_output_is_one_error_docs_line_and_exits_1_ac_289_1`, `test_pr_check_reports_the_docs_error_for_every_way_in_scope_ac_289_1` | `scripts/cplat/pr_rules.py` `docs_scope` and `docs_error`: one `docs:` message that names both ways out. A reader-page-only change that is a delete or a non-reader file does not satisfy it. |
| AC-289.2 | met | `test_a_docs_line_with_a_reason_passes_ac_289_2`, `test_a_docs_line_that_does_not_count_keeps_the_error_ac_289_2` (no reason, `<reason>`, HTML comment), `test_a_changed_reader_page_passes_ac_289_2`, `test_no_label_skips_the_gate_ac_289_2` | `pr_rules.py` `docs_reason` (comment stripped, regex anchored per line, case-insensitive, placeholder refused). |
| AC-289.3 | met | `test_a_pr_that_is_not_in_scope_reports_nothing_ac_289_3`, `test_a_pr_that_changes_no_platform_code_reports_nothing_ac_289_3`, `test_pr_check_reports_no_docs_error_for_a_spec_only_feat_ac_289_3` | `docs_scope` returns None for `revert`, no platform code, or a non-breaking non-`feat` title. |
| AC-289.4 | met | `test_ci_and_pr_check_agree_on_every_input_ac_289_4`, `test_ci_judges_an_edited_description_without_a_new_commit_ac_289_4`, `test_the_ci_script_runs_with_the_standard_library_only_ac_289_4`, `test_a_red_docs_job_makes_ci_success_red_and_a_meta_run_rechecks_it_ac_289_4` | `scripts/check-docs-required.py` and the pr-check path call the same `pr_rules.docs_error`. `.github/workflows/ci.yml` has the `docs-required` job, it is in `ci-success` needs, and it is in `OWN_JOBS` for a meta run. |
| AC-289.5 | met | `test_pr_open_refuses_before_anything_changes_ac_289_5`, `test_pr_open_with_docs_none_holds_the_line_exactly_once_ac_289_5`, `test_ship_pr_refuses_with_exit_2_before_ci_and_push_and_escalates_nothing_ac_289_5`, `test_ship_pr_run_twice_with_the_option_still_holds_the_line_once_ac_289_5`, `tests/cplat/test_docs_none_open.py` | `scripts/cplat/pr_open.py` `open_pr` (`DOCS_HINT`, `--docs-none`) and `scripts/cplat/ship.py` `open_pr` (`DocsRefused`, exit 2). The check runs before `_summary` and the push, and `with_docs_line` is idempotent. |
| AC-289.6 | met (static) | `test_the_reader_pages_carry_three_e2e_samples_on_two_pages_ac_289_6`, `test_every_real_e2e_sample_shows_output_with_a_line_other_than_dots_ac_289_6`, `test_a_sample_that_answers_with_an_error_page_fails_though_its_command_exits_0_ac_289_6`, `test_an_e2e_block_without_comparable_output_fails_the_docs_check_ac_289_6` | Three `e2e` console blocks on three pages: `docs/HOW-IT-WORKS.md` (`cplat system status`), `docs/RESOURCES.md` (`cplat model show`), `docs/autonomy.md` (`cplat system autonomy show`). Each shows a line other than `...`. `scripts/docsamples.py` `_shown_output` enforces it. |
| AC-289.7 | met | `test_an_e2e_run_of_zero_blocks_fails_with_the_checked_nothing_line_ac_289_7`, `test_a_fast_run_of_zero_blocks_still_passes_ac_289_7`, `test_a_yaml_e2e_block_does_not_count_as_a_run_ac_289_7`, `test_the_cluster_e2e_script_fails_with_the_checked_nothing_line_ac_289_7` | `scripts/docsamples_run.py` prints the `checked nothing` line and then the count line, and returns 1 when `e2e` ran 0 blocks. `tests/e2e/run.sh` fails with that line. |
| AC-289.8 | met | `test_e2e_coverage_names_what_is_missing_ac_289_8`, `test_the_whole_site_check_fails_when_no_reader_page_has_an_e2e_shell_block_ac_289_8`, `test_yaml_only_e2e_blocks_do_not_keep_the_check_green_ac_289_8` | `scripts/docsamples.py` `e2e_coverage` is wired into `scripts/check-docs.py` as the whole-site rule `e2e-samples`. It counts shell and console blocks only, and its message says the cluster e2e would have nothing to run. |

## NOT MET

None.

## Non-goals

No code for the quickstart in the e2e, no docs gate for generated repos, no audit agent, and no merged-PR check. The changes to the PR template, `CONTRIBUTING.md` and ADR-074 follow the architect notes. The diff changes no header, footer or navigation.

## Plan and design

- Deviation (acceptable): the reader-page list moved into `scripts/cplat/readerpages.py`, which uses the standard library only, and `docsamples.py` re-exports it. This is the design the architect notes ask for.
- Deviation (acceptable): `ship.py` has a style slip, `existing =json.loads(...)`. It does not change behaviour.
- Limit: the cluster e2e cannot run in this review. The three samples' real output (for example `System: e2e` and `dev: observe declared`) is checked only against the page and the runner's rules, not against a live system. The test names and the e2e run decide it on the next nightly.

## Deferred test approvals

| File | Rule | Reason | Looser? |
|------|------|--------|---------|
| `tests/cplat/test_289_docs_gate.py` | assertions kept | Harness defects in three tests (the component-repo setup of the docs-none note test, and the PR body read after `ship pr` moves the body file). Every test, id and assertion subject is kept. | No: the diff asserts the stated verdicts (exit 2, one docs line, no push). |

## Suppressions in acceptance tests

None. No tightened tests and no unresolved test-review findings.

## SMOKE

None.

## Mutation check (report only)

15 of 20 mutants tested in 89 s (time budget of 90 s, `--budget`); the score covers the tested ones.

14 of 15 mutants of the changed code were caught by the acceptance tests (93 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/pr_open.py:162 False → True`
