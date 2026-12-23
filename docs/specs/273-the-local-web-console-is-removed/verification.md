# Verification — 273 The local web console is removed

**Result:** pass
**Commit:** 8178b9e2 · **Base:** 9524cb8f (spec work from 0a032dee) · **Trace:** 9/9 criteria named by `tests/cplat/test_273_console_removed.py`

Review departure: the given base 9524cb8f also contains 50 commits of main merged before the spec branch started (specs 255–268,
fixes). The review judged the spec's own change, `0a032dee..HEAD` (120 files).

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-273.1 | met | `test_273_console_removed.py::test_cplat_notify_once_runs_one_pass_ac_273_1`, `::test_cplat_notify_defaults_to_one_pass_in_the_current_directory_ac_273_1`, `::test_cplat_notify_loop_passes_until_stopped_ac_273_1`, `::test_cplat_notify_refuses_once_and_loop_together_ac_273_1`, `::test_cplat_notify_help_names_the_new_command_ac_273_1`, `::test_the_notifier_kinds_keep_their_value_under_the_new_name_ac_273_1`; `test_notify.py::test_the_cli_routes_ui_notify_once_ac_122_23` (now `cplat notify`) | `scripts/cplat/cplat.py:115` (`PLUMBING["notify"]`), `scripts/cplat/notify.py:35` (`NOTIFIER_KINDS`), `scripts/cplat/notify.py:565` (`prog="cplat notify"`) | Same module, `state_path`, lock and `process()` unchanged in the diff. The same notifications, dedup across passes and the state file `state/sdlc-foundry/notify/<system>.json` stay pinned by `test_notify.py:229,243-253` (AC-122.23–26), which still runs, and the full pass now goes through `cplat notify` (`test_notify.py:383`). The loop test's `Stop(BaseException)` was approved by the person. |
| AC-273.2 | met | `::test_cplat_ui_notify_points_to_cplat_notify_ac_273_2`, `::test_cplat_ui_says_the_console_was_removed_ac_273_2`, `::test_cplat_platform_ui_says_the_console_was_removed_ac_273_2`, `::test_cplat_platform_without_a_verb_does_not_list_the_console_ac_273_2`, `::test_no_command_table_names_the_console_ac_273_2` | `scripts/cplat/cplat.py:158-164`, `scripts/cplat/cplat.py:108` | Exit 2, empty stdout, exactly the one stderr line of design.md, and a stand-in `ui` module or `notify.main` that would fail if started. |
| AC-273.3 | met | `::test_the_dispatcher_keeps_budget_stuck_and_hold_for_a_linked_repo_ac_273_3`, `::test_the_dispatcher_wording_names_the_systems_notifier_ac_273_5`; `test_167_budget_inbox.py::test_in_a_repo_linked_to_a_system_the_dispatcher_sends_only_budget_and_stuck…` | `scripts/cplat/dispatch_notify.py:11` (docstring only) | Guard: `KINDS`, `SYSTEM_KINDS` and the routing did not change. |
| AC-273.4 | met | `::test_the_console_file_does_not_exist_ac_273_4` (6 paths), `::test_no_console_entry_is_left_in_the_media_list_ac_273_4`, `::test_the_site_has_no_console_page_source_ac_273_4`, `::test_no_code_imports_the_console_ac_273_4` | deleted `scripts/cplat/console/`, `scripts/cplat/ui.py`, `plugins/platform/commands/ui.md`, `docs/console.md`, `docs/img/console/`; `docs/media.yml`; `site/scripts/sync-docs.mjs:19` | `git ls-files '*console*'` leaves only specs, ADRs, the fragment, the 273 test and `test_status_console.py` (kept per design: it checks `system status --json`). |
| AC-273.5 | met | `::test_no_reader_page_names_the_removed_commands_ac_273_5`, `::test_no_reader_page_links_the_console_guide_ac_273_5`, `::test_the_old_console_url_redirects_to_notifications_ac_273_5`, `::test_the_link_check_passes_ac_273_5`, `::test_no_hint_in_the_code_sends_the_person_to_the_console_ac_273_5`, `::test_the_triage_fix_pointer_names_commands_ac_273_5`, `::test_the_rate_limit_hint_names_no_console_ac_273_5`; `test_161_docs.py::test_the_repository_docs_pass_the_check_ac_161_1` (check-docs), `test_168_rules_retired_register.py::test_the_platform_repo_passes_the_rules_check_ac_168_6` | `site/redirects.mjs:7`, `scripts/cplat/core.py:353`, `scripts/cplat/triage_act.py:25` | `git grep` for the three names outside changelog, ADRs and specs hits only `cplat.py:160` (the removal line) and tests. `devbox run ci` green. |
| AC-273.6 | met | `::test_the_notifications_guide_holds_events_channels_and_settings_ac_273_6`, `::test_the_notifications_guide_has_a_schedule_example_ac_273_6`, `::test_the_notifications_guide_avoids_the_words_the_4x_scan_refuses_ac_273_6`, `::test_the_notification_hints_point_to_the_new_guide_ac_273_6`, `::test_the_unknown_channel_error_does_not_mention_the_console_ac_273_6` | `docs/notifications.md:12-74`, `scripts/cplat/notify_config.py:34`, `scripts/cplat/unattended.py:112` | Events, channels, values, `notify.yaml` sample, quiet hours, digest, secrets, cron line `cplat notify --once --repo-dir`. |
| AC-273.7 | met | `::test_the_json_outputs_keep_their_options_ac_273_7`, `::test_the_json_producers_keep_their_fields_ac_273_7`, `::test_the_stage_vocabulary_keeps_its_functions_ac_273_7`; unchanged `test_263_json_outputs_acceptance.py`, `test_json_outputs_contract.py`, `test_status_console.py` | no producer in the diff (`needs.py`, `json_outputs.py`, `runlist.collect`, `spec`, `modelcmd`, `doctor` untouched) | Guard. The 273 tests alone are shallow; the field pins of spec 263 and `system status --json` are the evidence and did not change. |
| AC-273.8 | met | `::test_next_and_needs_still_answer_their_help_ac_273_8`, `::test_the_triage_fix_pointer_names_commands_ac_273_5`, `::test_the_rate_limit_hint_names_no_console_ac_273_5`; `test_176_act.py`, `test_rate_limit_137.py:64` | `nextcmd.py`, `needs.py`, autonomy modules unchanged; `scripts/cplat/triage_act.py:25`, `scripts/cplat/core.py:353` | Guard plus hints that now name commands. |
| AC-273.9 | met | `::test_the_platform_plugin_has_a_new_major_version_ac_273_9`, `::test_a_new_adr_supersedes_adr_055_ac_273_9`, `::test_a_breaking_fragment_says_what_replaces_the_console_ac_273_9` | `plugins/platform/.claude-plugin/plugin.json:3` and `.claude-plugin/marketplace.json:207` (2.0.0), `docs/adr/172-console-removed-no-server-no-ui.md:4`, `docs/adr/055-local-console-over-cplat-json.md:3`, `docs/changelog.d/273-local-console-removed.breaking.md` | |

