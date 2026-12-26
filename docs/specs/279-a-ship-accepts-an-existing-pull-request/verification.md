# Verification — 279 A ship accepts an existing pull request for a gitops task

**Result:** pass
**Commit:** 4dba4332 · **Base:** 9378f0f4 (`0bc2591^`) · **Trace:** 7/7 criteria named by tests, none missing · test-fast (full) and `cplat quiet ci` green

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-279.1 | met | `tests/cplat/test_279_gitops_existing_pr.py::test_use_records_an_open_covering_pr_and_prints_task_pr_and_state`, `::test_use_records_a_merged_covering_pr_as_merged`, `::test_a_recorded_pr_is_no_longer_a_task_without_a_pr`, `::test_every_page_of_the_file_list_is_read`, `::test_a_listed_folder_is_covered_by_a_file_below_it`, `::test_a_renamed_file_counts_by_its_old_and_its_new_path` | `scripts/cplat/ship.py:2134` (`gitops_use`), `scripts/cplat/ship.py:3252` (CLI line), `scripts/cplat/gitops_cover.py:43` (`facts`, `--paginate`), `scripts/cplat/gitops_cover.py:59` (`reasons`), `scripts/cplat/gitops_cover.py:113` (`record`) | exit 0, exact `gitops task g1 uses <url> (open|merged)` line, recorded keys, and `ship.open_pr` no longer raises for g1 |
| AC-279.2 | met | `test_279_gitops_existing_pr.py::test_use_refuses_a_pr_of_another_repo_with_that_reason_only`, `::test_use_refuses_a_pr_for_another_target_branch`, `::test_use_asks_for_the_default_branch_of_the_repo`, `::test_use_refuses_a_pr_closed_without_merging`, `::test_use_names_each_path_the_pr_does_not_change`, `::test_use_refuses_when_the_ship_opened_its_own_pr_for_the_task` | `scripts/cplat/gitops_cover.py:59`, `scripts/cplat/ship.py:2140` (own PR refusal), `scripts/cplat/ship.py:2144` (raise before record) | each asserts rc 1, the reason text and an empty recorded state |
| AC-279.3 | met | `tests/cplat/test_279_merge_recorded.py::test_an_open_recorded_pr_is_waited_for_and_merged_without_deleting_its_branch`, `::test_a_recorded_pr_is_never_edited_closed_pushed_to_or_given_a_service_ref`, `::test_a_draft_the_system_ship_opened_is_marked_ready_first`, `::test_a_draft_a_person_opened_stops_the_ship_with_one_line`, `::test_a_red_check_stops_the_ship_with_the_report_of_its_own_pr`, `::test_a_pr_merged_when_it_was_recorded_counts_as_done`, `::test_a_pr_that_covers_two_tasks_is_merged_once_at_the_first`, `::test_the_system_ship_merge_slot_merges_a_recorded_pr_without_deleting_its_branch`, `::test_the_slot_merge_of_a_recorded_pr_leaves_out_delete_branch` | `scripts/cplat/ship.py:2279` (A9), `scripts/cplat/ship.py:2289` (person's draft), `scripts/cplat/ship.py:2304`, `scripts/cplat/ship.py:2310` (no `--delete-branch`), `scripts/cplat/appship_merge.py:100` (`delete_branch` keyword) | checks are waited for (`pr checks` call), no `pr edit`/`close`/push, exact draft line |
| AC-279.4 | met | `test_279_gitops_existing_pr.py::test_prepare_records_the_entry_pr_the_system_ship_opened`, `::test_prepare_records_the_joint_pr_of_the_system_ship`, `::test_prepare_records_a_pr_given_with_gitops_pr_as_a_persons`, `::test_prepare_takes_the_first_passed_on_pr_that_covers_the_task`; `tests/cplat/test_279_appship_headless.py::test_repo_start_keeps_the_given_prs_and_says_so`, `::test_repo_resume_keeps_the_given_prs_with_those_of_the_start`, `::test_the_list_stays_when_the_session_is_started_again`, `::test_the_component_ship_reads_what_the_system_ship_kept`; `tests/cplat/test_appship_gitops_prs_unit.py` | `scripts/cplat/ship.py:2161` (`_prepare`), `scripts/cplat/gitops_cover.py:95` (`passed_on`), `scripts/cplat/appship_sched.py:251` (`pass_on`), `scripts/cplat/appship.py:414`, `:425` (`--gitops-pr`) | covered line `... ; nothing to commit`, no clone or `git switch`, list survives `check_session` restart and resume |
| AC-279.5 | met | `test_279_merge_recorded.py::test_a_pr_that_lands_with_the_system_ship_is_neither_waited_for_nor_merged`, `::test_a_draft_dev_pr_of_a_joint_run_is_not_marked_ready_by_the_component_ship`, `::test_land_merges_the_component_pr_and_leaves_the_dev_pr`; `test_279_gitops_existing_pr.py::test_use_appends_the_system_ship_note_for_a_joint_run_pr` | `scripts/cplat/ship.py:2273`, `scripts/cplat/gitops_cover.py:118` (`with_system`) | `ship.land` merges only the component PR and prints the "lands with the system ship (spec 144)" line; the single merge by `system ship land` is existing spec 144 behaviour, unchanged |
| AC-279.6 | met | `test_279_gitops_existing_pr.py::test_gitops_pr_validates_commits_signed_off_pushes_and_opens_the_draft_pr`, `::test_a_red_validation_exits_1_with_the_end_of_its_output_and_commits_nothing`, `::test_the_checkout_lies_outside_the_git_dir_below_the_state_home`; `test_279_appship_headless.py::test_a_component_ship_session_gets_the_gitops_root_as_a_directory_it_may_edit`, `::test_the_session_gets_no_other_edit_rule_outside_its_clone`, `::test_other_commands_get_neither_the_directory_nor_the_rules`; `tests/cplat/test_headless_gitops_dir_unit.py` | `scripts/cplat/ship.py:2233`–`2239` (validate, `add -A`, `commit -s -m <title>`), `scripts/cplat/gitops_cover.py:126` (`gitops_root`), `scripts/cplat/headless.py:297` (`gitops_edit_dirs`), `scripts/cplat/headless.py:605`–`610` (`--add-dir`, `Edit`/`Write` rules) | validate runs in the checkout, subject = title, `Signed-off-by`, push and `--draft`; red: rc 1, output tail, HEAD and index unchanged, no push |
| AC-279.7 | met | `test_279_gitops_existing_pr.py::test_prepare_without_a_pr_gives_the_task_branch_checkout`, `::test_gitops_pr_with_commits_already_made_pushes_and_opens_the_draft_pr`, `::test_gitops_pr_without_a_change_or_commit_still_refuses`, `::test_ship_pr_still_names_the_gitops_task_without_a_pr`, `::test_a_task_that_a_passed_on_pr_does_not_cover_is_still_refused_by_ship_pr`; `test_279_merge_recorded.py::test_the_ships_own_draft_pr_is_readied_merged_and_its_branch_deleted`, `::test_a_gitops_task_without_a_pr_still_stops_the_merge` | `scripts/cplat/ship.py:2161` (old path after the covered checks), `scripts/cplat/ship.py:858`, `scripts/cplat/ship.py:2310` (own PR keeps `--delete-branch`) | branch `spec/<spec>-g1`, clean tree not validated, refusal names g1 |

## Non-goals

- No search of the system repo for covering PRs: `passed_on` reads only the system ship state and `gitops_prs` (`gitops_cover.py:95`); `gitops use` takes an explicit URL. ✔
- No content judgement: `reasons` compares repo, base, state and paths only (`gitops_cover.py:59`). ✔
- No commits added to an existing PR: `gitops pr` refuses a recorded task (`ship.py:2227`). ✔
- No conflict resolution: a conflict in the slot still escalates via `appship_merge.Conflict` (`ship.py:2305`). ✔
- No general git permission for sessions: headless adds only `Edit`/`Write` for the gitops root, no `Bash(git …)` rule (`headless.py:608`). ✔
- No template-owned layout changes. ✔

## Deviations from the plan

- `docs/rules/plugins/component/references/ship-gitops.yml` is in no task's `files`: the rule register entry that `cplat platform rules check` requires for the new instruction in `ship-gitops.md` (CLAUDE.md, spec 168). Acceptable.
- `tests/cplat/test_279_*.py` and `tests/cplat/gitops279_support.py` are in no task's `files`: the frozen acceptance tests and their seams. Acceptable.
- `headless.gitops_edit_dirs` is a helper the plan did not name; it implements t4's notes exactly. Acceptable.
- All six tasks are `done: true`; no `ux.md` (platform spec without screens).

## Contract

Matches `design.md`: covers check order and texts, URL form, `use`/`prepare`/`pr` lines, state keys (`recorded`, `opened_by`, `with_system`, `merged`, no `branch`), `--gitops-pr` lines, merge rules (no `--delete-branch`, no `pr edit`, `delete_branch=False` in the slot), headless `--add-dir` and `//`-rooted rules, the escalation wording in `dispatch_build_claim.py:194`. `gitops pr` applies `caller_title` before the commit (`ship.py:2222`). ✔

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_279_gitops_existing_pr.py` | assertions kept | `test_every_page_of_the_file_list_is_read` and `test_a_host_other_than_github_com_is_passed_to_the_api_call` took the first `gh api` call (the org-secrets read of ship start); they now pick the `pulls/<n>/files` call | no: the same assertions (`--paginate`, no / given `--hostname`) now hit the call the criterion is about, which is stricter than before |

## Mutation check (report only)

7 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

6 of 7 mutants of the changed code were caught by the acceptance tests (86 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/gitops_cover.py:30 True → False`
