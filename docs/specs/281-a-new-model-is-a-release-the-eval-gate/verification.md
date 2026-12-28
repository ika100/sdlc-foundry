# Verification — 281 A new model is a release: the eval gate runs on it

**Result:** pass
**Commit:** f4bf21cb · **Base:** 9e211fff · **Trace:** 8/8 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-281.1 | met | `tests/cplat/test_281_model_ids.py::test_a_run_record_holds_the_ids_from_the_transcripts_ac_281_1`, `::test_an_id_the_transcripts_do_not_carry_is_null_never_the_alias_ac_281_1`, `::test_a_benchmark_record_holds_the_ids_next_to_the_alias_ac_281_1`, `::test_a_benchmark_without_transcripts_has_null_ids_ac_281_1`, `::test_from_items_takes_the_most_used_full_id_per_group_and_never_the_alias_ac_281_1` | `scripts/cplat/model_ids.py:31` (`from_items`), `scripts/cplat/runs_usage.py:154`, `scripts/cplat/runs_bench.py:740` | Coordinator and per-subagent IDs come from synthetic transcripts. `coordinator_model` stays `sonnet` next to them. An alias or `<synthetic>` gives `null`. A run that is not `done` and has no sessions gets `{"coordinator": null, "subagents": {}}` |
| AC-281.2 | met | `tests/cplat/test_281_eval_gate.py::test_a_changed_model_id_fails_with_one_line_and_the_commands_ac_281_2`, `::test_the_text_output_names_the_change_once_and_exits_one_ac_281_2`, `::test_the_current_id_is_the_newest_record_with_the_family_ac_281_2`, `::test_a_family_seen_on_one_side_only_is_no_change_ac_281_2`, `::test_the_baseline_is_the_ref_and_a_later_version_is_not_ac_281_2`, `::test_a_failed_benchmark_of_the_ref_is_not_the_baseline_ac_281_2`, `::test_the_store_is_read_for_45_days_ac_281_2`, `::test_real_runs_of_the_ref_are_the_baseline_without_benchmark_ids_ac_281_2` | `scripts/cplat/evalgate.py:185` (`model_diff`), `:199` (`gate`), `:228-229` (model lines first) | Asserts the exact `model sonnet: <old> -> <new>` line, both benchmark commands, exactly 3 failures, the 45-day window, only `done` REF benchmarks as the baseline, and the A1 fallback to real runs |
| AC-281.3 | met | `tests/cplat/test_281_eval_gate.py::test_a_benchmark_on_the_new_model_passes_and_prints_ok_lines_ac_281_3`, `::test_too_many_tokens_fail_naming_both_counts_ac_281_3`, `::test_another_outcome_fails_naming_the_run_ac_281_3`, `::test_a_benchmark_on_the_old_model_does_not_pass_ac_281_3`, `::test_a_benchmark_with_only_one_of_two_new_ids_fails_ac_281_3`, `::test_the_newest_benchmark_of_this_tree_decides_ac_281_3` | `scripts/cplat/evalgate.py:115-128` (`verdict_runs` `need`), `:275` (OK line) | The exact OK line appears per workflow. 1.6M tokens against a 1.0M median fails and names both counts. Exactly 1.5x passes. `escalated` names the run. A run that lacks one of two new IDs fails |
| AC-281.4 | met | `tests/cplat/test_281_eval_gate.py::test_records_without_ids_do_not_fail_the_gate_and_say_so_ac_281_4`, `::test_json_says_not_checked_ac_281_4`, `::test_json_carries_the_models_key_ac_281_2`, `::test_an_unconfigured_run_store_is_no_records_without_a_prompt_change_ac_281_4` | `scripts/cplat/evalgate.py:196`, `:266`, `:260-261` (`--json` `models`) | Both JSON forms (`checked: false` and `checked: true` with `{family, old, new}`) are asserted exactly |
| AC-281.5 | met | `tests/cplat/test_281_eval_gate.py::test_the_release_stops_before_its_branch_with_the_model_lines_ac_281_5`, `::test_a_passing_model_change_is_named_in_the_pr_body_ac_281_5`, `::test_skip_eval_names_the_change_with_no_runs_ac_281_5`, `::test_release_models_never_raises_and_is_empty_without_a_change_ac_281_5`, `::test_release_models_names_the_benchmark_runs_ac_281_5` | `scripts/cplat/platrelease.py:47` (`_preflight`, message at :69-70), `:158` (`_prepare`), `scripts/cplat/evalgate.py:240` (`release_models`) | No local or remote `release/5.5.0` branch and no PR are created. The `Models:` line appears with the run ids, and with `none` under `--skip-eval`, before the `Eval gate skipped` line |
| AC-281.6 | met | `tests/cplat/test_281_retro_and_coordinator.py::test_the_first_run_on_a_new_id_is_one_event_per_family_ac_281_6`, `::test_a_week_without_a_change_has_no_event_ac_281_6`, `::test_each_family_has_its_own_event_and_records_are_deduped_ac_281_6`, `::test_the_report_lists_the_event_and_renders_the_section_after_agents_ac_281_6`, `::test_a_week_without_a_change_says_none_ac_281_6`; `tests/cplat/test_retro_model_changes_unit.py` | `scripts/cplat/model_ids.py:69` (`changes`), `scripts/cplat/retro_report.py:467`, `:658` | One event per family, with old ID, new ID, date and the run id of the first run that used the new ID (`m-new-1`, not the later `m-new-2`). Shown in the private and public renderings |
| AC-281.7 | met | `tests/cplat/test_281_retro_and_coordinator.py::test_a_full_id_is_accepted_ac_281_7`, `::test_a_full_id_in_a_settings_file_is_used_ac_281_7`, `::test_a_full_id_in_the_per_workflow_map_is_used_ac_281_7`, `::test_any_other_value_is_refused_naming_both_forms_ac_281_7`, `::test_settings_refuse_a_bad_value_anywhere_and_keep_a_good_one_unchanged_ac_281_7`, `::test_a_benchmark_runs_on_a_full_id_and_records_it_ac_281_7`, `::test_a_benchmark_refuses_another_value_before_anything_starts_ac_281_7`; `tests/cplat/test_281_model_ids.py::test_a_full_id_is_claude_dash_with_a_family_ac_281_7`; `tests/cplat/test_settings_model_id_unit.py` | `scripts/cplat/settings.py:58-60`, `scripts/cplat/model_ids.py:23` (`is_full_id`), `scripts/cplat/runs_bench.py:579`, `scripts/cplat/headless.py:579,619` | The full ID goes unchanged to `claude --model` and into the benchmark record. Headless records `coordinator_model` without checking its value (`headless.py:619`). Refusals happen before `runlog.start`, any session or any benchmark record, and the message names `sonnet, opus or haiku` and `claude-<…>`. The open test-review finding is judged below |
| AC-281.8 | met | `tests/cplat/test_151_eval_gate.py::test_no_prompt_and_no_model_change_needs_no_benchmark_ac_281_8` | `scripts/cplat/evalgate.py:279` | Exact text `OK: no prompt and no model changed since the last release; no benchmark needed`, exit 0, no failures. It replaces the AC-151.1 test, as the design says |

