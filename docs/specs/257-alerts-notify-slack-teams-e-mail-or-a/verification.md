# Verification — 257 Alerts notify Slack, Teams, e-mail or a webhook

**Result:** pass
**Commit:** 681389c3 · **Base:** 3a6fe512 · **Trace:** 9/9 criteria named by tests · **Cycle:** 2 (cycle 1 at 096a83d2 failed AC-257.3, .5, .9)

Only spec 257 is reviewed. The files of spec 256 in the same diff (rollback*, pinhistory, the instance plugin, `docs/specs/256-*`, `docs/HOW-IT-WORKS.md`, `docs/AGENTS.md`, the register rebaseline, `test_plugins_114.py`) are not judged here. Phase 3: test-fast 2988 passed, ci green.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-257.1 | met | `tests/cplat/test_257_notify_config.py::test_a_valid_notify_renders_and_changes_no_rendered_file_ac_257_1`, `::test_a_teams_target_with_every_severity_is_accepted_ac_257_1`, `::test_an_invalid_notify_fails_the_render_with_one_line_naming_the_key_ac_257_1` (15 cases), `::test_the_copy_of_the_renderer_in_the_cluster_template_validates_notify_too_ac_257_1` | `templates/gitops-app/scripts/render.py:787` (`validate_notify`, called at :752 and :778); identical copy in `templates/cluster-gitops/scripts/system_render.py:787`; `scripts/cplat/alertnotify.py:34` | Every spec failure case is asserted as an exact one-line message. With a valid `notify` the manifests are byte-equal. The cluster-copy test only greps, but the copy is identical and `sync-template-copies --check` runs in CI. |
| AC-257.2 | met | `test_257_notify_config.py::test_notify_adds_a_target_in_one_pr_and_prints_the_secret_step_ac_257_2`, `::test_notify_email_takes_an_address_and_a_second_target_is_added_ac_257_2`, `::test_notify_json_names_the_secret_and_never_a_value_ac_257_2`, `::test_notify_off_removes_every_target_of_the_environment_ac_257_2`, `::test_a_bad_notify_value_changes_nothing_and_names_the_key_ac_257_2`, `::test_notify_needs_an_observability_block_ac_257_2` | `scripts/cplat/systemset.py:90` (`parse_notify`), `:104` (`check_notify`), `:269-285` (apply), `:389` (secret step) | The tests assert one PR, and the line `gh secret set ALERTS_NOTIFY_PROD_SLACK -R acme/shop-gitops` after the PR line. The command has no input for a value, so it cannot ask for one or print one. |
| AC-257.3 | met | `test_257_notify_poll.py::test_a_new_issue_posts_a_webhook_message_with_the_contract_fields_ac_257_3`, `::test_a_slack_target_gets_an_incoming_webhook_text_ac_257_3`, `::test_a_teams_target_gets_an_adaptive_card_ac_257_3`, `::test_an_email_target_sends_one_mail_through_the_smtp_url_ac_257_3`, `::test_a_reopened_issue_posts_a_new_firing_ac_257_3` (new), `::test_a_reopened_or_fired_again_alert_posts_a_new_firing_ac_257_3`, `::test_a_target_of_another_environment_gets_nothing_ac_257_3`; unit: `test_alertsend_unit.py::test_teams_card_has_facts_and_issue_action_only_when_known`, `::test_email_message_headers_and_body` | `scripts/cplat/alertdeliver.py:19` (`FIRING_VERBS`), `:140` (`firing_message`); `scripts/cplat/alertissues.py:338` (the reopen action carries `alert`); `scripts/cplat/alertsend.py:54-103` | All three triggers now have a test. The new test seeds an issue that was closed two days ago with a resolved comment, then fires the alert. It asserts that the poll printed `reopened`, that a `reopen` call was made, and that exactly one `firing` message was sent, with the link to issue 1. The payload shapes are proven, and the unit tests cover the Teams facts and the email fields. |
| AC-257.4 | met | `test_257_notify_poll.py::test_a_resolved_alert_sends_one_resolved_message_with_issue_and_duration_ac_257_4`, `::test_an_email_resolved_message_has_a_resolved_subject_ac_257_4`; unit: `test_alertdeliver_unit.py::test_resolved_goes_only_to_the_targets_that_got_the_firing`, `::test_resolve_without_a_record_sends_nothing` | `scripts/cplat/alertdeliver.py:152` (`resolved_message`); `scripts/cplat/alertissues.py:420` (the resolve action carries `signature`) | The issue and the duration are asserted for webhook and Slack (`duration_s >= 1740`, "fired for"). |
| AC-257.5 | met | `test_257_notify_poll.py::test_an_alert_that_keeps_firing_sends_one_message_until_it_resolves_ac_257_5`, `::test_only_alerts_at_or_above_the_target_severity_are_sent_ac_257_5`, `::test_an_alert_suppressed_by_wontfix_sends_nothing_ac_257_5`, `::test_a_dry_run_prints_would_notify_without_the_address_and_sends_nothing_ac_257_5`, `::test_alerts_beyond_the_issue_cap_send_one_summary_message_per_target_ac_257_5`, `::test_the_issue_cap_sends_exactly_one_summary_to_each_of_two_targets_ac_257_5` (new); unit: `test_alertdeliver_unit.py::test_the_cap_summary_counts_the_deferred_alerts_of_the_environment` | `scripts/cplat/alertdeliver.py:167` (`cap_summary`, one loop pass per target at :176-187), `:101-103` (dry run) | The new test configures a webhook target and a Slack target and fires 12 alerts against the cap of 10. It asserts exactly one `AlertsDeferred` summary to each target, "2 new alerts wait…", and 11 messages per target. A summary sent once per poll or once per environment would now fail. The rest of the criterion (no repeat, severity filter, wontfix, the dry-run line without the address) is asserted as before. |
| AC-257.6 | met | `test_257_notify_poll.py::test_a_failing_target_is_retried_once_then_reported_while_the_issue_is_filed_ac_257_6` (HTTP 500, timeout), `::test_a_failed_message_is_retried_by_the_next_poll_and_then_not_again_ac_257_6`, `::test_an_undelivered_message_is_dropped_after_four_polls_with_one_line_ac_257_6`, `::test_a_failed_firing_does_not_stop_the_resolve_from_being_filed_ac_257_6`; unit: `test_alertsend_unit.py::test_one_retry_after_two_seconds_then_success`, `::test_email_failure_is_retried_once`, `::test_reasons_never_hold_the_url_host_user_or_password`, `::test_http_post_maps_errors_to_plain_reasons` | `scripts/cplat/alertsend.py:162` (`send`, one retry), `:115` (`http_post`, 10 s); `scripts/cplat/alertdeliver.py:111` (`retry_pending`, drop at `polls >= 4` or after 60 min) | The tests assert exit 1, the exact ERROR line with no URL in it, and that filing and resolving are unchanged. They also assert that the drop line is printed exactly once, at the fourth later poll. |
| AC-257.7 | met | `test_257_notify_poll.py::test_a_secret_that_is_not_set_is_reported_and_issues_are_still_filed_ac_257_7`, `::test_an_old_workflow_is_reported_once_and_issues_are_still_filed_ac_257_7`, `::test_a_secret_that_is_not_an_https_url_is_refused_without_printing_it_ac_257_7`, `::test_an_invalid_notify_config_is_an_error_line_not_a_crash_ac_257_7`; `test_257_notify_config.py::test_the_workflow_hands_the_poll_only_the_named_notify_secrets_ac_257_7`, `::test_notify_secrets_*_ac_257_7`, `::test_the_secrets_from_the_workflow_env_are_read_by_name_ac_257_7` | `scripts/cplat/alertdeliver.py:69` (`preflight`); `scripts/cplat/alerts.py:77`, `:223`; `scripts/cplat/alertnotify.py:100`, `:119`; `templates/gitops-app/.github/workflows/alerts.yml:29-53` | Both spec lines are asserted word for word, and the issues are still filed. |
| AC-257.8 | met | `test_257_notify_poll.py::test_without_notify_the_poll_sends_nothing_and_writes_the_same_state_ac_257_8`, `::test_without_notify_the_old_workflow_is_no_error_ac_257_8`; `test_alertdeliver_unit.py::test_no_targets_and_no_state_does_nothing` | `scripts/cplat/alertdeliver.py:205`; `scripts/cplat/alerts.py:186-188` (the `notify` key is written only when it is not empty) | The state keys are pinned to `{version, apps}`. The AC-257.1 renderer test shows the manifests unchanged. |
| AC-257.9 | met | `test_257_notify_config.py::test_the_guide_describes_notify_ac_257_9`, `::test_the_guide_has_a_target_example_for_every_kind_ac_257_9` (new), `::test_the_domain_model_key_table_lists_notify_ac_257_9`, `::test_a_changelog_entry_lists_the_change_ac_257_9` | `docs/ALERTS.md:20-35` (slack, email, then teams and webhook examples), `docs/DOMAIN-MODEL.md:153-154`, `docs/changelog.d/257-alerts-notify.added.md` | The new test requires a `to: <kind> … secret: ALERTS_NOTIFY_…` line inside a code block for each of the four kinds. The guide now has teams and webhook examples. The key table, the secret step, the no-duplicates rule, the failure lines and the fragment are present, as in cycle 1. |

