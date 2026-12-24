# Verification — 273 The local web console is removed

**Result:** pass
**Commit:** 10752e60 · **Base:** 9524cb8f (main merged at c1b4f85b) · **Trace:** 9/9 criteria named by `tests/cplat/test_273_console_removed.py`

Review departures:
- Scope: the base 9524cb8f is older than main's merges (specs 247, 274, 257, 125 and fixes). This review covers spec 273's own change,
  `git diff c1b4f85b..HEAD`, plus the merge resolution in `scripts/cplat/cplat.py` and the log path fix (907a897a). Cycle 2 adds one
  commit (10752e60), which touches only the test. The cycle 1 verdicts on code are unchanged.
- AC-273.5: the clause "check-docs.py and rules check pass" is accepted on tests named for other criteria
  (`test_161_docs.py::test_the_repository_docs_pass_the_check_ac_161_1`, `test_168_rules_retired_register.py::test_the_platform_repo_passes_the_rules_check_ac_168_6`).
  Both run exactly those checks in the same suite, so a regression would still fail a test, which is what the TEST LOOSER rule protects.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-273.1 | met | `::test_cplat_notify_continues_from_the_state_the_old_notifier_left_ac_273_1` (line 79), `::test_cplat_notify_once_runs_one_pass_ac_273_1`, `::test_cplat_notify_defaults_to_one_pass_in_the_current_directory_ac_273_1`, `::test_cplat_notify_loop_passes_until_stopped_ac_273_1`, `::test_cplat_notify_refuses_once_and_loop_together_ac_273_1`, `::test_cplat_notify_help_names_the_new_command_ac_273_1`, `::test_the_notifier_kinds_keep_their_value_under_the_new_name_ac_273_1` | `scripts/cplat/cplat.py:116`, `scripts/cplat/notify.py:456` (`run_once`), `scripts/cplat/notify.py:207` (`state_path`, unchanged), `scripts/cplat/notify.py:565` | The new test does not stub `run_once`. It writes the state the old notifier left (escalation already sent on github, slack and desktop) to `notify.state_path("shop")` under `XDG_STATE_HOME`. It then runs `cplat.main(["notify", "--once", ...])` and asserts that nothing is posted, sent to the desktop or opened as an issue. On a second pass with a new `approve` it asserts exactly one Slack post to the webhook naming `013-search`, one desktop notification, no repeat of the escalation, and that the old key is still in the state. The literal path `state/sdlc-foundry/notify/shop.json` is pinned by `test_notify.py:229`. Digests run through the same `process()`, which is unchanged and covered by AC-122.24. Closes the cycle 1 TEST LOOSER finding. |
| AC-273.2 | met | `::test_cplat_ui_notify_points_to_cplat_notify_ac_273_2`, `::test_cplat_ui_says_the_console_was_removed_ac_273_2`, `::test_cplat_platform_ui_says_the_console_was_removed_ac_273_2`, `::test_cplat_platform_without_a_verb_does_not_list_the_console_ac_273_2`, `::test_no_command_table_names_the_console_ac_273_2` | `scripts/cplat/cplat.py:140-151`, `scripts/cplat/cplat.py:163-166` | Exit 2, empty stdout, the exact one-line stderr, and a stub `ui` module or `notify.main` that fails the test if anything starts. |
| AC-273.3 | met | `::test_the_dispatcher_keeps_budget_stuck_and_hold_for_a_linked_repo_ac_273_3`, `::test_the_dispatcher_wording_names_the_systems_notifier_ac_273_5`; `test_167_budget_inbox.py` | `scripts/cplat/dispatch_notify.py:11` (docstring only) | Guard. `KINDS`, `SYSTEM_KINDS` and the routing are unchanged. |
| AC-273.4 | met | `::test_the_console_file_does_not_exist_ac_273_4` (6 paths), `::test_no_console_entry_is_left_in_the_media_list_ac_273_4`, `::test_the_site_has_no_console_page_source_ac_273_4`, `::test_no_code_imports_the_console_ac_273_4` | deleted `scripts/cplat/console/` (22 files), `scripts/cplat/ui.py`, `plugins/platform/commands/ui.md`, `docs/console.md`, `docs/img/console/`; `docs/media.yml`; `site/scripts/sync-docs.mjs` | `test_status_console.py` stays, as design.md says (it checks `system status --json`). |
| AC-273.5 | met | `::test_no_reader_page_names_the_removed_commands_ac_273_5`, `::test_no_reader_page_links_the_console_guide_ac_273_5`, `::test_the_old_console_url_redirects_to_notifications_ac_273_5`, `::test_the_link_check_passes_ac_273_5`, `::test_no_hint_in_the_code_sends_the_person_to_the_console_ac_273_5`, `::test_the_triage_fix_pointer_names_commands_ac_273_5`, `::test_the_rate_limit_hint_names_no_console_ac_273_5`; `test_161_docs.py:39`, `test_168_rules_retired_register.py:79` | `site/redirects.mjs:7`, `scripts/cplat/core.py:353`, `scripts/cplat/triage_act.py:25` | See the departure above. |
| AC-273.6 | met | `::test_the_notifications_guide_holds_events_channels_and_settings_ac_273_6`, `::test_the_notifications_guide_has_a_schedule_example_ac_273_6`, `::test_the_notifications_guide_avoids_the_words_the_4x_scan_refuses_ac_273_6`, `::test_the_notification_hints_point_to_the_new_guide_ac_273_6`, `::test_the_unknown_channel_error_does_not_mention_the_console_ac_273_6` | `docs/notifications.md`, `scripts/cplat/notify_config.py:34`, `scripts/cplat/unattended.py:112` | Covers events, channels, values, `notify.yaml`, quiet hours, digest and `cplat notify --once --repo-dir`. |
| AC-273.7 | met | `::test_the_json_outputs_keep_their_options_ac_273_7`, `::test_the_json_producers_keep_their_fields_ac_273_7`, `::test_the_stage_vocabulary_keeps_its_functions_ac_273_7`; unchanged `test_263_json_outputs_acceptance.py`, `test_status_console.py` | no JSON producer in the diff (`stages.py`, `runlist.py`: docstrings and the cache path only) | Guard. The field pins of spec 263 are unchanged. |
| AC-273.8 | met | `::test_next_and_needs_still_answer_their_help_ac_273_8`, `::test_the_triage_fix_pointer_names_commands_ac_273_5`, `::test_the_rate_limit_hint_names_no_console_ac_273_5`; `test_176_act.py`, `test_rate_limit_137.py` | `scripts/cplat/triage_act.py:25`, `scripts/cplat/core.py:353` | Guard. The hints now name commands. The log path fix changes only how a path wraps. |
| AC-273.9 | met | `::test_the_platform_plugin_has_a_new_major_version_ac_273_9`, `::test_a_new_adr_supersedes_adr_055_ac_273_9`, `::test_a_breaking_fragment_says_what_replaces_the_console_ac_273_9` | `plugins/platform/.claude-plugin/plugin.json:3`, `.claude-plugin/marketplace.json` (2.0.0), `docs/adr/172-console-removed-no-server-no-ui.md:4`, `docs/adr/055-local-console-over-cplat-json.md:3`, `docs/changelog.d/273-local-console-removed.breaking.md` | Spec 247 also takes `platform` to 2.0.0. The plan expected this, so one 6.0 major covers both. |

