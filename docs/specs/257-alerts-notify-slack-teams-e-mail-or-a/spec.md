---
spec_id: 257-alerts-notify-slack-teams-e-mail-or-a
title: Alerts notify Slack, Teams, e-mail or a webhook
status: done
priority: P1
shape: platform
---

# 257 — Alerts notify Slack, Teams, e-mail or a webhook

## Problem

A firing alert becomes a GitHub issue in the owning repo, through a poll that runs every 15 minutes. That is the only place an alert goes. A team that watches Slack, Microsoft Teams or its mailbox learns about a prod incident only when someone opens GitHub, and nobody is told when it is over. Teams already have these channels; the platform should send to them next to the issue, without a second alerting system and without a webhook address in `system.yaml`.

## Stories

- As an on-call person, I want a message in our team channel when an alert fires in prod and when it resolves, so that I react without watching GitHub.
- As a system owner, I want to choose per environment where alerts go and from which severity, so that dev noise does not reach the prod channel.
- As a security reviewer, I want the webhook address and mail credentials kept in a secret, never in the repo, so that a leaked repo cannot post to our channels.

## Acceptance criteria

### Declaring

- **AC-257.1** Given `environments.<env>.observability.notify`, a list of at most three targets `{to, secret, severity, address}` where `to` is `slack`, `teams`, `email` or `webhook`, `secret` names a GitHub Actions secret of the system repo starting with `ALERTS_NOTIFY_` (the only place the webhook address or mail credential is kept, and passed only to the alert poll), `severity` is the lowest severity sent (`critical`, `warning` or `info`, default `warning`) and `address` is the recipient (only and required for `email`), when `devbox run render` runs, then it accepts it and the rendered manifests do not change. These fail with one line naming the key: an unknown `to` or key, a missing or wrongly named `secret`, any value containing `://` (`the address belongs in the secret <name>`), `address` missing for `email` or set for another target, more than three targets, or `notify` in an environment with `alerts: false`.
- **AC-257.2** Given `/system:set --env <env> --notify <to>=<SECRET>[,severity=<s>][,address=<a>]`, when it runs, then one PR adds that target, and the output prints `gh secret set <SECRET> -R <owner>/<repo>` as the next step without asking for or printing the value. `--notify off` removes every target of that environment.

### Sending

- **AC-257.3** Given an environment with a `slack` target and an alert of at least its severity, when the poll files a new issue, reopens a closed one or comments "Fired again" after a resolve, then the same poll posts one message to the target: alert name, severity, system, environment, component, summary and the issue link. Slack gets an incoming-webhook message, Teams a workflow-webhook card, `webhook` a JSON POST with `event` (`firing` or `resolved`), `alert`, `severity`, `system`, `environment`, `component`, `summary`, `issue`, `signature` and `at`, and `email` one mail to `address` with the same fields, sent through the team's own SMTP server whose `smtps://user:password@host:port` URL is the secret.
- **AC-257.4** Given an alert that was sent as firing, when the poll resolves its issue, then it sends one `resolved` message to the same targets, naming the issue and how long it fired.
- **AC-257.5** Given an alert that keeps firing across polls, when later polls see it, then no further message is sent until it resolves; one message per change between firing and resolved, keyed by the alert's signature. An alert below the target's severity, one suppressed by `wontfix`, and a poll in dry-run mode send nothing; the dry run prints `would notify <env> <to>: <alert> <event>` without the address. Alerts beyond the per-poll issue cap send one summary message per target.

### Failures

- **AC-257.6** Given a target that answers with a non-2xx status or does not answer within 10 seconds, when the poll sends, then it retries once. Still failing, the poll prints `ERROR: notify <env> <to>: <status or timeout>` with no address or credential in it, files and resolves issues as before and exits 1 like a source error. The next polls retry the undelivered message, at most four polls (one hour) after the change, then drop it with one line.
- **AC-257.7** Given a target whose secret is not set, or a repo whose alerts workflow predates this release, when the poll runs, then it prints `ERROR: notify <env> <to>: secret <SECRET> is not set (gh secret set <SECRET> -R <owner>/<repo>)` or `ERROR: notify needs the current alerts workflow: run /platform:update`, and filing issues is unaffected.

### Compatibility and docs

