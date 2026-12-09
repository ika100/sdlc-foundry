# Verification — 237 The coordinator diagnoses in a subagent and releases a system in one call

**Result:** pass
**Commit:** 55241fcd · **Base:** bb434d3f · **Trace:** 8/8 criteria named by tests · **Cycle:** 2 (since cycle 1, only `scripts/cplat/sysrelease_wait.py` and `tests/cplat/test_237_wait.py` changed)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-237.1 | met | `tests/cplat/test_237_prompts.py::test_every_prompt_of_the_list_points_to_the_diagnosis_agent_ac_237_1`, `::test_every_prompt_names_the_triggers_of_the_diagnosis_ac_237_1`, `::test_the_agent_exists_on_sonnet_ac_237_1` | `plugins/component/commands/release.md:99`, `plugins/component/commands/ship.md:21`, `plugins/system/commands/ship.md:22`, `plugins/system/commands/release.md:23`, `plugins/instance/commands/promote.md:17`, `plugins/shared/agents/diagnose.md:5` | Each sentence lists only the triggers and says exactly one `shared:diagnose`. The brief holds the command line, the output and the repo path. No log or command runs before the reply. The tests check structure only, as AC-237.3 requires. Unchanged since cycle 1 |
| AC-237.2 | met | `test_237_prompts.py::test_the_agent_cannot_change_anything_ac_237_2`, `::test_the_agent_replies_with_a_verdict_a_fix_and_evidence_in_15_lines_ac_237_2`, `::test_the_agent_is_told_never_to_rerun_or_file_or_push_ac_237_2`, `::test_a_false_alarm_never_passes_a_refused_gate_in_any_prompt_ac_237_2` | `plugins/shared/agents/diagnose.md:4,26-38,42`, plus the false-alarm clause in each A1 sentence | The tools are Read, Grep, Glob and Bash, with no Edit or Write. The prompt forbids edit, commit, push, tag, merge, rerun and filing an issue. Unchanged |
| AC-237.3 | met | `test_237_prompts.py::test_every_changed_prompt_has_a_register_entry_of_source_1264_with_a_reason_ac_237_3`, `::test_the_agent_and_the_new_command_have_register_files_ac_237_3`, `::test_the_rule_register_checks_and_the_prompts_stay_within_their_size_ac_237_3` | `docs/rules/plugins/*/commands/*.yml` R40/R4, `docs/rules/plugins/shared/agents/diagnose.yml`, `docs/rules/register.yml:6-7,79-83` | The baseline went from 415271 to 422060 through `rules rebaseline` (e5ea8605), with both benchmark runs recorded. Unchanged |
| AC-237.4 | met | `tests/cplat/test_237_start.py` (all 10 tests) | `scripts/cplat/sysrelease.py:134-193`, `scripts/cplat/cplat.py:89` | Covered: the release and skip lines, `nothing to release`, the refusal in another shape, an existing driver printed again, and a failed spawn. Unchanged |
| AC-237.5 | met | `tests/cplat/test_237_driver.py::test_every_step_of_a_release_runs_in_order_in_its_own_clone_ac_237_5` and 6 more `_ac_237_5` tests | `scripts/cplat/sysrelease_driver.py:117-118,154-214`, `scripts/cplat/sysrelease_followup.py:69-112` | Steps run in order. The tag goes on only after `GREEN:`, and only on the target commit. Nothing merges before the tag. Gates exit 1 stops the component. A clone guard is in place. Unchanged |
| AC-237.6 | met | `tests/cplat/test_237_wait.py::test_timeout_reports_the_time_since_the_drivers_last_step_not_the_call_length_ac_237_6` (new), `::test_no_step_during_the_call_ends_with_timeout_exit_2_naming_component_and_step_ac_237_6`, `::test_the_default_timeout_is_540_seconds_ac_237_6`, plus the DONE, STOPPED, WAIT and no-driver tests | `scripts/cplat/sysrelease_wait.py:39-54` (`_since_last_step`), `:98-147` (`main_wait`; deadline `:108,136-138`; TIMEOUT `:142-147`) | Fixed in cycle 2. `TIMEOUT:` now takes the newest `ended`/`at` stamp across all components and reports the minutes since it. The fallback to the call length applies only when no stamp can be read. The driver writes naive local ISO stamps (`sysrelease.py:45`, `sysrelease_driver.py:110,134`), and the wait reads them as local time, so both sides agree. An `ended: None` is skipped. The new test ages the last steps to 30 and 45 minutes, runs `--timeout 60` and asserts `no driver step for 30–31 min`, not 60 s. That asserts the criterion as written |
| AC-237.7 | met | `test_237_driver.py::test_two_components_…`, `::test_one_component_red_…`, `::test_a_component_with_nothing_new_…`, `::test_gates_exit_1_…`, `::test_a_red_tag_image_job_…`, `::test_a_commit_of_one_component_is_never_looked_up_…` | `scripts/cplat/sysrelease_driver.py:33,217-245`, `tests/cplat/support237.py:149-209` | All six scenarios compare the step sequence with AC-237.5. The 60 s bound comes from the run summary (1534 passed in test-fast). Unchanged |
| AC-237.8 | met (recordable part) | `test_237_prompts.py::test_the_adr_states_the_kill_rule_of_the_measure_ac_237_8`, `::test_the_changelog_fragment_names_the_command_the_agent_and_the_measure_ac_237_8`, `::test_the_journey_doc_maps_the_release_row_to_system_release_ac_237_8` | `docs/adr/144-the-coordinator-diagnoses-in-a-subagent.md:22-25`, `docs/changelog.d/237-system-release-and-diagnosis.added.md`, `docs/USER-JOURNEY.md:336,350` | The token measure is read on the first journey after the release (plan t4 "Done when"). Unchanged |

Departure: two things are judged from the run summary and the plan, not from an assertion. A test cannot assert its own suite's wall time (AC-237.7's 60 s bound), and AC-237.8's journey measure exists only after the release.

## Non-goals

- No existing agent changed model, and the coordinator stays where it was.
- The system release runs no agent gates: a gates exit 1 stops the component with `/component:release`.
- Nothing is promoted, and `comprelease` is unchanged.
- No template-owned layout changed.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_237_wait.py` | AC-237.6: `TIMEOUT:` must give the time since the driver's last step, not the call length. Adds `test_timeout_reports_the_time_since_the_drivers_last_step_not_the_call_length_ac_237_6`. The code fix is 55241fcd in `sysrelease_wait.py` | yes: it asserts 30–31 min from the aged step stamps, against a 60 s call |

## Deviations from the plan

- `tests/cplat/test_plugins_114.py` and `tests/cplat/test_spec_agents.py` changed outside every task's `files`. They update the inventory counts for the new agent and command. Acceptable.
- `docs/adr/144-…md` is outside `files`, as plan t4 states (`cplat adr add` assigns the number). `docs/backlog.md` is generated. Acceptable.
- The spec 229 and #1155/#1181/#1276/#1277 files and fragments came from merges of main. Not judged.
- The cycle 1 contract difference (the `TIMEOUT:` duration) is resolved.
- All tasks are `done: true`. There is no `ux.md`.

## Contract

The `TIMEOUT:` line now matches design.md (wait row 5) and plan t3.

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