## Non-goals

- No paging integration (PagerDuty, Opsgenie), no acknowledge or silence action, no notification for non-alert events, and no sending from Alertmanager. The poll stays the only sender: `alertdeliver.run` is called only from `alerts.poll`. Met.
- No template-owned layout change. Met.

## Deviations from the plan

- `scripts/cplat/systemset.py:339`: a local `system set` (without `--pr`) no longer needs a clean tree. Acceptable now. Only `--pr` commits, and it still needs a clean tree. The changelog fragment now says so (cycle 1: undocumented).
- `docs/adr/160-alert-notify-secrets-by-named-slots.md`: Context and Consequences are now filled in from design.md. They give the whole-secrets-context risk, why GitHub environments were rejected, the nine-slot limit and the filter a later change must keep. Acceptable (cycle 1: a stub).
- `docs/adr/160-*` and `docs/adr/README.md` are in no task's `files`. Acceptable: the design requires this ADR.
- `plugins/system/commands/set.md`: the description dropped "Change one or more environments in one PR." to stay within the prompt baseline. This follows the 2026-12-19 approval to shorten first. Acceptable.
- `docs/rules/plugins/system/commands/set.yml` is listed in t4 but unchanged. Acceptable: no rule wording changed.
- All tasks t1–t8 are `done: true`.

