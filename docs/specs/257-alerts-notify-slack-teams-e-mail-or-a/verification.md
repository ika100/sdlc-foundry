# Verification — 257 Alerts notify Slack, Teams, e-mail or a webhook

**Result:** pass
**Commit:** 638aa72e · **Base:** ac2abd32 (main, merged in at 380c0ee6) · **Trace:** 9/9 criteria named by tests · **Cycle:** 3 (after the land re-plan of t7; cycle 2 at 681389c3 passed)

Main renamed `templates/gitops-app` to `templates/system` before the merge, so every template path below is under `templates/system/`. The acceptance tests `tests/cplat/test_257_notify_config.py` and `tests/cplat/test_257_notify_poll.py` pass (65, from the orchestrator's run summary). Since cycle 2 the only change to the tests is `TEMPLATE = ROOT / "templates" / "system"` (`test_257_notify_config.py:20`, d6587a57), which just follows the rename. The renderer fixture `gitops5` renders `templates/system` (`tests/cplat/system_fixtures.py:20,264`).

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-257.1 | met | `tests/cplat/test_257_notify_config.py::test_a_valid_notify_renders_and_changes_no_rendered_file_ac_257_1`, `::test_a_teams_target_with_every_severity_is_accepted_ac_257_1`, `::test_an_invalid_notify_fails_the_render_with_one_line_naming_the_key_ac_257_1` (15 cases), `::test_the_copy_of_the_renderer_in_the_cluster_template_validates_notify_too_ac_257_1` | `templates/system/scripts/render.py:795` (`validate_notify`, called at :760 and :786); the copy in `templates/cluster-gitops/scripts/system_render.py` is byte-identical (same blob 33f3864d); `scripts/cplat/alertnotify.py:40` (`check_targets`) | With three valid targets the rendered files are byte-equal and `render --check` passes. Every failure case in the spec is asserted as its exact line, with exactly one `notify` line on stderr: unknown `to`, unknown key, missing secret, wrongly named secret, `://` in a value (`the address belongs in the secret <name>`), `address` missing for email, `address` on another target, four targets, and `alerts: false`. |
| AC-257.2 | met | `test_257_notify_config.py::test_notify_adds_a_target_in_one_pr_and_prints_the_secret_step_ac_257_2`, `::test_notify_email_takes_an_address_and_a_second_target_is_added_ac_257_2`, `::test_notify_json_names_the_secret_and_never_a_value_ac_257_2`, `::test_notify_off_removes_every_target_of_the_environment_ac_257_2`, `::test_a_bad_notify_value_changes_nothing_and_names_the_key_ac_257_2`, `::test_notify_needs_an_observability_block_ac_257_2` | `scripts/cplat/systemset.py:90` (`parse_notify`), `:104` (`check_notify`), `:269` (apply, `off` pops `notify`), `:389` (the `gh secret set` step) | The tests assert exactly one PR, the target written, and `gh secret set ALERTS_NOTIFY_PROD_SLACK -R acme/shop-gitops` printed after the PR line. `--notify off` removes every target. The command takes no value input, so it cannot ask for a value or print one. |
| AC-257.3 | met | `tests/cplat/test_257_notify_poll.py::test_a_new_issue_posts_a_webhook_message_with_the_contract_fields_ac_257_3`, `::test_a_slack_target_gets_an_incoming_webhook_text_ac_257_3`, `::test_a_teams_target_gets_an_adaptive_card_ac_257_3`, `::test_an_email_target_sends_one_mail_through_the_smtp_url_ac_257_3`, `::test_a_reopened_issue_posts_a_new_firing_ac_257_3`, `::test_a_reopened_or_fired_again_alert_posts_a_new_firing_ac_257_3`, `::test_a_target_of_another_environment_gets_nothing_ac_257_3` | `scripts/cplat/alertdeliver.py:19` (`FIRING_VERBS` file/reopen/fired-again), `:140` (`firing_message`); `scripts/cplat/alertissues.py` (file, fired-again and reopen actions carry `alert`); `scripts/cplat/alertsend.py:54` (webhook), `:62` (slack), `:73` (teams card), `:97` (email), `:131` (SMTPS) | All three triggers are tested. The webhook body is pinned to exactly the ten fields the spec lists. The Slack text, the Teams Adaptive Card and the email (To, Subject, body with the issue link) are asserted, and the mail goes through the `smtps://` URL. |
| AC-257.4 | met | `test_257_notify_poll.py::test_a_resolved_alert_sends_one_resolved_message_with_issue_and_duration_ac_257_4`, `::test_an_email_resolved_message_has_a_resolved_subject_ac_257_4`; unit tests `test_alertdeliver_unit.py::test_resolved_goes_only_to_the_targets_that_got_the_firing`, `::test_resolve_without_a_record_sends_nothing` | `scripts/cplat/alertdeliver.py:152` (`resolved_message`, only to `delivered` targets, `duration_s`) | One resolved message goes to each of both targets, with the issue link and `duration_s >= 1740`. The Slack text includes "fired for". |
| AC-257.5 | met | `test_257_notify_poll.py::test_an_alert_that_keeps_firing_sends_one_message_until_it_resolves_ac_257_5`, `::test_only_alerts_at_or_above_the_target_severity_are_sent_ac_257_5` (4 cases), `::test_an_alert_suppressed_by_wontfix_sends_nothing_ac_257_5`, `::test_a_dry_run_prints_would_notify_without_the_address_and_sends_nothing_ac_257_5`, `::test_alerts_beyond_the_issue_cap_send_one_summary_message_per_target_ac_257_5`, `::test_the_issue_cap_sends_exactly_one_summary_to_each_of_two_targets_ac_257_5` | `scripts/cplat/alertdeliver.py:144` (severity filter), `:100-103` (dry run), `:167` (`cap_summary`, one per target); `:150` (firing record keyed by signature) | Three polls of the same firing alert send one message. The default `warning` and the wontfix suppression are asserted. The dry run prints the exact `would notify` line without the address, sends nothing and writes no state. Each target gets exactly one cap summary. |
| AC-257.6 | met | `test_257_notify_poll.py::test_a_failing_target_is_retried_once_then_reported_while_the_issue_is_filed_ac_257_6` (HTTP 500, timeout), `::test_a_failed_message_is_retried_by_the_next_poll_and_then_not_again_ac_257_6`, `::test_an_undelivered_message_is_dropped_after_four_polls_with_one_line_ac_257_6`, `::test_a_failed_firing_does_not_stop_the_resolve_from_being_filed_ac_257_6`; unit tests `test_alertsend_unit.py::test_one_retry_after_two_seconds_then_success`, `::test_reasons_never_hold_the_url_host_user_or_password` | `scripts/cplat/alertsend.py:162` (`send`, one retry), `:17`/`:115` (10 s timeout); `scripts/cplat/alertdeliver.py:111` (`retry_pending`, drop at `polls >= 4` or 60 min) | Exactly two posts are made, each with a timeout of at most 10 s. The poll exits 1 with `ERROR: notify prod slack: <reason>`, no URL appears in the output or the summary, and the issue is still filed. A later poll retries, and the drop line is printed once, at the fourth later poll. |
| AC-257.7 | met | `test_257_notify_poll.py::test_a_secret_that_is_not_set_is_reported_and_issues_are_still_filed_ac_257_7`, `::test_an_old_workflow_is_reported_once_and_issues_are_still_filed_ac_257_7`, `::test_a_secret_that_is_not_an_https_url_is_refused_without_printing_it_ac_257_7`, `::test_an_invalid_notify_config_is_an_error_line_not_a_crash_ac_257_7`; `test_257_notify_config.py::test_the_workflow_hands_the_poll_only_the_named_notify_secrets_ac_257_7`, `::test_notify_secrets_*_ac_257_7` (3), `::test_the_secrets_from_the_workflow_env_are_read_by_name_ac_257_7` | `scripts/cplat/alertdeliver.py:69` (`preflight`, the two lines at :20 and :86); `scripts/cplat/alerts.py:77` (`_notify`), `:223` (`notify_secrets`); `scripts/cplat/alertnotify.py:120` (`notify_refs`), `:142` (`secrets_from_env`); `templates/system/.github/workflows/alerts.yml:29-53`; `templates/system/scripts/alert-poll.sh` (`--notify-secrets`); `templates/system/devbox.json` (`alert-notify-secrets`) | Both spec lines are asserted word for word, and filing is unchanged. The workflow gives the poll nine named slots, uses `continue-on-error`, and never passes the whole secrets context. |
| AC-257.8 | met | `test_257_notify_poll.py::test_without_notify_the_poll_sends_nothing_and_writes_the_same_state_ac_257_8`, `::test_without_notify_the_old_workflow_is_no_error_ac_257_8`; `test_257_notify_config.py::test_a_valid_notify_renders_and_changes_no_rendered_file_ac_257_1` (rendered files equal) | `scripts/cplat/alertdeliver.py:205-206` (no targets and no state: no work); `scripts/cplat/alerts.py:186-188` (`notify` written only when non-empty) | The state keys stay `{version, apps}` and no notify output appears. An old workflow is no error without `notify`. The workflow change ships only in the template, so it reaches a repo through `/platform:update`. |
| AC-257.9 | met | `test_257_notify_config.py::test_the_guide_describes_notify_ac_257_9`, `::test_the_guide_has_a_target_example_for_every_kind_ac_257_9`, `::test_the_domain_model_key_table_lists_notify_ac_257_9`, `::test_a_changelog_entry_lists_the_change_ac_257_9` | `docs/ALERTS.md:13-97` (keys, examples at :24-25 and :33-34, the secret step at :67-71, no duplicates at :76-82, failure lines at :84-97); `docs/DOMAIN-MODEL.md:163-164` (t7 rebuilt on main); `docs/changelog.d/257-alerts-notify.added.md` | The t7 rebuild puts the `observability` row (with `notify`) and the `notify[]` row (`to`, `secret`, `severity`, `address`) into main's key table. The guide is published at `guides/alerts` (`site/scripts/sync-docs.mjs`). |

## Non-goals

- No paging or escalation integration, no acknowledge or silence action, and no notification for non-alert events. `alertdeliver.run` is called only from `alerts.poll` (`scripts/cplat/alerts.py:168`), and nothing sends from Alertmanager. Met.
- No template-owned layout change (header, footer, navigation): the only `site/` change is one guide entry in `PAGES`. Met.

## Deviations from the plan

- **Not acceptable:** `docs/DOMAIN-MODEL.md:15` now reads `([ADR-170](adr/160-every-component-belongs-to-one-system.md))`. Main has `ADR-160`. The merge resolution at 380c0ee6 relabelled the link, which still points at ADR-160's file. Restore `ADR-160` before landing. This does not touch any criterion.
- **Not acceptable:** `plugins/system/commands/set.md` and `plugins/system/README.md` change, but `plugins/system/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` stay at main's `1.29.0`. Main had already reached 1.29.0 through #1557, so the branch's bump to 1.29.0 disappeared in the merge. CLAUDE.md requires a bump in both places, and `cplat platform pr-check` checks it. Bump to 1.30.0 before landing (t4 lists both files).
- Plan `files` for t2, t6 and t8 still name `templates/gitops-app/...`; the build is in `templates/system/...`. Acceptable: this is main's rename only.
- `docs/adr/170-alert-notify-secrets-by-named-slots.md` and `docs/adr/README.md` are in no task's `files`. Acceptable: the design requires the ADR (renumbered 160 → 170 against main).
- `scripts/cplat/systemset.py:339`: a local `system set` (without `--pr`) no longer needs a clean tree. Acceptable: the changelog fragment documents it.
- `plugins/system/commands/set.md`: the description is shortened to stay within the prompt baseline. Acceptable: approved on 2026-12-19.
- `docs/rules/plugins/system/commands/set.yml` and `docs/rules/register.yml` are listed in t4 but unchanged. Acceptable: no rule wording changed.
- `docs/backlog.md` (status column) is generated. Acceptable.
- All tasks t1–t8 are `done: true`. No `ux.md`.

## Contract

The build matches `design.md`: validation lines, the `--notify` grammar, nine workflow slots with `continue-on-error`, poll lines, message shapes and the state layout. There is one extra line, `ERROR: notify: <line>`, for an invalid config (`scripts/cplat/alerts.py:86`). The design table does not have it, but `docs/ALERTS.md:96` documents it. Acceptable.

## Suppressions in acceptance tests

| File | Line | Rule | False positive |
|---|---|---|---|
| `tests/cplat/test_257_notify_config.py` | 17 | `noqa: F401` | yes: `gitops5` is a pytest fixture, which is used by name, not referenced |

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_257_notify_config.py` (`with_origin` fixture) | commits the `--observability lgtm` result so the tree is clean before `--pr` (approved 2026-12-19) | yes: only the setup changed |
| `tests/cplat/test_257_notify_config.py:20` (`TEMPLATE`) | follows main's `templates/gitops-app` → `templates/system` rename (approved 2026-12-21: rename-only changes) | yes: same assertions on the renamed path |
| `tests/cplat/test_257_notify_poll.py::test_a_reopened_issue_posts_a_new_firing_ac_257_3` | the reopen trigger had no test | yes |
| `tests/cplat/test_257_notify_poll.py::test_the_issue_cap_sends_exactly_one_summary_to_each_of_two_targets_ac_257_5` | the cap summary was tested with one target only | yes |
| `tests/cplat/test_257_notify_config.py::test_the_guide_has_a_target_example_for_every_kind_ac_257_9` | the old test checked words only | yes |

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_257_notify_poll.py` (wontfix test, :271) | acceptance-tests-fixed | filter to the rules under test, because the built-in `ServiceDown` fires under the catch-all query (approved 2026-12-20) | no: the suppressed alert still sends nothing and `Other` sends once |
| `tests/cplat/test_257_notify_poll.py` (cap test, :288) | acceptance-tests-fixed | `q.startswith("up")`, so only the Rule* alerts fire (approved 2026-12-20) | no: the counts are as written (one summary, "2 new alerts wait", 10 Rule*, 11 total) |
| `tests/cplat/test_257_notify_poll.py` (failed-firing test, :368) | acceptance-tests-fixed | `"Resolved"` matches the real `**Resolved** at …` comment (approved 2026-12-20) | no: just as strict |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `test_257_notify_poll.py` AC-257.4 tests | AC-257.4 | The email resolved body is not asserted; it uses the same fields as the webhook (non-blocking). |
| `test_257_notify_poll.py` AC-257.6 tests | AC-257.6 | A drop by count cannot be told from a drop by time; the spec states "four polls (one hour)" as one limit (non-blocking). |
| `test_257_notify_config.py::test_the_copy_of_the_renderer_in_the_cluster_template_validates_notify_too_ac_257_1` | AC-257.1 | Only greps the copy; the copy is byte-identical and `sync-template-copies --check` guards it (non-blocking). |

**Result:** pass

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
