---
spec_id: 273-the-local-web-console-is-removed
title: The local web console is removed
status: done
priority: P1
shape: platform
tracks: [1556]
---

# 273 — The local web console is removed

## Problem

The platform ships a local web console (`/platform:ui`, `cplat ui`): about 5,500 lines of Python, its static files, about 4,000 lines of tests and a guide. It was never used in daily work, its design was never reviewed, and work on it has been frozen since 2026-11-14. It is also a local HTTP server that can start `cplat headless` runs. On 2026-12-19 the person decided that sdlc-foundry stays lean, with no server and no UI, and that the console goes in 6.0 together with the other breaking changes (#1556). One part of it is needed: the notifier for a system is started as `cplat ui notify`, so it has to move first.

## Stories

As a maintainer of the platform, I want the console gone, so that no change has to keep an unused server, its tests and its guide working.

As someone who gets notified about a system, I want the notifier to work as before under a name of its own, so that removing the console costs me one changed line in my cron job.

**Repos:** sdlc-foundry.

## Acceptance criteria

The notifier gets its own command.

- **AC-273.1** Given a system repo, when `cplat notify --once` or `cplat notify --loop` runs, with the options that `cplat ui notify` takes today, then it sends the same notifications and digests through the same channels of `notify.yaml`, and it goes on from the state that `cplat ui notify` left, so that nothing already sent is sent again.
- **AC-273.2** Given a caller that still runs `cplat ui notify …`, `cplat ui` or `cplat platform ui`, when it starts, then it exits 2, starts nothing and prints one line: for `notify` the new command `cplat notify`, for the other two that the console was removed in 6.0 and that `cplat next` and `cplat needs` show what waits.
- **AC-273.3** Given a repo linked to a system, when the dispatcher notifies, then it leaves `approve`, `answer`, `escalation` and `triage` to the system's notifier as before; only the wording changes from "console" to "the system's notifier". (guard)

The console is gone.

- **AC-273.4** Given the platform repo after this spec, when its tracked files are listed, then `scripts/cplat/console/`, `scripts/cplat/ui.py`, `plugins/platform/commands/ui.md`, `docs/console.md`, the site's console page and the console's images and capture entries (`docs/media.yml`) do not exist, and no code imports them.
- **AC-273.5** Given the docs, the site and the plugin texts, when `scripts/check-docs.py`, the link check and `cplat platform rules check` run, then they pass, and no user-facing page outside the changelog, the ADRs, the finished specs and the 6.0 migration text names `/platform:ui` or `cplat ui`.
- **AC-273.6** Given someone who looks for the notification settings, when they open `docs/notifications.md`, then it holds what the Notifications section of the console guide said (events, channels, `notify.yaml`, quiet hours, digest) and a scheduling example with `cplat notify --once`; hints and pages that pointed to `docs/console.md` for notifications point there.

What stays.

- **AC-273.7** Given the public JSON outputs of spec 263 and the other `--json` outputs the console read, when they run on the same repo before and after this spec, then they have the same fields. (guard)
- **AC-273.8** Given `cplat next`, `cplat needs` and the autonomy commands, when they run, then they behave as before; a hint that sent the person to the console names a command instead. (guard)

Records.

- **AC-273.9** Given the change, when it is merged, then a new ADR records the decision and supersedes ADR-055, the `platform` plugin has a new major version in `plugin.json` and `marketplace.json`, and a `breaking` changelog fragment says what replaces `/platform:ui`, `cplat ui` and `cplat ui notify`.

## Non-goals

- A new UI. It belongs to a separate project.
- Changes to what is notified, to `notify.yaml` or to the dispatcher's own notifications.
- New or changed JSON outputs.

## Assumptions

- **A1** The new command is `cplat notify`; there is no slash command for it (other option: `cplat system notify`; affects AC-273.1).
- **A2** `cplat ui` and `cplat platform ui` answer with one line and exit 2, as the 4.x names did; `/platform:ui` gets no stub, because no command replaces it (other option: unknown-command error; affects AC-273.2).
- **A3** Approving this spec approves deleting the frozen tests that test only the console: `test_console_*.py`, `test_124_console.py`, `test_196_console_panel.py`, `test_243_console_banner.py`, `test_status_console.py`, `test_ui_cli.py` and `console_support.py`. In tests that also cover the notifier or JSON outputs, only the console part goes and command names change; no other check is dropped, and the pull request lists every such file (affects AC-273.4).
- **A4** Criteria of finished specs that describe only the console (specs 122, 124, 196, 243 and others) are superseded by AC-273.4; the architect lists them (affects AC-273.4).
- **A5** It is built after spec 247 and ships in 6.0.0.
- Decided by the user (2026-12-23, stop of spec-273.1): Change the test to set CPLAT_DEBUG via monkeypatch.setenv, or make Stop a BaseException subclass? Answer: "Neither: the person approved making the test's Stop a BaseException (2026-12-23). Done, recorded with spec test-diff --approve and committed; the 6 AC-273.1 tests pass. Mark t1 done and go on."
- Decided by the user (2026-12-23, stop of spec-273.1): Or let cplat._main re-raise KeyboardInterrupt/stop exceptions from the notify loop? Answer: "no, keep _main unchanged"
- Decided by the user (2026-12-23, stop of spec-273.2): Add "(replaces AC-122.x)" markers to the matching spec 273 criteria (AC-273.4 for the console criteria, AC-273.5 where it fits), or record a person-approved amendment of specs 122/124/137 (an `approved` changelog bullet)? Answer: "Recorded: specs 122, 124 and 137 have an approved changelog bullet each (the person approved spec 273 with A4 on 2026-12-23). All 23 struck criteria describe only the console. Committed. Go on with ship pr and land."
- Decided by the user (2026-12-23, stop of spec-273.2): Should the skipped follow-ups from verification (strike the remaining spec 122 criteria; scope the test_130 platform major-bump skip to 2.0.0) be done in this PR? Answer: "no, not in this PR; name the follow-ups in the PR body"
- Decided by the user (2026-12-23, stop of spec-273.3): Only the person can accept that 243-doctor-reports-secrets-that-are-set-but: AC-243.6 lose their last test: put the criterion ids back on their tests, or amend the spec in your own session? Answer: "The person struck AC-243.6 as replaced by AC-273.4 (2026-12-23); recorded in spec 243, committed and pushed. The CodeQL finding on cplat.py is fixed too (fixed text instead of argv). The approval check has no findings. docs/adr/README.md conflicts with main: the ADR index is generated, regenerate it. Land #1672."
- Decided by the user (2026-12-24, stop of spec-273.4): devbox run ci red on tests/cplat/test_193_stops.py:165 only: the log path in the tmp dir is over 80 columns on macOS so wrap() splits issue-712.1.log; not caused by spec 273. Needs the test made wrap-independent or CI run with a short TMPDIR (that run needs your approval). Acceptance tests, load run (subset only) green; verification, mutate and done not yet run. Answer: "Fixed at the cause, the test is unchanged: cplat next --show log broke a long path inside the file name; an absolute path now stays in one piece (nextscreen.wrap, nextbuildscreen.log_lines). 433 tests of 193, 202, 273 and next pass twice. Committed and pushed. Run devbox run ci again, then verification, done, ship pr and land #1672."

## Notes for the architect

- `notify.py` is loaded by `ui.py` and names itself `cplat ui notify`; `unattended.py` and `notify_config.py` point to `docs/console.md`.
- `scripts/cplat/console/glossary.py` and `sources.py` may hold helpers that code outside the console uses; check imports before deleting.
- `docs/autonomy.md`, `docs/dispatch.md`, `docs/HOW-IT-WORKS.md`, `docs/QUICKSTART.md`, `docs/ADOPTING.md`, `README.md` and `docs/media.yml` mention the console.

## Open questions

None.

## Changelog

- 2026-12-23 created
- 2026-12-23 priority P1 given by you
- 2026-12-23 approved
- 2026-12-23 building
- 2026-12-23 answer to the stop of spec-273.1 approved by the user: "Neither: the person approved making the test's Stop a BaseException (2026-12-23). Done, recorded with spec test-diff --approve and committed; the 6 AC-273.1 tests pass. Mark t1 done and go on."
- 2026-12-23 answer to the stop of spec-273.1 approved by the user: "no, keep _main unchanged"
- 2026-12-23 done
- 2026-12-23 answer to the stop of spec-273.2 approved by the user: "Recorded: specs 122, 124 and 137 have an approved changelog bullet each (the person approved spec 273 with A4 on 2026-12-23). All 23 struck criteria describe only the console. Committed. Go on with ship pr and land."
- 2026-12-23 answer to the stop of spec-273.2 approved by the user: "no, not in this PR; name the follow-ups in the PR body"
- 2026-12-23 answer to the stop of spec-273.3 approved by the user: "The person struck AC-243.6 as replaced by AC-273.4 (2026-12-23); recorded in spec 243, committed and pushed. The CodeQL finding on cplat.py is fixed too (fixed text instead of argv). The approval check has no findings. docs/adr/README.md conflicts with main: the ADR index is generated, regenerate it. Land #1672."
- 2026-12-24 back to building: re-plan after a land conflict (spec 266)
- 2026-12-24 answer to the stop of spec-273.4 approved by the user: "Fixed at the cause, the test is unchanged: cplat next --show log broke a long path inside the file name; an absolute path now stays in one piece (nextscreen.wrap, nextbuildscreen.log_lines). 433 tests of 193, 202, 273 and next pass twice. Committed and pushed. Run devbox run ci again, then verification, done, ship pr and land #1672."
- 2026-12-24 done