- **AC-257.8** Given a `system.yaml` without `notify`, when it takes this release and renders, then no rendered file changes, the poll sends nothing and files issues exactly as before. The alerts workflow change reaches a repo only through `/platform:update` and is needed only by a repo that sets `notify`. (guard)
- **AC-257.9** Given the release that ships this, when it is published, then the observability guide describes `notify`, the four target types with an example each, the secret step, the no-duplicates rule and the failure lines, the domain model's key table lists `notify`, and a changelog fragment lists the change.

## Non-goals

- Paging services with escalation and on-call rotation (PagerDuty, Opsgenie): a `webhook` target can feed them, nothing more.
- Notifying about anything but alerts (smoke failures, CI, releases).
- Sending from the cluster's Alertmanager: the poll stays the one reader of alerts.
- Acknowledging or silencing an alert from the chat message.

## Assumptions

- **A1** The key is `environments.<env>.observability.notify`, next to the existing alert settings (other option: a top-level `notify`; affects AC-257.1) (decided by the user on 2026-12-19).
- **A2** At most three targets per environment, default severity `warning` (other option: one target; affects AC-257.1, AC-257.5) (decided by the user on 2026-12-19).
- **A3** One message per change between firing and resolved; "Fired again" within the poll's reopen window counts as a new firing (other option: also a reminder every N hours; affects AC-257.5) (decided by the user on 2026-12-19).
- **A4** Undelivered messages are retried for one hour, then dropped with a line (other option: retry until delivered; affects AC-257.6) (decided by the user on 2026-12-19).
- **A5** Teams is reached through a Teams workflow webhook, because Office 365 connector webhooks are being retired (other option: both; affects AC-257.3) (decided by the user on 2026-12-19).
- **A6** The webhook address or mail credential lives only in a GitHub Actions secret of the system repo, named in `notify.secret`, prefixed `ALERTS_NOTIFY_` and passed only to the poll step; never in `system.yaml` or the cluster (affects AC-257.1, AC-257.7) (decided by the user on 2026-12-19).
- **A7** E-mail goes through the team's own SMTP server, its `smtps://` URL in the secret; no paid mail service (affects AC-257.3) (decided by the user on 2026-12-19).
- Decided by the user (2026-12-19, stop of spec-257.1): Approve changing the with_origin fixture in tests/cplat/test_257_notify_config.py to commit after its lgtm step (a changed test needs approval)? Answer: "Approved by the person (2026-12-19): fix the with_origin fixture of test_257_notify_config.py so the tree is clean before --pr (commit the system set result in the fixture, or have the step commit it if that is the intended behaviour); assertions stay. Prompt size: first shorten your prompt change to fit the baseline; only if that is impossible, run the benchmark and rebaseline with a reason."
- Decided by the user (2026-12-19, stop of spec-257.1): Raise the prompt baseline with cplat platform rules rebaseline --reason "spec 257 notify" after the benchmark? Answer: "yes, only after shortening the prompt change failed to fit, and only after the benchmark passes; the reason names spec 257"
- Decided by the user (2026-12-20, stop of spec-257.2): test_an_alert_suppressed_by_wontfix_sends_nothing (line 258): the catch-all query lambda q: True also fires the built-in critical ServiceDown for shop-api, so bodies() is [ServiceDown, Other], not [Other]. May the test assert the Other message is present and no HighErrorRate message was sent, or exclude ServiceDown? Answer: "yes: approved by the person 2026-12-20; filter alert names to the rules under test"
- Decided by the user (2026-12-20, stop of spec-257.2): test_alerts_beyond_the_issue_cap_send_one_summary_message_per_target (line 281): with ServiceDown firing in prod and dev, 14 alerts compete for the cap of 10, so the summary says "4 new alerts wait" and only 8 Rule* messages are sent, not "2 wait" and 10 Rule*. May the test use a query matching only the Rule* alerts so ServiceDown does not fire? Answer: "yes: approved by the person 2026-12-20; use a query matching only the Rule* alerts so the counts hold as written"
- Decided by the user (2026-12-20, stop of spec-257.2): test_a_failed_firing_does_not_stop_the_resolve_from_being_filed (line 342) asserts "resolved" in c[3], but the resolve comment is "**Resolved** at ...: no longer firing" and other tests pin startswith("**Resolved** at "). May the assertion become case-insensitive or "Resolved"? Answer: "yes: approved by the person 2026-12-20; assert "Resolved" in c[3]"
- Decided by the user (2026-12-21, stop of spec-257.3): no progress: ci: 2 equivalent failures in a row without fewer failing checks; last: CodeQL|code-scanning|annotation|scripts/cplat/alerts.py
CodeQL|code-scanning|annotation|scripts/cplat/alerts.py
CodeQL|code-scanning|annotation|scripts/cplat/alerts.py
CodeQL|code-scanning|annotation| Answer: "CodeQL alerts 64/65/68/69 (alerts.py:231-239): the taint source is item.get("secret") in alertnotify.secret_names (a sensitive string key); the slot_labels alias does not cut it. Do not dismiss the alerts. Read the field without a sensitive literal key, e.g. iterate item.items() and compare the key with a constant named for what it is (NOTIFY_REF_KEY = 'secret'), and rename the function and variables to ref/label wording (notify_refs). Then push and let CodeQL rerun; if CodeQL still flags it, stop with the new alert text."
- Decided by the user (2026-12-21, stop of spec-257.6): How should the PR-vs-main conflict be resolved: re-plan spec 257 against current main, or may the base be merged into the branch by cplat? Answer: "Re-plan the conflicting tasks per build.md 2.4a (main now has 248's templates/gitops-app -> templates/system rename and 249/258), keep both sides, keep d59aff46's notify_refs restructure (no keyed 'secret' read, no alert dismissal ever), then ship pr and land. Frozen-test changes that only follow the rename: one stop listing them all."
- Decided by the user (2026-12-22, stop of spec-257.7): PR #1565 conflicts with main (templates/gitops-app -> templates/system rename); the land re-plan the person asked for cannot start: replan-land says no pending re-plan, and land raises NoChecks instead of recording one for a conflicting PR. Hand-merging is barred (build.md 2.4a), so the person must rebase/merge main or start the re-plan. Answer: "Re-plan on current main (spec 266 is in): PR #1565 conflicts with main (templates/gitops-app -> templates/system rename). Send this unit back to build, re-plan only the conflicting tasks, rebuild on main merged in, verify and land. No hand resolution."
- Decided by the user (2026-12-22, stop of spec-257.8): PR #1565 conflicts with main (mergeStateStatus DIRTY), so GitHub starts no pull_request CI run; rebase feature/257-alerts-notify-slack-teams-e-mail-or-a on origin/main was denied by permissions, user must rebase (or allow it), then rerun cplat component ship land Answer: "Run first, before anything else: `cplat component build replan-land 257`. Do not run ship land first and do not rebase. Then follow references/build-replan.md: re-plan only the reopened tasks, rebuild them on main merged in, verify again, push without force, land. No hand resolution and no rebase (the person's decision 2026-12-21)."
- Decided by the user (2026-12-23, stop of spec-257.9): no progress: unit land after 2 sessions without a commit; last message: The architect is re-planning t7. I'm waiting for its report before running `replan-commit`. Re-verification of spec 257 is running as a background reviewer. I'll continue to the `pr` phase when it rep Answer: "The re-plan is complete (t7 done, verification passed) and the person approved the renamed template path in tests/cplat/test_257_notify_config.py on 2026-12-23 (recorded with spec test-diff --approve). Nothing is left to re-plan: go on with ship pr (push without force to #1565), wait for CI and land."

