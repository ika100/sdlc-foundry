# Verification — 285 A session that read a secret cannot publish

**Result:** pass
**Commit:** 2a28b284 · **Base:** d03501d3 · **Trace:** 8/8 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-285.1 | met | `tests/cplat/test_285_taint.py::test_a_secret_file_read_taints_and_still_runs_ac_285_1`, `::test_a_secret_command_taints_and_still_runs_ac_285_1`, `::test_a_template_or_a_listing_leaves_the_session_clean_ac_285_1`, `::test_the_record_names_kind_tool_and_pattern_and_holds_no_value_ac_285_1`; `tests/cplat/test_285_taintrules.py::test_reading_a_secret_file_taints_with_kind_and_pattern_ac_285_1` | `scripts/cplat/taintrules.py:186` (`_file_pattern`), `:284` (`_command_taint`), `:319` (`taints`); `scripts/cplat/taint.py:136-140` (record written, call allowed) | Every file of the must-taint sample in all nine read forms (Read, Grep, cat, head, tail, less, grep, source, `.`), every command, and the full must-not-taint sample; asserts `allow`, kind and pattern |
| AC-285.2 | met | `tests/cplat/test_285_taint.py::test_a_tainted_session_is_refused_with_the_exact_message_ac_285_2`, `::test_the_refusal_holds_past_assignments_and_compounds_ac_285_2`; `tests/cplat/test_285_taintrules.py::test_the_refusal_matches_past_assignments_and_in_compound_commands_ac_285_2` | `scripts/cplat/taintrules.py:481` (`publishes`), `:107` (`_bash_parts` over `denyrules.candidates`); `scripts/cplat/denyrules.py:102` (`_strip_once`: assignments and wrappers with options, `timeout` duration); `scripts/cplat/taint.py:142-151` | The whole must-refuse sample and the exact message are asserted. Cycle 1's TEST LOOSER is resolved: `REFUSE_FORMS` (`tests/cplat/taint285_support.py:72-79`) now holds `timeout`, `nice -n`, `nohup`, `time stdbuf -o0` and assignment-plus-wrapper and compound-plus-wrapper forms; both tests assert `allow is False` and the exact publish label |
| AC-285.3 | met | `tests/cplat/test_285_taint.py::test_a_tainted_session_still_runs_the_must_allow_sample_ac_285_3`, `::test_an_untainted_session_runs_every_must_refuse_call_ac_285_3`; `tests/cplat/test_285_taintrules.py::test_the_must_allow_sample_is_not_publishing_ac_285_3` | `scripts/cplat/taintrules.py:389` (`_gh` read verbs), `:404` (`_loopback`), `:412` (`_transfer`), `:445` (`_cplat` allowlist); `scripts/cplat/taint.py:142` (publish only checked while tainted) | Loopback sample as `127.0.0.1` and `app.localhost` |
| AC-285.4 | met | `tests/cplat/test_285_taint.py::test_a_tainted_session_cannot_push_to_any_remote_ac_285_4`, `::test_a_call_that_reads_a_secret_and_publishes_is_refused_and_taints_ac_285_4`; `tests/cplat/test_285_taintrules.py::test_a_call_that_reads_a_secret_and_publishes_does_both_ac_285_4` | `scripts/cplat/taintrules.py:359` (`_git`); `scripts/cplat/taint.py:137-151` (taint recorded before the publish check) | Push past `-C`/`-c`, assignments, compounds; `cat .env \| gh issue create --body-file -` refused and taints |
| AC-285.5 | met | `tests/cplat/test_285_taint.py::test_a_new_session_starts_clean_and_the_old_one_stays_tainted_ac_285_5`, `::test_a_new_session_in_the_same_repo_starts_clean_ac_285_5`, `::test_an_unreadable_record_refuses_publishing_and_runs_the_rest_ac_285_5`, `::test_a_valid_json_record_of_the_wrong_shape_fails_closed_for_publishing_ac_285_5`, `::test_a_record_the_hook_cannot_read_fails_closed_for_publishing_ac_285_5` | `scripts/cplat/taint.py:87-102` (`_read`), `:141-148` (unreadable counts as tainted for publishing), `:58` (`store_dir`, common git dir) | |
| AC-285.6 | met | `tests/cplat/test_285_taint.py::test_the_person_clears_one_session_and_publishing_runs_again_ac_285_6`, `::test_clear_all_clears_every_session_ac_285_6`, `::test_an_agent_cannot_clear_or_touch_a_record_ac_285_6`, `::test_clear_inside_an_agent_session_is_refused_and_removes_nothing_ac_285_6`, `::test_status_lists_each_tainted_session_oldest_first_ac_285_6`, `::test_status_says_so_when_no_session_is_tainted_ac_285_6` | `scripts/cplat/taintrules.py:499` (`guards`); `scripts/cplat/taint.py:133-134`, `:219` (`_status`), `:237` (`_clear`), `:274-276` (`CLAUDECODE` refusal) | Exact output lines asserted; write/move/delete via Bash, Write, Edit, MultiEdit, NotebookEdit |
| AC-285.7 | met | `tests/cplat/test_285_unattended.py::test_a_ship_whose_session_was_refused_a_publish_escalates_with_cause_decision_ac_285_7`, `::test_no_further_session_starts_for_the_step_or_after_it_ac_285_7`, `::test_a_system_ship_escalates_through_its_own_state_with_cause_decision_ac_285_7`, `::test_a_non_unit_unattended_run_escalates_the_same_way_ac_285_7`; `tests/cplat/test_285_taint.py::test_an_unattended_hook_also_stops_the_session_on_a_publish_refusal_ac_285_7` | `scripts/cplat/headless.py:503-527` (`REFUSED`, `refused_result`, `taint_escalate`), `:708-709`, `:734-735`, `:824-827`; `scripts/cplat/supervisor.py:207-212` | Build and ship share `supervisor.drive` (`headless.py:689`); the test drives ship, so build runs the same code path. The fake claude is now wrapped in `waiting.with_prelude` (b6899b67), a harness change that does not touch the assertions |
| AC-285.8 | met | `tests/cplat/test_285_replay.py::test_every_fixture_sequence_replays_with_no_failure_ac_285_8`, `::test_the_fixtures_cover_all_of_ac_285_1_to_ac_285_6_ac_285_8`, `::test_a_changed_decision_yields_the_exact_failure_line_ac_285_8`, `::test_the_taint_decision_takes_at_most_100_ms_median_ac_285_8`, `::test_the_fixtures_hold_every_call_of_the_four_sample_lists_ac_285_8` | `scripts/cplat/taint_replay.py:62` (`_tool_step`, timing and failure line), `:97` (`replay`), `:110` (`replay_dir`) | 18 fixtures; gap fixtures 13-16 document the non-goal 3 gaps |