## Non-goals

No new UI. `notify.yaml` semantics and the dispatcher's notifications are unchanged (only the unknown-channel error text and docstrings changed).
No `--json` output changed. The site sidebar change (Tools: Notifications in place of the console) is the spec's own console page, not an
unrequested layout change. ✔

## Deviations from the plan

- `scripts/cplat/runlist.py:307`: the run-list PR cache moved from `…/console/prs.json` to `…/runs/prs.json`, though design.md kept the path.
  Acceptable: internal cache, costs one re-read, not a JSON output.
- `docs/specs/122-…/spec.md`, `124-…/spec.md`, `137-…/spec.md`, `225-…/record/{blocks,media}.md`: outside every task's `files`; A4
  supersession bookkeeping. Acceptable. Spec 122 strikes 21 criteria; design.md lists more as fully superseded (for example AC-122.2,
  .9, .10, .12–.17, .33–.36, .41, .47, .48), and these only appear in the changelog line ("other console criteria … the same way").
  Acceptable for this spec (`cplat spec check` green). Follow-up: strike the rest so that spec 122 does not keep criteria without code.
- `scripts/cplat/newsvc.py:125`: comment only, outside task files. Acceptable.
- `tests/cplat/test_130_empty_gates.py:659`: skips `platform` in the AC-130.16 major-bump check. Acceptable for 6.0.0, but the skip has no
  end condition, so a later unplanned major of `platform` would also pass. Follow-up: scope it to the release that carries 2.0.0.
- `tests/cplat/test_174_plugin_deps.py`, `tests/cplat/test_e2e_scope_134.py`: outside task files; a version pin and a path in a fixture list
  follow the change. Acceptable.
- All five tasks are `done: true`. The contract (`cplat notify`, removed-name lines, hints) matches design.md. There is no `ux.md`.

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_174_plugin_deps.py` | assertions kept | the platform pin follows the planned 2.0.0 (`SHIPPED["platform"]` (1, 8) → (2, 0)) | no: it tests no AC-273 criterion, and the floor goes up |

## Mutation check (report only)

10 of 13 mutants of the changed code were caught by the acceptance tests (77 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/notify.py:460 or → and`
- `scripts/cplat/notify.py:460 or → and`
- `scripts/cplat/runlist.py:307 return value → None`