## Notes for the architect

- Evidence: the alert settings are `alerts` and `rules` under an environment's `observability` (`templates/gitops-app/scripts/render.py:46-47`); `validate_alerts` says "Only the poll reads them; the manifests do not change" (`render.py:739-740`). The poll (`scripts/cplat/alerts.py:1-5`) runs every 15 minutes from the system repo's alerts workflow; `alertissues.reconcile` (`scripts/cplat/alertissues.py:1-6`) knows each transition (file, fired-again, reopen, resolve, summary), which is where a message is due. The workflow passes a fixed list of secrets to the poll (`templates/gitops-app/.github/workflows/alerts.yml:29-35`), so a new secret needs a template change.
- GitHub expressions cannot list secrets by prefix. Only the notify secrets named in `system.yaml` may reach the poll step, never the whole secrets context; how (for example GitHub environments, or a fixed name per environment) is the architect's call and is the security open question below.
- The poll's state file (`.alert-poll/state.json`) is where delivered transitions and retries can be kept.
- Touches: `scripts/cplat` (alerts, alertissues, a sender per target, `system set`), `templates/gitops-app` (render validation, alerts workflow, `system.yaml` comment), `plugins/system` (`set.md` flag, minor bump), docs. Needs a template change; `/platform:update` only for repos that use `notify`.