## Non-goals

No new UI. `notify.yaml`, what is notified and the dispatcher's own notifications are unchanged: only docstrings and the
unknown-channel error text changed. No `--json` output changed. The site's Tools sidebar now shows Notifications where the console page
was. That is the page the spec removes, not a layout change the spec did not ask for. ✔

## Deviations from the plan

- `scripts/cplat/nextscreen.py`, `scripts/cplat/nextbuildscreen.py` and `docs/changelog.d/1666-log-path-in-one-piece.fixed.md` are in
  no task's `files`. They carry the log path fix the person approved. Acceptable.
- `scripts/cplat/runlist.py:307`: the PR cache moved from `…/console/prs.json` to `…/runs/prs.json`, against plan t3. It is an internal
  cache, not a JSON output. Acceptable.
- `docs/specs/122-…`, `124-…`, `137-…`, `243-…` and `225-…/record/*`: A4 bookkeeping the person approved. Acceptable. Follow-up for the
  PR body: strike the remaining console-only criteria of spec 122.
- `tests/cplat/test_130_empty_gates.py`: the `platform` major-bump skip has no end condition. Acceptable for 6.0. Follow-up: limit it to
  the release.
- `scripts/cplat/newsvc.py` (a comment) and `tests/cplat/test_e2e_scope_134.py` (a fixture path) are outside the task files. Acceptable.
- `tests/cplat/test_273_console_removed.py` imports `test_notify` (`World`, `esc`) and `needs_fixtures.need`. This is test reuse, not
  a plan change. Acceptable.
- All five tasks are `done: true`. The contract matches design.md. There is no `ux.md`.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_273_console_removed.py` | AC-273.1: every test stubbed `run_once`, and none checked that `cplat notify` goes on from the old notifier's state without sending again. 10752e60 adds `test_cplat_notify_continues_from_the_state_the_old_notifier_left_ac_273_1`, which uses the real `run_once` and a state file at `notify.state_path`. | yes: nothing already sent is sent again, and a new event goes out on the configured channels (Slack webhook, desktop) through `cplat notify --once` |

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_174_plugin_deps.py` | assertions kept | the platform floor follows the planned 2.0.0; frozen version pins blocked the major bump | no: it tests no AC-273 criterion, and the floor only rises |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_273_console_removed.py` | AC-273.1 | criterion: no state-continuity test. Resolved by 10752e60 (see Tightened). |
| `tests/cplat/test_273_console_removed.py` | AC-273.5 | criterion: check-docs.py and the rules check are not run as AC-273.5 tests. Accepted: `test_161_docs.py:39` and `test_168_rules_retired_register.py:79` run both checks in the same suite. |

## Mutation check (report only)

13 of 18 mutants of the changed code were caught by the acceptance tests (72 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/cplat.py:151 return value → None`
- `scripts/cplat/nextbuildscreen.py:226 return value → None`
- `scripts/cplat/nextscreen.py:75 not dropped`
- `scripts/cplat/nextscreen.py:75 False → True`
- `scripts/cplat/runlist.py:307 return value → None`
