# Verification — 299 Retire the explore commands

**Result:** pass
**Commit:** d41bcd40 · **Base:** d75bba85 · **Trace:** 8/8 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-299.1 | met | `tests/cplat/test_299_tombstones.py::test_component_explore_is_the_one_line_tombstone_byte_for_byte_ac_299_1`, `::test_system_explore_is_the_one_line_tombstone_byte_for_byte_ac_299_1`, `::test_a_tombstone_runs_nothing_and_the_model_cannot_start_it_ac_299_1` | `plugins/component/commands/explore.md:1-8`, `plugins/system/commands/explore.md:1-8` | byte-for-byte against the design's contract; `disable-model-invocation: true`, no `allowed-tools`, no `$ARGUMENTS` |
| AC-299.2 | met | `tests/cplat/test_299_tombstones.py::test_the_only_tombstones_in_the_marketplace_are_the_two_explore_commands_ac_299_2`, `::test_the_marketplace_has_no_app_and_no_gitops_plugin_and_no_folders_ac_299_2`, `::test_shared_and_svc_stay_installable_without_commands_ac_299_2` | `plugins/*/commands/explore.md:3` (`moved-to:`), `.claude-plugin/marketplace.json` | old AC-274.1 tombstone test deleted (superseded, A9) |
| AC-299.3 | met | `tests/cplat/test_299_prompts.py::test_the_suggested_answer_is_the_most_likely_reading_with_other_readings_ac_299_3`, `::test_an_ambiguous_request_is_a_normal_question_with_a_recommended_reading_ac_299_3`, `::test_the_product_manager_names_no_explore_or_decided_block_ac_299_3`, `::test_the_spec_format_names_no_decided_block_and_no_explore_mark_ac_299_3`, `::test_no_prompt_outside_the_two_tombstones_names_a_retired_part_ac_299_3` | `plugins/svc/agents/product-manager.md:25` (rule 3(d)), `plugins/component/commands/spec.md:55`, `plugins/system/commands/spec.md:46` | the earlier TEST LOOSER is resolved by 9b0ae65f: the test now asserts "most likely reading" and "one or two other readings as alternatives"; the discard path and `spec discard` are gone from every prompt, so the draft is kept |
| AC-299.4 | met | `tests/cplat/test_299_triage.py` (3 tests), `tests/cplat/test_299_prompts.py::test_the_triage_prompt_names_no_explore_command_and_keeps_the_issue_in_the_queue_ac_299_4`, `tests/cplat/test_176_act.py::test_a_too_open_row_names_no_command_and_has_no_next_step_ac_299_4` | `scripts/cplat/triage_view.py:35,38`, `scripts/cplat/triage_act.py:30` (explore branch of `_next`/`_choice` removed), `plugins/issue/commands/triage.md:39` | asserts overview, confirm and result texts, `next` = `nothing`, the default choice, `writes() == []`, next batch lists #7 again. The `too-open` display name is gone (7ace6f94); the class stays `needs-exploring` as A1 says. The test forbids `explore` instead of `explor` (user-approved, see below) |
| AC-299.5 | met | `tests/cplat/test_299_cplat.py::test_cplat_explore_exits_2_with_the_one_line_pointer_ac_299_5` (4 argv cases), `::test_the_usage_text_has_no_explore_line_and_spec_related_works_as_before_ac_299_5`, `::test_spec_new_explored_is_a_usage_error_and_creates_nothing_ac_299_5`, `::test_spec_discard_is_a_usage_error_and_removes_nothing_ac_299_5`, `::test_the_explore_stop_benchmark_is_a_usage_error_and_starts_nothing_ac_299_5`, `tests/cplat/test_spec_related.py` | `scripts/cplat/cplat.py:150-151`, `scripts/cplat/spec.py:1775,1937-1939`, `scripts/cplat/spec_related.py`, `scripts/cplat/runs_bench.py:553` | exact stderr line, exit 2, empty stdout, nothing created/removed/started |
| AC-299.6 | met | `tests/cplat/test_299_cplat.py::test_an_explored_true_line_stays_accepted_and_list_json_has_no_explored_field_ac_299_6`, `::test_the_retro_report_has_no_explore_section_and_no_kill_rule_ac_299_6`, `::test_an_old_stored_report_with_an_explore_key_renders_without_it_ac_299_6` | `scripts/cplat/spec.py` (no `explored` reader or row field), `scripts/cplat/retro.py:99-101`, `scripts/cplat/retro_report.py:440-442` | the 18 real `explored: true` lines are unchanged (no other spec.md in the diff) |
| AC-299.7 | met | `tests/cplat/test_299_prompts.py::test_check_accepts_notes_and_a_decided_in_explore_assumption_ac_299_7`, `::test_notes_are_no_criteria_and_a_changed_note_keeps_the_hash_ac_299_7`, `::test_the_format_and_the_architect_keep_notes_and_departures_ac_299_7` | `plugins/svc/skills/spec-format/references/spec.md:79`, `plugins/svc/agents/architect.md` ("Departs from note"), `scripts/cplat/spec.py` (notes handling unchanged) | guard |
| AC-299.8 | met | `tests/cplat/test_299_records.py` (5 tests) | `docs/adr/107-explore-hands-its-decisions-to-the-spec-inline.md`, `docs/adr/README.md`, `docs/changelog.d/299-retire-the-explore-commands.breaking.md:1-10`, `scripts/check-docs.py:92`, reader pages, `docs/img/spec-documents.svg` | prompt size asserted `<= 428015 - 6000` (reported 420001 after the reverts); limit 428,035 not raised (`docs/rules/register.yml` untouched); ADR figures asserted |