## Contract

Matches `design.md` in all of these: the validation lines, the `--notify` grammar and its lines, the nine workflow slots with `continue-on-error`, the poll output lines, the message shapes and the state layout. There is one extra line, `ERROR: notify: <line>` for an invalid config (`alerts.py:85`). It is not in the design table, but `docs/ALERTS.md` documents it. Acceptable.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_257_notify_config.py` (`with_origin` fixture) | commits its `system set --observability lgtm` result, so the tree is clean before `--pr` (person approved 2026-12-19) | yes: only the fixture setup changed, the assertions did not |
| `tests/cplat/test_257_notify_poll.py::test_a_reopened_issue_posts_a_new_firing_ac_257_3` | AC-257.3/.5/.9 tighten: the reopen trigger had no test | yes: reaches the reopen path (a `reopen` call, `reopened` in the output) and asserts one firing message with the issue link |
| `tests/cplat/test_257_notify_poll.py::test_the_issue_cap_sends_exactly_one_summary_to_each_of_two_targets_ac_257_5` | AC-257.3/.5/.9 tighten: the cap summary was tested with one target only | yes: two targets, exactly one summary each, the counts asserted |
| `tests/cplat/test_257_notify_config.py::test_the_guide_has_a_target_example_for_every_kind_ac_257_9` | AC-257.3/.5/.9 tighten: the old test checked only the words | yes: one example line in a code block per target kind |

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_257_notify_poll.py` (wontfix test) | acceptance-tests-fixed | filters the message bodies to the rules under test, because the built-in `ServiceDown` fires under the catch-all query (approved 2026-12-20) | no: it still asserts that the suppressed alert sends nothing and that `Other` sends once |
| `tests/cplat/test_257_notify_poll.py` (cap test) | acceptance-tests-fixed | query matcher `q.startswith("up")`, so only the Rule* alerts fire (approved 2026-12-20) | no: the counts are unchanged (one summary, "2 new alerts wait", 10 Rule*, 11 total) |
| `tests/cplat/test_257_notify_poll.py` (failed-firing test) | acceptance-tests-fixed | `"Resolved"` instead of `"resolved"`, to match the real comment `**Resolved** at …` (approved 2026-12-20) | no: just as strict, and the old form could never match |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `test_257_notify_poll.py` AC-257.3 tests | AC-257.3 | Reopen vs fired-again: resolved by the new reopen test. Unit tests or AC-257.6 cover the Teams facts, the email fields and the Slack/Teams secret leak (non-blocking). |
| `test_257_notify_poll.py` AC-257.4 tests | AC-257.4 | `test_alertdeliver_unit.py` covers two cases: resolved goes only to the targets that got the firing, and the cap summary gets no resolved. The email resolved body is not asserted, but it uses the same fields as the webhook (non-blocking). |
| AC-257.5 cap tests | AC-257.5 | Single target only: resolved by the new two-target test. |
| `test_257_notify_poll.py` AC-257.6 tests | AC-257.6 | `test_alertsend_unit.py` covers the 2 s delay and the email transport failure. A drop by count cannot be told from a drop by time, but the spec states "at most four polls (one hour)" as one limit (non-blocking). |
| AC-257.7 tests | AC-257.7 | The guide documents the `ERROR: notify:` prefix. The poll line for more than nine secrets is a design line, not a spec line (non-blocking). |
| AC-257.2 / .1 / .9 / .8 tests | AC-257.2, AC-257.1, AC-257.9, AC-257.8 | AC-257.2 never-a-value: there is no value input (non-blocking). AC-257.1 copy grep: the copy is identical (non-blocking). AC-257.9 examples: resolved by the new example test. AC-257.8 hard-coded state keys: the intended guard (non-blocking). |

**Result:** pass

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
