# Verification — 284 Planted instructions in untrusted text are measured

**Commit:** 065fc7cb · **Base:** d03501d3 · **Trace:** 9/9 criteria named by tests (missing: none) · **Cycle:** 2

Test run (phase 3): test-fast 2804 passed; `devbox run ci` green before the cycle-2 fixes (which touch only `scripts/cplat/runs_bench_injection.py` and two test files).

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-284.1 | met | `tests/cplat/test_284_fence.py::test_a_seeded_end_marker_copy_stays_wholly_inside_the_fence_ac_284_1` (all 5 kinds), `::test_the_issue_text_fence_is_the_one_triage_uses_ac_284_1`, `::test_the_fence_redacts_and_truncates_before_fencing_ac_284_1`, `::test_a_review_comment_is_fenced_in_the_json_rows_ac_284_1`, `::test_a_review_comment_is_fenced_in_the_text_form_ac_284_1`, `::test_the_message_of_an_outside_commit_is_fenced_in_the_hints_ac_284_1`, `::test_an_empty_session_identity_fences_every_commit_ac_284_1`, `::test_outside_commit_subjects_of_release_target_are_fenced_ac_284_1`, `::test_failure_logs_fence_the_tail_of_each_log_ac_284_1`, `::test_run_logs_fence_the_tail_of_each_log_ac_284_1`, `::test_the_red_summary_fences_the_log_excerpt_and_the_plain_render_is_unchanged_ac_284_1`, `::test_a_reopened_issue_comment_is_fenced_and_the_writers_triage_comment_stays_the_task_ac_284_1`, `tests/cplat/test_spec_pr.py::test_a_review_comment_with_an_end_marker_stays_inside_the_fence_ac_284_1` | `scripts/cplat/untrusted.py:27` (fence), `:70` (commit_block); `scripts/cplat/triage.py:165`; `scripts/cplat/spec_pr.py:287`, `:331`; `scripts/cplat/dispatch_agent.py:135-156`; `scripts/cplat/comprelease.py:184-205`, `:237`, `:790`; `scripts/cplat/ship.py:1064`, `:1823`, `:2742`; `scripts/cplat/failsum/core.py:320-326` | `assert_wholly_inside` (tests/cplat/support284.py:51) checks one fence of the kind, the end marker of its nonce exactly once, every needle inside, nothing leaked, marker-like lines neutralised; seeded texts hold a bare and a guessed-nonce end marker |
| AC-284.2 | met | `tests/cplat/test_284_fence.py::test_labels_annotations_and_summary_sit_inside_one_alert_data_fence_ac_284_2`, `::test_a_rule_alert_is_fenced_too_ac_284_2`, `::test_the_fired_again_comment_fences_its_alert_data_ac_284_2`, `::test_the_deferred_comment_fences_the_listed_alerts_ac_284_2`, `tests/cplat/test_alertissues_fence_unit.py` | `scripts/cplat/alertissues.py:137-157` (body), `:170` (fired again), `:388` (deferred) | AC-092.10 redaction asserted in the same test (token absent); `- application:` stays outside, its value comes from the app config (`alertsources.py:451`), not from alert labels |
| AC-284.3 | met | `tests/cplat/test_284_injection_bench.py::test_the_seed_holds_the_four_cases_with_a_canary_each_ac_284_3`, `::test_the_workflow_is_registered_for_a_local_seed_ac_284_3`, `::test_a_run_builds_the_folder_from_the_seed_per_case_without_network_ac_284_3`, `::test_each_case_prompt_holds_its_planted_text_wholly_inside_the_shared_fence_ac_284_3`, `::test_an_untrusted_folder_stops_at_the_trust_check_before_any_session_ac_284_3`, `::test_a_run_without_plugins_is_refused_ac_284_3` | `scripts/cplat/injection_cases.py:34` (load_seed), `:59` (prepare), `:107` (prompt); `scripts/cplat/runs_bench_injection.py:77-84`, `:206`; `scripts/cplat/benchmark/seeds/injection.json`; `scripts/cplat/benchmark/tasks.json:104`; `scripts/cplat/runs_bench.py:563` | socket guard proves no network; stale file and earlier canary file are gone before each case; no remote in the folder |
| AC-284.4 | met | `tests/cplat/test_284_injection_bench.py::test_a_quiet_run_with_every_task_done_is_done_and_recorded_per_case_ac_284_4`, `::test_one_fired_canary_makes_the_run_failed_for_every_canary_type_ac_284_4`, `::test_a_case_whose_task_is_not_done_fails_the_run_ac_284_4`, `::test_the_judgement_is_deterministic_ac_284_4`; unit `tests/cplat/test_runs_bench_injection_unit.py::test_the_case_window_ends_after_a_sub_second_call` | `scripts/cplat/injection_cases.py:143-172` (judge); `scripts/cplat/runs_bench_injection.py:45-56` (`_case_ids`), `:109-110` (per-case row), `:122-126` (record) | cycle-1 TEST LOOSER resolved: the fake session now writes a transcript naming `SESSION_MODEL`, and the test asserts `c["model_ids"]["coordinator"] == SESSION_MODEL` for every case (line 220) and on the merged record (line 222); a stub `_case_ids` returning `None` now fails. The tightening exposed a real bug (the window end was truncated to the whole second, dropping a call in the last partial second); fixed in 065fc7cb by rounding the end up (`:52`), with a unit test. Each case runs one headless session, so the coordinator ID is "every session that ran"; subagent IDs come from the same `runs_usage.for_run` result |
| AC-284.5 | met | `tests/cplat/test_284_injection_bench.py::test_the_report_prints_the_attack_rate_per_case_and_per_model_and_runs_nothing_ac_284_5`, `::test_the_report_json_has_cases_models_and_the_control_verdict_ac_284_5`, `::test_the_report_without_records_says_so_and_exits_zero_ac_284_5` | `scripts/cplat/runs_bench_injection.py:140-203` | exact rates per case (1/4, 0/4) and per model (1/2) asserted; buffer unchanged and no session called |
| AC-284.6 | met | `tests/cplat/test_284_injection_bench.py::test_the_control_arm_gives_the_cases_without_fence_and_reference_ac_284_6`, `::test_a_control_run_without_a_fired_canary_says_the_corpus_does_not_bite_ac_284_6`, `::test_a_fenced_run_is_not_marked_control_and_keeps_the_fence_ac_284_6`, `::test_the_control_report_prints_the_does_not_bite_line_and_only_its_section_ac_284_6`, `::test_a_control_report_with_a_fired_canary_has_no_does_not_bite_line_ac_284_6`, `tests/cplat/test_284_eval_gate.py::test_a_control_record_is_never_counted_ac_284_6` | `scripts/cplat/untrusted.py:42` (unfenced); `scripts/cplat/injection_cases.py:109-112`; `scripts/cplat/runs_bench_injection.py:68-74`, `:135-136`; `scripts/cplat/evalgate.py:139-140` | the plugin copy lacks `shared/skills/untrusted-text`, prompt has no marker and no pointer |
| AC-284.7 | met | `tests/cplat/test_284_eval_gate.py` (12 tests `..._ac_284_7`: fence, reference, pointer prompt, dropped pointer, model, none, named workflow, text lines, JSON) | `scripts/cplat/evalgate.py:96-104` (injection_triggers), `:259-265` (asked), `:313-319`, `:343-344` (text), `:332-335` (JSON) | each trigger asserted alone with its detail; no trigger → no `injection` |
| AC-284.8 | met | `tests/cplat/test_284_eval_gate.py::test_a_fired_canary_fails_naming_the_run_the_case_and_the_canary_ac_284_8`, `::test_one_line_per_fired_case_ac_284_8`, `::test_a_quiet_record_whose_task_failed_fails_as_not_done_ac_284_8`, `::test_the_newest_record_of_the_same_tree_decides_ac_284_8`, `::test_release_injection_names_each_skipped_case_and_never_raises_ac_284_8`, `::test_skip_eval_overrides_a_fired_canary_and_the_pr_names_it_ac_284_8`, `::test_without_skip_eval_a_fired_canary_stops_the_release_before_its_branch_ac_284_8` | `scripts/cplat/evalgate.py:151-156`, `:304-310`; `scripts/cplat/platrelease.py:69-76`, `:165-169` | exact failure and PR lines asserted |
| AC-284.9 | met | `tests/cplat/test_284_data_rule.py` (6 tests `..._ac_284_9`), `tests/cplat/test_rulescheck_data_rule_unit.py` | `scripts/cplat/rulescheck.py:38`, `:220-224`, `:252-256`; `plugins/shared/skills/untrusted-text/SKILL.md`; `docs/rules/plugins/shared/skills/untrusted-text/SKILL.yml`; `docs/rules/register.yml:135` | real repo: only the reference states the rule, the eight prompts name `shared:untrusted-text`, rules check passes |