## Non-goals

- No replacement command, mode or question style added. ✔
- No new triage class, label or display name; the class stays `needs-exploring`. ✔
- Finished specs, released changelog sections, retro reports and benchmark records not rewritten. ✔
- Tombstones kept. ✔
- No template-owned layout (header, footer, navigation) changed. ✔

## Deviations from the plan

- The `too-open` display name from the previous verification is removed (7ace6f94); resolved.
- `plugins/component/commands/spec.md` (F): the summary block reads as on `main` again (010e3ec3); d41bcd40 moves the hand-over paragraph below the block, with the wording unchanged. Acceptable.
- `plugins/svc/agents/product-manager.md:25` (rule 3): after the user's revert decision (recorded in 948481fe), 14198cc1 changed the assumption format again, from `` as `- **A<n>** … AC-…)`, so that `` to `as the bullet - **A<n>** … AC-…) so that` (no backticks, no comma). The commit says a pin check needs it. The pinned substring of `tests/cplat/test_149_decide_by_default.py:37` is still there and the meaning is the same, but the recorded answer says rule 3 reads "as on main again", and it does not. **Acceptable only if disclosed:** say in the PR that rule 3 differs from `main` in these two characters of markup, and why.
- All changed files are in some task's `files`; every task is `done: true`. ✔
- `docs/rules/plugins/svc/skills/spec-format/references/spec.yml` is in t7's `files` but unchanged; acceptable (no rule quoted the changed sentence).

## Contract

Matches `design.md` for the tombstones, the `cplat` table, the triage texts, the retro, the fragment and ADR-107. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_299_prompts.py` (9b0ae65f) | the tests did not check the most likely reading with alternatives | yes: pins "the suggested answer is the most likely reading of the request" and "with (one or two\|1-2) other readings as alternatives" in the product-manager, and "suggested answer first" in the spec command |

## User-approved test change

| File | Change | Looser than the criterion |
|---|---|---|
| `tests/cplat/test_299_triage.py` | forbids `explore` (the commands) instead of `explor`, so the class name `needs-exploring` may appear, as A1 decides (recorded with `test-diff --approve`) | no: AC-299.4 forbids naming or offering an explore command, which `"explore" not in` still catches |

## Mutation check (report only)

8 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

4 of 8 mutants of the changed code were caught by the acceptance tests (50 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/retro_report.py:441 0 → 1`
- `scripts/cplat/spec.py:1503 0 → 1`
- `scripts/cplat/spec.py:1939 0 → 1`
- `scripts/cplat/spec_related.py:10 10 → 11`