## AC-281.7: open test-review finding (spec says any `claude-` ID, design narrows it to IDs that name a family)

Judged acceptable, so the verdict is `met`. The criterion accepts "a full model ID starting with `claude-`". The noun is *full model ID*, and "starting with `claude-`" describes it. `claude-4`, `claude-` and the typo `claude-sonet-4` are not model IDs. Every real Anthropic ID names its family, and A2 defines families as `opus`, `sonnet` and `haiku`. design.md, "Decisions", records this reading on purpose: a typo should be refused before a session starts, instead of failing inside Claude Code. The narrowing keeps AC-100.5's `claude-4` refusal test green. The cost is that a future model family named outside these three would be refused until `FAMILIES` is extended. The gate could not compare such a family either, so this is consistent. The test name in the finding (`test_an_alias_or_a_full_id_is_accepted_ac_281_7`) does not exist on this branch. The matching tests are `test_a_full_id_is_accepted_ac_281_7` and `test_any_other_value_is_refused_naming_both_forms_ac_281_7`.

## Non-goals

- The gate starts no session and calls no model: `gate()` reads only `records(WINDOW_DAYS)` (`evalgate.py:199`). ✔
- No automatic rollback. Pinning the subagents is documented (`docs/unattended-delivery.md`, `site/src/content/docs/concepts/agents.md`), not automated. ✔
- The token limit (1.5x), the default workflows and the benchmark tasks are unchanged. ✔
- `ux-plan` and `test-review` are not asked for by a model change: `need` applies only to `WORKFLOWS`, and the opt-in workflows come only from their own triggers (`evalgate.py:214-224`). ✔
- No model change entry in the changelog. The fragment describes the feature, not a model change. ✔
- No template-owned layout change (header, footer, navigation). The site edit is one bullet of text. ✔

## Deviations from the plan

- Files in no task's `files`: `tests/cplat/test_281_*.py`, `tests/cplat/support281.py` (acceptance tests the testers own); `tests/cplat/test_151_eval_gate.py` (the AC-151.1 test replaced by AC-281.8, as design.md "Tests the testers own" says); `tests/cplat/test_222_ux_measured.py` (its stub now replaces `evalgate.gate`, because `main` calls `gate`; the assertions are unchanged); `docs/adr/176-model-ids-gate-releases.md` and `docs/adr/README.md` (ADR-176, named in design.md); `docs/specs/100-*/spec.md` and `docs/specs/151-*/spec.md` (marking AC-100.5 and AC-151.1 as superseded, as the criteria say). All acceptable.
- `runs_bench.main` checks `--model` with `settings._check` before any git call (`runs_bench.py:579`). design.md does not name this, but it implements "refused before anything starts" for a benchmark. Acceptable.
- Every task has `done: true`. No `ux.md` (platform shape).

## Contract

Matches design.md: `model_ids` API, `Gate`/`ModelChange`/`StoreUnset`, `gate`/`check`/`release_models`/`model_diff` signatures, `verdict_runs(need, prompts_changed)` (callers without `need` behave as before), text order and the `--json` `models` key, the preflight message, `Models:` lines, the retro `model_changes` key and section, and the refusal message. ✔

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `test_an_alias_or_a_full_id_is_accepted_ac_281_7` (as the tests are now: `test_a_full_id_is_accepted_ac_281_7`, `test_any_other_value_is_refused_naming_both_forms_ac_281_7`) | AC-281.7 | The spec says any `claude-` ID, and the design narrows it to IDs that name a family. Judged acceptable, see the AC-281.7 section above. |

## Test run

test-fast is green except `test_172_quiet`. That failure comes from the environment: the template runner lacks the `platform_test_limit` module, and this branch does not touch it. `devbox run ci` is green.

## Mutation check (report only)

16 of 20 mutants tested in 89 s (time budget of 90 s, `--budget`); the score covers the tested ones.

14 of 16 mutants of the changed code were caught by the acceptance tests (88 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/evalgate.py:265 and → or`
- `scripts/cplat/evalgate.py:261 2 → 3`