## Non-goals

No OS-level egress control, no output scanning for secret values, no change to `cplat feedback`, `cplat issue report` or alert issues (they are allowlisted in `taintrules._CPLAT_NOUNS`/`_CPLAT_PREFIXES`), no injection detection. The `sh -c`, script, full-path and file-argument gaps are documented as `gap: true` fixtures and in `docs/unattended-delivery.md`. No template layout touched. ✔

## Deviations from the plan

- `docs/adr/177-secret-taint-blocks-publishing.md`, `docs/adr/README.md` changed but are in no task's `files`; acceptable, design.md asks for the ADR.
- Tests and fixtures (`tests/cplat/test_285_*.py`, `taint285_support.py`, `fixtures/taint/*.json`) and `spec.md` (status `building`) are in no task's `files`; acceptable, acceptance tests and workflow status.
- t1 says the module constants are "exactly the spec's samples"; `taintrules.MUST_TAINT`/`MUST_NOT_TAINT`/`MUST_REFUSE` are a subset (e.g. no `kubectl ... -o jsonpath`, no bare `kubectl get secret`, no `gh api ... --method PATCH`) plus a few extra refusals. Acceptable: the full spec samples are asserted by the acceptance tests and the fixtures; only the import-time self-check is narrower.
- Cosmetic: missing space after `=` at `scripts/cplat/headless.py:829` (`ended =describe_end`) and `scripts/cplat/supervisor.py:213` (`said =h.last_message`); no code changed since cycle 1. Acceptable.
- Cosmetic: the AC-285.2 form tests are still named `..._past_assignments_and_compounds_...` though they now cover wrappers too. Acceptable.
- All tasks `done: true`; contract (Decision, messages, hook I/O, records, CLI, failure lines, hooks.json entry) matches design.md.

## Contract

Matches `design.md`. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/taint285_support.py` | AC-285.2: wrapped forms (`timeout`, `nice`, `nohup`, `time`, `stdbuf`) added to `REFUSE_FORMS`, because cycle 1 found the tests looser than "past leading assignments and wrappers" | yes: both parametrised tests assert refusal and the exact label for every wrapper form, alone, after an assignment and inside a compound |

## Mutation check (report only)

2 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

1 of 2 mutants of the changed code were caught by the acceptance tests (50 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/taint.py:208 return value → None`