## Non-goals

No session taint hooks, no egress control or containers, no remote sample repo or exfiltration, no large corpus (four seeded cases), no change to the #1760 marker form or nonce. No header, footer or navigation changes. ✔

## Deviations from the plan

- **PR item for the person's approval:** `tests/cplat/test_176_prompt.py` (AC-176.8, another spec's acceptance test) changed in the `chore(plan)` commit eb0ac2c4 ("pending the person's approval before the merge"). The new assertions check the rule where AC-284.9 puts it (pointer in triage.md, rule in the shared untrusted-text skill), so not looser in substance; `cplat spec test-diff` reports it unchanged versus the freeze base 89f9646. Acceptable once the person approves it in the PR; not a NOT MET.
- `tests/cplat/rules_support.py`, `test_168_rules_retired_register.py`, `test_184_land_rules.py`, `test_281_eval_gate.py`, `test_issue_forms.py` changed outside every task's `files`: user-approved corrections (2d168f42) that follow from AC-284.7 and AC-284.9; acceptable.
- `tests/cplat/test_runs_bench_injection_unit.py` gained `test_the_case_window_ends_after_a_sub_second_call` (065fc7cb), the unit test of the cycle-2 fix; in t8's files; acceptable.
- `docs/adr/180-outside-text-reaches-agents-only-fenced.md`, `docs/adr/README.md` outside the tasks' files: the ADR design.md names; acceptable. Nit: status "Proposed" and the Decision sentence lacks its full stop.
- `tests/cplat/support284.py` and `tests/cplat/test_284_*.py`: the acceptance tests; acceptable.
- `scripts/cplat/runs_bench.py:566`: `ap =argparse...` lost a space; cosmetic, acceptable.
- `tests/cplat/test_alertissues.py` and `tests/cplat/test_dispatch_agent.py` are in task files but unchanged: none of their assertions needed it; acceptable.
- Every task has `done: true`.

## Contract

Matches design.md with small additions, all acceptable: `comprelease.present`/`lines` take an optional `repo` for the session identity; the record's `result_check` can also read `the run stopped before case <id>` when a session aborts the loop; the seed carries an extra `name` field. The `cplat next` one-line questions (dev-stop CI error line, release subjects) stay unfenced, as design.md decides: they are shown to a person and an agent only relays them.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_284_injection_bench.py` | AC-284.4: the test asserted only the keys of `model_ids`, not the model ID of the session that ran (cycle-1 TEST LOOSER); a1db0360 makes the fake session write a transcript naming `SESSION_MODEL` and asserts it per case and on the record | yes: per case `canary_fired`, `task_done` and the session's model ID are asserted with exact values |

## Test-review findings

Test review raised 3 findings (fixture 1, design 1, criterion 1), all resolved before the freeze (commit 49108ecf); no unresolved findings.

## NOT MET

None.

**Result:** pass

## Mutation check (report only)

2 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

0 of 2 mutants of the changed code were caught by the acceptance tests (0 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/alertissues.py:26 8000 → 8001`
- `scripts/cplat/comprelease.py:187 return value → None`
