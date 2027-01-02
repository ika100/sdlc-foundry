# ADR-192: Reminders never go to GitHub

**Status:** Proposed (2027-01-02)

## Context

Spec 271 first sent each reminder of an unanswered `escalation` or `stuck` need as its own GitHub issue (ADR-173), and the next reminder closed it and opened another. In the night of 2026-12-30 this opened more than ten issues for five or six waiting items, so the issue list hid the real work. A collected reminder issue was proposed and rejected by the person: open items are to be shown and asked in the Claude session (its own spec), not on GitHub.

## Decision

Repeated notices of an open need (reminders) never go to GitHub: issues carry work, not reminders; the desktop, opt-in Slack/e-mail and the Claude session show what still waits.

`notify_config.cells_for` forces the GitHub cell of `reminder` to `off`, whatever the preset or `notify.yaml` says; a file that sets `events.reminder.github: instant` stays valid, and `cplat platform doctor` warns that it has no effect. The first notice of a need (`escalation`, `stuck`, `idle`, `slow`) keeps its channels.

## Consequences

- The issue list of a repo shows only work; a person away from the machine is reached by a reminder only through Slack or e-mail they set up.
- Reminder issues opened before the change are closed once by the notify pass, from the notify state's own records, so no other issue is touched.
- A later notice kind that repeats an earlier one (a reminder of any sort) follows this rule: it gets no GitHub cell. Changing that needs a new ADR that supersedes this one.
- ADR-173 (dispatcher watchdog) stays: only the channel of its reminders changes.