## Open questions

- ~~Where does the webhook address or mail credential live? (suggested: a GitHub Actions secret of the system repo, named in `notify.secret` and starting with `ALERTS_NOTIFY_`, passed only to the poll step; never in `system.yaml` or the cluster; affects AC-257.1, AC-257.7)~~ Answered 2026-12-19: as suggested; folded into AC-257.1 and A6.
- ~~How is e-mail sent? (suggested: through an SMTP server the team already has, its `smtps://user:password@host:port` URL in the secret; no paid mail service; affects AC-257.3)~~ Answered 2026-12-19: as suggested; folded into AC-257.3 and A7.

## Changelog

- 2026-12-19 created
- 2026-12-19 priority P1 proposed: P1: normal bug or feature
- 2026-12-19 amended: open questions answered by the user (Actions secret `ALERTS_NOTIFY_*` only to the poll step; e-mail through the team's SMTP server); A6, A7, AC-257.1, AC-257.3
- 2026-12-19 amended: proposed assumptions A1–A5 accepted by the user as written
- 2026-12-19 approved
- 2026-12-19 building
- 2026-12-19 answer to the stop of spec-257.1 approved by the user: "Approved by the person (2026-12-19): fix the with_origin fixture of test_257_notify_config.py so the tree is clean before --pr (commit the system set result in the fixture, or have the step commit it if that is the intended behaviour); assertions stay. Prompt size: first shorten your prompt change to fit the baseline; only if that is impossible, run the benchmark and rebaseline with a reason."
- 2026-12-19 answer to the stop of spec-257.1 approved by the user: "yes, only after shortening the prompt change failed to fit, and only after the benchmark passes; the reason names spec 257"
- 2026-12-20 answer to the stop of spec-257.2 approved by the user: "yes: approved by the person 2026-12-20; filter alert names to the rules under test"
- 2026-12-20 answer to the stop of spec-257.2 approved by the user: "yes: approved by the person 2026-12-20; use a query matching only the Rule* alerts so the counts hold as written"
- 2026-12-20 answer to the stop of spec-257.2 approved by the user: "yes: approved by the person 2026-12-20; assert "Resolved" in c[3]"
- 2026-12-20 done
- 2026-12-21 answer to the stop of spec-257.3 approved by the user: "CodeQL alerts 64/65/68/69 (alerts.py:231-239): the taint source is item.get("secret") in alertnotify.secret_names (a sensitive string key); the slot_labels alias does not cut it. Do not dismiss the alerts. Read the field without a sensitive literal key, e.g. iterate item.items() and compare the key with a constant named for what it is (NOTIFY_REF_KEY = 'secret'), and rename the function and variables to ref/label wording (notify_refs). Then push and let CodeQL rerun; if CodeQL still flags it, stop with the new alert text."
- 2026-12-21 answer to the stop of spec-257.6 approved by the user: "Re-plan the conflicting tasks per build.md 2.4a (main now has 248's templates/gitops-app -> templates/system rename and 249/258), keep both sides, keep d59aff46's notify_refs restructure (no keyed 'secret' read, no alert dismissal ever), then ship pr and land. Frozen-test changes that only follow the rename: one stop listing them all."
- 2026-12-22 answer to the stop of spec-257.7 approved by the user: "Re-plan on current main (spec 266 is in): PR #1565 conflicts with main (templates/gitops-app -> templates/system rename). Send this unit back to build, re-plan only the conflicting tasks, rebuild on main merged in, verify and land. No hand resolution."
- 2026-12-22 answer to the stop of spec-257.8 approved by the user: "Run first, before anything else: `cplat component build replan-land 257`. Do not run ship land first and do not rebase. Then follow references/build-replan.md: re-plan only the reopened tasks, rebuild them on main merged in, verify again, push without force, land. No hand resolution and no rebase (the person's decision 2026-12-21)."
- 2026-12-23 back to building: re-plan after a land conflict (spec 266)
- 2026-12-23 answer to the stop of spec-257.9 approved by the user: "The re-plan is complete (t7 done, verification passed) and the person approved the renamed template path in tests/cplat/test_257_notify_config.py on 2026-12-23 (recorded with spec test-diff --approve). Nothing is left to re-plan: go on with ship pr (push without force to #1565), wait for CI and land."
- 2026-12-23 done
